"""Entirely synthetic replay archives. No submission, checker, engine or service runs."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from tests import test_trial_audits as fixtures
from tools import trial_replay_log as log

audit, batch, digest = log.audit, log.rerun, log.digest
wire, repro = audit.wire, audit.repro
PRIVATE = "never-publish /Users/hidden/path mock-provider mock-credential"


def _reseal(data):
    data["sha256"] = digest({k: v for k, v in data.items() if k != "sha256"})


def _archive(root):
    """Build the sealed report and audit handoff from inert public test doubles."""
    header = {
        "schema": batch.SCHEMA,
        "registration_sha256": "a" * 64,
        "engine_tree_sha256": batch.dispatch.TREE,
        "sandbox_timeout": 10.0,
        "review_software_sha256": batch.dispatch.hash_file(Path(batch.__file__)),
    }
    wire.write(root / "batch.json", header)
    tip = "b" * 64
    plan, receipts, submissions, originals, forms, decisions = [], [], {}, [], [], []
    cases = (
        ("C", "pass"),
        ("B", "veto"),
        ("A", "pass"),
        ("C", "kernel"),
        ("B", "output"),
        ("A", "isolation"),
        ("C", "ineligible"),
        ("B", "worker_failure"),
        ("A", "late"),
        ("C", "invalid"),
        ("B", "abstain"),
        ("A", "breach"),
        ("C", "certificate_binding"),
        ("B", "record"),
        ("A", "sandbox"),
        ("B", "different_engine_inputs"),
    )
    for i, (arm, fault) in enumerate(cases):
        run = digest(i)
        eligible = fault != "ineligible"
        a = {"run": run, "arm": arm, "id": f"synthetic-{i // 3}", "system": "S1"}
        if i >= 6:
            a["id"] = f"other-{i}"
        plan.append(a)
        answer = dict(fixtures.synthetic.wire(), id=a["id"], program=PRIVATE + str(i))
        answer["summary"]["agents"] = PRIVATE
        if fault == "abstain":
            answer.update(status="abstain", program="", values=[], claims=[])
        raw = json.dumps(answer)
        if fault == "invalid":
            raw = "{" + PRIVATE
        if fault == "breach":
            raw = None
        submissions[run] = raw
        meta = {"run": run, "source_sha256": digest(raw), "received_at": "2026-01-01T00:00:00Z"}
        parsed = None
        if fault in ("late", "breach"):
            receipt = dict(
                meta,
                receipt_status="timeout" if fault == "late" else "error",
                answer=None,
                summary=None,
                error="deadline" if fault == "late" else PRIVATE,
            )
        else:
            parsed = batch.submission.parse_submission(raw, a["id"])
            receipt = batch.submission.make_receipt(parsed, **meta)
        masked = deepcopy(receipt)
        if masked["summary"]:
            masked["summary"]["agents"] = "Two anonymous agents"
        receipts.append(masked)
        identity = {
            "run": run,
            "arm": arm,
            "eligible": eligible,
            "registration_sha256": header["registration_sha256"],
            "archive_sha256": digest([i, "archive"]),
            "session_sha256": digest([i, "session"]),
            "events_sha256": digest([i, "events"]),
            "receipt_sha256": digest(receipt),
            "source_sha256": receipt["source_sha256"],
            "submission_sha256": receipt.get("submission_sha256"),
            "receipt_status": receipt["receipt_status"],
            "delivery_error": receipt["error"],
            "answer_status": receipt["answer"] and receipt["answer"]["status"],
        }

        def simulate(parsed, arm, eligible, runtime, timeout, fault=fault):
            if fault == "worker_failure":
                raise RuntimeError(PRIVATE)
            output = fixtures.synthetic.output(arm, eligible)
            if fault == "record":
                output["record"]["tool"] = PRIVATE
            if fault == "certificate_binding":
                output["lean_request"]["model"]["parameters"]["phi"] = 1
            with patch.object(fixtures.synthetic, "output", return_value=output):
                machine = fixtures._simulate(parsed, arm, eligible, runtime, timeout, fault=fault)
            rows = machine["runs"]
            if fault == "sandbox":
                row = rows[0]
                row["worker"] = dict(row["worker"], status="timeout", returncode=-9, stderr=PRIVATE)
                row.update(
                    stage="sandbox",
                    error=PRIVATE,
                    outputs_replayed=False,
                    stderr_sha256=repro._sha(PRIVATE),
                )
                machine["automatic"]["outputs_replayed"] = False
                machine["status"] = "failed"
            if fault == "different_engine_inputs":
                row = rows[1]
                record = output["record"]
                record["arguments"]["model"]["parameters"]["phi"] = 2
                row["worker"] = dict(row["worker"], stdout=json.dumps(output))
                row.update(
                    stdout_sha256=repro._sha(row["worker"]["stdout"]),
                    record_sha256=digest(record),
                    engine_inputs_sha256=digest([record["tool"], record["arguments"]]),
                )
                machine.update(reason=fault, status="failed")
                machine["manual_review"].append(fault)
                machine["automatic"]["outputs_replayed"] = False
            if fault == "pass" and arm == "C":
                for row in rows:
                    cert = row["certificate"]
                    cert.update(claim=PRIVATE, assumptions=[PRIVATE], binding={"secret": PRIVATE})
                    cert["lean"] = row["kernel_version"] = "Lean (version 4.24.0, " + PRIVATE + ")"
            return machine

        with patch.object(batch, "_independent", side_effect=simulate):
            batch._save(root / run, identity, tip if i else "c" * 64, parsed, None, 10.0)
        report = batch._object(root / run / "report.json")
        seal = batch._object(root / run / "seal.json")
        result = report["reproduction"]
        original = {
            **a,
            **identity,
            **seal,
            "seal_sha256": digest(seal),
            "answer_sha256": digest(receipt["answer"]),
            "program_sha256": repro._sha(parsed["program"])
            if identity["answer_status"] == "solved"
            else None,
            "report_status": report["status"],
            "failure_reason_sha256": digest(report["reason"]) if report["reason"] else None,
            "reproduction_sha256": digest(result) if result else None,
            "automatic": result["automatic"]
            if result
            else {"outputs_replayed": False, "proved": False},
            "attempts": len(result["runs"]) if result else None if fault == "worker_failure" else 0,
            "measured_seconds": result["cost"] if result else dict.fromkeys(repro._TIMINGS),
            "metered": {"input_tokens": 10, "output_tokens": 11, "usd": 0.0},
            "breach": fault == "breach",
        }
        originals.append(original)
        form = audit._blank(original)
        fixtures._decide(form, original)
        form.update(evidence=PRIVATE + " | " + fault, compliant=not original["breach"])
        if fault == "veto":
            form.update(outputs_supported=False, edits=2, review_seconds=None)
        forms.append(form)
        decisions.append(audit._audit(original, receipt, report, form, "synthetic-reviewer"))
    index = {
        "schema": audit.SCHEMA,
        "registration_sha256": header["registration_sha256"],
        "ledger_tip": tip,
        "reproduction_batch_sha256": digest(header),
        "audit_software_sha256": batch.dispatch.hash_file(Path(audit.__file__)),
        "rows": originals,
    }
    findings = {
        "schema": audit.SCHEMA,
        "batch_sha256": digest(index),
        "reviewer": "synthetic-reviewer",
        "rows": forms[::-1],
    }
    return findings, {
        "plan": plan,
        "receipts": receipts,
        "audits": decisions,
        "submissions": submissions,
    }


class PublicReplayLog(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for target, method in (
            (batch.sandbox, "run_python"),
            (batch.subprocess, "run"),
            (wire.socket, "create_connection"),
        ):
            self.enterContext(patch.object(target, method, side_effect=AssertionError("Blocked")))
        self.enterContext(patch.object(wire.os, "fsync"))
        self.findings, self.inputs = _archive(self.root)
        for target, method in (
            (batch, "_independent"),
            (repro, "reproduce"),
            (repro, "_frozen_engine"),
        ):
            self.enterContext(patch.object(target, method, side_effect=AssertionError("Blocked")))
        self.data = log.export(self.root, self.findings, **self.inputs)

    def test_redaction_attempts_failures_and_vetoes(self):
        saved = json.dumps(self.data)
        for token in (
            "never-publish",
            "/Users/",
            "mock-provider",
            "mock-credential",
            "synthetic-reviewer",
            '"stdout"',
            '"stderr"',
            '"program"',
            '"evidence"',
        ):
            self.assertNotIn(token, saved)
        stats = log.verify(json.loads(saved), **self.inputs)
        self.assertEqual(
            stats,
            {
                "runs": 16,
                "attempts": 31,
                "statuses": {
                    "automatic_pass": 4,
                    "failed": 7,
                    "worker_failure": 1,
                    "no_submission": 2,
                    "invalid": 1,
                    "not_applicable": 1,
                },
            },
        )
        rows = self.data["rows"]
        self.assertEqual(len(self.data["certificates"]), 1)
        self.assertTrue(rows[0]["automatic"]["proved"])
        self.assertFalse(rows[1]["finding"]["outputs_supported"])
        self.assertIsNone(rows[1]["finding"]["review_seconds"])
        self.assertEqual(rows[1]["finding"]["edits"], 2)
        self.assertTrue(rows[3]["automatic"]["outputs_replayed"])
        self.assertFalse(rows[3]["automatic"]["proved"])
        self.assertEqual(len(rows[5]["attempts"]), 1)
        self.assertFalse(rows[6]["eligible"])
        self.assertIsNone(rows[7]["attempts"])
        self.assertEqual(rows[8]["attempts"], [])
        self.assertIn("late_submission_sha256", rows[8])
        self.assertTrue(rows[11]["breach"])
        self.assertFalse(rows[15]["automatic"]["outputs_replayed"])
        self.assertTrue(all(r["stage"] == "complete" for r in rows[15]["attempts"]))

    def test_incomplete_measurements_never_create_medians(self):
        a = self.inputs["plan"][0]
        parsed = batch.submission.parse_submission(self.inputs["submissions"][a["run"]], a["id"])
        for stage in ("isolation", "kernel"):
            row = deepcopy(self.data["rows"][0])
            row.update(status="failed", failure_reason_sha256=digest(stage))
            attempt = row["attempts"][1]
            attempt.update(stage=stage, proved=False, error_sha256=digest(stage))
            row["automatic"]["proved"] = False
            if stage == "isolation":
                # A successful check may have preceded the final isolation failure.
                row["attempts"].pop()
                row["automatic"]["outputs_replayed"] = attempt["outputs_replayed"] = False
            else:
                # The checker ran and raised. Its elapsed time remains observable.
                attempt["lean_seconds"] = None
                attempt.pop("kernel_status")
                attempt.pop("certificate_sha256")
            measured = log._measure(row, parsed, self.data["certificates"], set())
            self.assertIsNone(measured["cost"]["lean_seconds"])
            self.assertIsNone(measured["timings"]["lean_seconds"])
            self.assertEqual(measured["cost"]["replay_seconds"] is None, stage == "isolation")
            self.assertIn("certificate_seconds", attempt)

    def test_public_mutations_refused_even_with_new_checksum(self):
        for i, change in enumerate(
            (
                lambda r: r.pop(),
                lambda r: r[0]["attempts"].pop(),
                lambda r: r[0]["attempts"][0].update(index=True),
                lambda r: r[0]["attempts"][0].update(replay_seconds=True),
                lambda r: r[0]["attempts"][0].update(lean_seconds=100),
                lambda r: r[0]["attempts"][0].update(program_sha256="a" * 64),
                lambda r: r[0]["attempts"][0].update(worker_status=PRIVATE),
                lambda r: r[0]["attempts"][0].update(stdout=PRIVATE),
                lambda r: r[0]["attempts"][0].pop("independent_sha256"),
                lambda r: r[0]["attempts"][0].update(independent_sha256="0" * 64),
                lambda r: r[0]["attempts"][0].update(request_sha256="0" * 64),
                lambda r: r[0]["attempts"][0].update(record_tool="solve_equilibrium"),
                lambda r: r[0]["attempts"][0].update(certificate_sha256="0" * 64),
                lambda r: r[0]["attempts"][0].update(engine_inputs_sha256="0" * 64),
                lambda r: r[0].update(report_sha256="a" * 64),
                lambda r: r[1]["finding"].update(outputs_supported=True),
                lambda r: r[1]["finding"].update(review_seconds=0),
                lambda r: r[2]["attempts"][0].update(proved=True),
                lambda r: r[3]["finding"].update(theorem_in_scope=True),
                lambda r: r[4]["finding"].update(outputs_supported=True),
                lambda r: r[5]["attempts"].append(r[5]["attempts"][0]),
                lambda r: r[6].update(eligible=True),
                lambda r: r[7].update(attempts=[]),
                lambda r: r[8]["finding"].update(independent=True),
                lambda r: r[11]["finding"].update(compliant=True),
                lambda r: r[11].update(breach=False),
                lambda r: r[15]["automatic"].update(outputs_replayed=True),
            )
        ):
            altered = deepcopy(self.data)
            change(altered["rows"])
            _reseal(altered)
            with self.subTest(change=i), self.assertRaises(ValueError):
                log.verify(altered, **self.inputs)

    def test_template_scope_and_optional_pension_result(self):
        counts = {
            "EconSpec": 4,
            "Production": 10,
            "DataCompute": 2,
            "InstrumentMix": 20,
            "KnowledgeGrowth": 29,
            "Pension": 24,
        }
        for library, theorem, verdict in repro._TEMPLATES.values():
            cert = deepcopy(next(iter(self.data["certificates"].values())))
            cert.update(
                library=library,
                theorem=theorem,
                verdict=verdict,
                axioms={k: [] for k in log._THEOREMS[library]},
            )
            self.assertEqual(len(cert["axioms"]), counts[library])
            if library == "Pension":
                cert.update(birth_zero="undetermined")
                log._check_certificate(cert)
                cert.update(birth_zero="proved_conditional")
                with self.assertRaises(ValueError):
                    log._check_certificate(cert)
                cert["axioms"].update({k: [] for k in log._IMPACT})
            log._check_certificate(cert)

    def test_certificate_allowlists_survive_rehashing(self):
        for change in (
            lambda c: c.update(theorem=PRIVATE),
            lambda c: c.update(claim=PRIVATE),
            lambda c: c.update(verdict="proved"),
            lambda c: c["axioms"].update(checked=["invented"]),
            lambda c: c["axioms"].update({PRIVATE: []}),
            lambda c: c["axioms"].pop("checked"),
        ):
            altered = deepcopy(self.data)
            _, cert = altered["certificates"].popitem()
            change(cert)
            key = digest(cert)
            altered["certificates"][key] = cert
            for row in altered["rows"][0]["attempts"]:
                row["certificate_sha256"] = key
            _reseal(altered)
            with self.assertRaises(ValueError):
                log.verify(altered, **self.inputs)

    def test_reject_mixed_archive_or_review_inputs(self):
        for change in (
            lambda i: i["receipts"][0]["answer"]["claims"].__setitem__(0, 1),
            lambda i: i["receipts"][0].update(source_sha256="0" * 64),
            lambda i: i["audits"][0]["cost"].update(replay_seconds=500),
            lambda i: i["audits"][1].update(reproduced=True),
            lambda i: i["audits"][2].update(evidence=PRIVATE),
            lambda i: i["audits"][3].update(proved=True),
            lambda i: i["audits"][10].update(independent=True),
            lambda i: i["submissions"].update({i["plan"][8]["run"]: None}),
            lambda i: i["submissions"].update({i["plan"][0]["run"]: "invalid"}),
            lambda i: i["submissions"].pop(i["plan"][0]["run"]),
            lambda i: i["plan"][0].update(run="../foreign"),
            lambda i: i["plan"][1].update(system="S2"),
        ):
            inputs = deepcopy(self.inputs)
            change(inputs)
            altered = deepcopy(self.data)
            altered["audits_sha256"] = digest(inputs["audits"])
            altered["receipts_sha256"] = digest({r["run"]: r for r in inputs["receipts"]})
            _reseal(altered)
            with self.assertRaises(ValueError):
                log.verify(altered, **inputs)
        for change in ({"reviewer": "someone"}, {"batch_sha256": "d" * 64}, {"rows": []}):
            with self.assertRaises(ValueError):
                log.export(self.root, self.findings | change, **self.inputs)
        path = self.root / self.inputs["plan"][0]["run"] / "report.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "modified"):
            log.export(self.root, self.findings, **self.inputs)
