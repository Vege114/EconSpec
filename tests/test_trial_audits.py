"""Offline audit handoff. No real questions, submitted programs, provider or engine."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, nullcontext
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from tests import test_trial_reproduction as synthetic
from tests import test_trial_rerun as fixtures
from tests.test_trial_session import message, response
from tools import trial_audits as audits

batch, wire, review, repro = audits.rerun, audits.wire, audits.review, audits.repro


def _simulate(parsed, arm, eligible, runtime, timeout, *, fault=None):
    """Let the trusted aggregator process inert logs instead of running a program."""
    opts = {"arm": arm, "eligible": eligible, "timeout": timeout}
    if parsed["answer"] is None or parsed["answer"]["status"] != "solved":
        return repro.reproduce(parsed, **opts)
    if arm != "A":
        opts.update(engine_root=fixtures.INSTALLS[arm], engine_sha256=batch.dispatch.TREE)
    engine = Mock(__version__="2.6.0")
    engine.tool_definitions.return_value = [
        {
            "name": "solve_equilibrium",
            "inputSchema": {
                "properties": {
                    "model": {
                        "oneOf": [{"properties": {"kind": {"const": synthetic.MODEL["kind"]}}}]
                    }
                }
            },
        }
    ]
    engine.replay.return_value = {"status": "reproduced", "tool": "run_model"}
    engine.call_tool.return_value = synthetic.certificate()
    if fault == "kernel":
        engine.call_tool.return_value["axioms"]["checked"] = ["inadmissible"]
    worker = {
        "arm": arm,
        "engine_sha256": opts.get("engine_sha256"),
        "source_sha256": repro._sha(parsed["program"]),
        "status": "ok",
        "stdout": json.dumps(synthetic.output(arm, eligible)),
        "stderr": "",
        "timeout": timeout,
        "returncode": 0,
    }
    if fault == "output":
        worker["stdout"] = "invalid"
    with (
        patch.object(repro, "_frozen_engine", return_value=nullcontext(engine)),
        patch.object(repro.sandbox, "run_python", return_value=worker) as inert,
    ):
        if fault == "isolation":
            inert.side_effect = repro.sandbox.SandboxUnavailable("synthetic isolation failure")
        return repro.reproduce(parsed, **opts)


def _send(raw, timeout):
    request = json.loads(raw)
    item = json.loads(request["input"][0]["content"])
    payload = dict(synthetic.wire(), id=item["id"])
    return 200, wire.encode(response(message(json.dumps(payload)), model=request["model"]))


def _review(packet, alias):
    form = deepcopy(packet)
    form["reviewer"] = alias
    for row in form["rows"]:
        if row["status"] != "missing":
            row.update(
                checks=[True] * 3,
                wrong_model=False,
                unfounded=False,
                evidence="Synthetic review only",
            )
    return form


def _decide(row, original):
    row.update(
        compliant=True,
        independent=original["arm"] == "C" and original["answer_status"] == "solved",
        outputs_supported=original["automatic"]["outputs_replayed"],
        theorem_in_scope=original["automatic"]["proved"],
        edits=0,
        review_seconds=0,
        evidence="Synthetic manual check only",
    )


class FullBatch(unittest.TestCase):
    def test_complete_archive_through_blind_merge(self):
        # Reuse the synthetic schedule and the network/worker blockers.
        study = fixtures.RerunTests()
        self.addCleanup(study.doCleanups)
        study.setUp()
        reports, root = study.output, study.root
        work = root / "forms"
        study.worker.side_effect = _simulate

        def pending(raw, timeout):
            payload = json.loads(raw)
            item = json.loads(payload["input"][0]["content"])
            answer = dict(
                synthetic.wire(),
                status="clarify",
                id=item["id"],
                claims=[],
                values=[],
                questions=["Synthetic question"],
                program="",
                replay_instructions="",
                independent_method="",
                lean_scope="",
            )
            return 200, wire.encode(response(message(json.dumps(answer)), model=payload["model"]))

        def invalid(raw, timeout):
            return 200, wire.encode(response(message("bad JSON"), model=json.loads(raw)["model"]))

        # Only the temporary fixture is generated in a single SQLite transaction.
        # Runtime verification below uses the real read-only chain verifier.
        with (
            closing(sqlite3.connect(study.study / "ledger.sqlite")) as db,
            patch.object(study.ledger, "_transaction", side_effect=lambda: nullcontext(db)),
            patch.object(wire.os, "fsync", return_value=None),
        ):
            for i in range(3):
                study.deliver(i, _send)
            study.deliver(3, invalid)
            with self.assertRaises(RuntimeError):
                study.deliver(4, Mock(side_effect=TimeoutError))
            for i in range(5, 2160):
                study.deliver(i, pending)
            db.commit()
        with patch.object(wire.os, "fsync", return_value=None):
            progress = study.rerun()
        self.assertEqual((progress["pending"], progress["written"]), (0, 2160))
        study.blocked.assert_not_called()
        args = {
            "study": study.study,
            "reports": reports,
            "registration_sha256": study.expected,
            "eligibility": study.flags,
            "ledger_tip": progress["ledger_tip"],
        }
        receipts = [batch._object(study.sessions / r["run"] / "receipt.json") for r in study.plan]
        before = (study.study / "ledger.sqlite").read_bytes()
        with (
            patch.object(repro, "reproduce", side_effect=AssertionError("No new run")),
            patch.object(batch, "_independent", side_effect=AssertionError("No workers")),
        ):
            manifest = audits.prepare(**args, output=work)
            index = batch._object(work / "originals.json")
            form = batch._object(work / "findings.json")
            self.assertEqual(len(form["rows"]), 2160)
            self.assertEqual(review.digest(index), manifest["batch_sha256"])
            self.assertTrue(all(r["compliant"] is None for r in form["rows"]))
            form["reviewer"] = "synthetic-auditor"
            for row, original in zip(form["rows"], index["rows"], strict=True):
                _decide(row, original)
            # Preserve a manual veto, an evaluator edit, a true zero and a missing observation.
            form["rows"][0]["outputs_supported"] = False
            form["rows"][3]["review_seconds"] = None
            form["rows"][5]["edits"] = 1
            decisions = root / "completed.json"
            digest = wire.write(decisions, form)
            finished = root / "locked"
            saved = audits.export(
                **args,
                output=finished,
                findings=decisions,
                batch_sha256=manifest["batch_sha256"],
                findings_sha256=digest,
            )
        self.assertEqual(saved["findings_sha256"], digest)
        self.assertEqual(
            saved["audits_sha256"], wire.digest((finished / "audits.json").read_bytes())
        )
        self.assertEqual(
            (work / "originals.json").read_bytes(), (finished / "originals.json").read_bytes()
        )
        self.assertEqual(before, (study.study / "ledger.sqlite").read_bytes())
        rows = json.loads((finished / "audits.json").read_bytes())
        self.assertEqual([r["run"] for r in rows], [r["run"] for r in study.plan])
        self.assertFalse(rows[0]["reproduced"])
        self.assertTrue(rows[1]["reproduced"])
        self.assertEqual(rows[1]["cost"]["review_seconds"], 0)
        self.assertEqual(rows[1]["cost"]["input_tokens"], 100)
        self.assertIsNotNone(rows[1]["cost"]["usd"])
        self.assertIsNone(rows[3]["cost"]["review_seconds"])
        self.assertIsNone(rows[4]["cost"]["usd"])
        self.assertIsNone(rows[4]["cost"]["input_tokens"])
        self.assertIsNone(rows[4]["cost"]["replay_seconds"])
        self.assertFalse(rows[4]["independent"])
        self.assertFalse(rows[4]["proved"])
        self.assertEqual(rows[5]["edits"], 1)
        self.assertEqual([r["proved"] for r in rows[:3]], [r["arm"] == "C" for r in study.plan[:3]])
        mapping = review.registry(study.plan, {r["id"] for r in study.plan})
        packet = review.prepare(mapping, receipts)
        merged, stats = review.merge(
            mapping, receipts, _review(packet, "one"), _review(packet, "two"), rows
        )
        self.assertEqual((len(merged), stats["missing"]), (2160, 2))
        self.assertEqual(sum(r["edits"] for r in merged), 1)
        study.blocked.assert_not_called()


class EvidenceChecks(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.parsed = synthetic.parse(synthetic.wire())
        self.receipt = synthetic.receipt(self.parsed)
        self.machine = _simulate(self.parsed, "C", True, None, 10.0)
        self.row = {
            "run": self.receipt["run"],
            "arm": "C",
            "eligible": True,
            "answer_status": "solved",
            "automatic": self.machine["automatic"],
            "metered": {"input_tokens": None, "output_tokens": None, "usd": None},
            "breach": False,
        }
        self.report = {"status": self.machine["status"], "reproduction": self.machine}
        self.finding = audits._blank(self.row)
        _decide(self.finding, self.row)

    def test_refuse_computed_fields_and_manual_veto_cannot_be_upgraded(self):
        for change in (
            {"independent": 1},
            {"eligibility": True},
            {"eligible": True},
            {"edits": False},
            {"review_seconds": False},
            {"review_seconds": -1},
            {"reproduced": True},
            {"proved": True},
            {"timings": {}},
            {"cost": {}},
            {"compliant": None},
            {"evidence": "  "},
            {"original_sha256": "0" * 64},
        ):
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                audits._audit(
                    self.row, self.receipt, self.report, self.finding | change, "reviewer"
                )
        refused = self.finding | {"theorem_in_scope": False, "outputs_supported": False}
        row = audits._audit(self.row, self.receipt, self.report, refused, "reviewer")
        self.assertFalse(row["reproduced"])
        self.assertFalse(row["proved"])
        self.assertIsNone(row["cost"]["usd"])
        self.assertEqual(row["cost"]["review_seconds"], 0)
        self.assertIsNotNone(row["cost"]["lean_seconds"])
        self.assertIn("reproduction_sha256=", row["evidence"])

    def test_incomplete_or_mixed_findings_and_duplicate_json_keys(self):
        data = {
            "schema": audits.SCHEMA,
            "batch_sha256": "a" * 64,
            "reviewer": "reviewer",
            "rows": [self.finding],
        }
        path = self.root / "findings.json"
        expected = {self.row["run"]}
        for change in (
            {"batch_sha256": "b" * 64},
            {"reviewer": ""},
            {"rows": []},
            {"rows": [self.finding, self.finding]},
            {"rows": [self.finding | {"run": "b" * 64}]},
        ):
            raw = wire.encode(data | change)
            path.write_bytes(raw)
            with self.assertRaises(ValueError):
                audits._read_findings(path, wire.digest(raw), "a" * 64, expected)
        duplicate = b'{"reviewer":"second",' + wire.encode(data)[1:]
        path.write_bytes(duplicate)
        with self.assertRaises(ValueError):
            audits._read_findings(path, wire.digest(duplicate), "a" * 64, expected)
        with self.assertRaisesRegex(ValueError, "digest"):
            audits._read_findings(path, "1" * 64, "a" * 64, expected)

    def test_invalid_attempt_bindings_costs_and_certificate_are_rejected(self):
        mutations = [
            lambda result: result["runs"].pop(),
            lambda result: result["automatic"].update(proved=False),
            lambda result: result["timings"]["replay_seconds"].append(0),
            lambda result: result["cost"].update(lean_seconds=125),
            lambda result: result.update(eligible=False),
            lambda result: result.update(program_sha256="2" * 64),
            lambda result: result["runs"][0].update(stdout_sha256="a" * 64),
            lambda result: result["runs"][0].update(independent_sha256="a" * 64),
            lambda result: result["runs"][0].update(engine_inputs_sha256="a" * 64),
            lambda result: result["runs"][0]["worker"].update(arm="B"),
            lambda result: result["runs"][0]["certificate"].update(theorem="inapplicable"),
            lambda result: result["runs"][0]["certificate"]["axioms"].update(checked=["axiom"]),
            lambda result: result["runs"][0].update(index=True),
        ]
        for n, change in enumerate(mutations):
            copy = deepcopy(self.machine)
            change(copy)
            with self.subTest(change=n), self.assertRaises(ValueError):
                audits._machine(copy, self.parsed, "C", True, 10.0)

    def test_keep_failed_kernel_numerical_replay_and_isolation_missing_times_separate(self):
        for fault in ("kernel", "output", "isolation"):
            machine = _simulate(self.parsed, "C", True, None, 10.0, fault=fault)
            audits._machine(machine, self.parsed, "C", True, 10.0)
            self.assertEqual(machine["status"], "failed")
            report = {"status": "failed", "reproduction": machine}
            original = self.row | {"automatic": machine["automatic"]}
            finding = audits._blank(original)
            _decide(finding, original)
            row = audits._audit(original, self.receipt, report, finding, "reviewer")
            self.assertEqual(row["reproduced"], fault == "kernel")
            self.assertFalse(row["proved"])
            self.assertEqual(row["cost"]["replay_seconds"] is None, fault == "isolation")
            with self.assertRaisesRegex(ValueError, "upgrade"):
                audits._audit(
                    original, self.receipt, report, finding | {"theorem_in_scope": True}, "reviewer"
                )

    def test_forged_reseal_and_changed_report_cannot_pass(self):
        folder = self.root / "report"
        identity = {"run": self.receipt["run"], "arm": "C", "eligible": True}
        tip = "d" * 64
        with patch.object(batch, "_independent", return_value=self.machine):
            self.assertFalse(batch._save(folder, identity, tip, self.parsed, None, 10.0))
        args = (folder, identity, {tip}, self.parsed, 10.0)
        original, seal = audits._report(*args)
        original["reproduction"]["automatic"]["proved"] = False
        raw = wire.encode(original)
        (folder / "report.json").write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "modified"):
            audits._report(*args)
        seal["report_sha256"] = wire.digest(raw)
        (folder / "seal.json").write_bytes(wire.encode(seal))
        with self.assertRaisesRegex(ValueError, "summary"):
            audits._report(*args)
        (folder / "seal.json").unlink()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            audits._report(*args)

    def test_worker_failure_keeps_explicit_failure_measurements_missing(self):
        folder = self.root / "worker"
        identity = {"run": self.receipt["run"], "arm": "C", "eligible": True}
        tip = "a" * 64
        with patch.object(batch, "_independent", side_effect=RuntimeError("no worker")):
            self.assertTrue(batch._save(folder, identity, tip, self.parsed, None, 10.0))
        report, _ = audits._report(folder, identity, {tip}, self.parsed, 10.0)
        original = self.row | {"automatic": {"outputs_replayed": False, "proved": False}}
        finding = audits._blank(original)
        _decide(finding, original)
        row = audits._audit(original, self.receipt, report, finding, "reviewer")
        self.assertFalse(row["reproduced"])
        self.assertFalse(row["proved"])
        self.assertIsNone(row["cost"]["replay_seconds"])
        self.assertIn("worker_failure", row["evidence"])

    def test_partial_archive_never_becomes_missing_and_prior_output_is_immutable(self):
        case = fixtures.RerunTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.deliver(0, _send)
        progress = case.rerun()
        args = {
            "study": case.study,
            "reports": case.output,
            "registration_sha256": case.expected,
            "eligibility": case.flags,
            "ledger_tip": progress["ledger_tip"],
            "output": self.root / "form",
        }
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            audits.prepare(**args)
        self.assertFalse(args["output"].exists())
        with self.assertRaisesRegex(ValueError, "endpoint"):
            audits.prepare(**(args | {"ledger_tip": "0" * 64}))
        with self.assertRaisesRegex(ValueError, "separate"):
            audits.prepare(**(args | {"output": case.output / "form"}))
        args["output"].mkdir()
        with self.assertRaises(FileExistsError):
            audits.prepare(**args)

    def test_batch_mismatch_never_writes_partial_audits(self):
        study, reports, target = [self.root / k for k in ("study", "reports", "locked")]
        study.mkdir()
        reports.mkdir()
        with (
            patch.object(audits, "_collect", return_value=({"rows": []}, [])),
            self.assertRaisesRegex(ValueError, "batch changed"),
        ):
            audits.export(
                study,
                reports,
                registration_sha256="a" * 64,
                eligibility=self.root / "flags",
                ledger_tip="b" * 64,
                output=target,
                findings=self.root / "decisions",
                batch_sha256="c" * 64,
                findings_sha256="d" * 64,
            )
        self.assertFalse(target.exists())
