"""Synthetic first deliveries. No submitted programs, local engines or kernels are run."""

import hashlib
import json
import unittest
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tools import trial_reproduction as repro
from tools import trial_review as review
from tools import trial_sandbox as sandbox
from tools import trial_submission as submission

ROOT = Path("/opt/econspec-trial/synthetic")
ENGINE = {"engine_root": ROOT, "engine_sha256": "d" * 64}
MODEL = {"kind": "data_compute.xie_wei_li_2026", "parameters": {"phi": 0}}
REQUEST = {"model": MODEL}
RESULT = {"values": {"x": 2}, "claims": [True, None]}


def wire():
    return {
        "id": "synthetic",
        "status": "solved",
        "values": [{"name": "x", "value": 2}],
        "claims": [True, None],
        "assumptions": [],
        "limitations": [],
        "questions": [],
        "summary": dict.fromkeys(review.SUMMARY, "Synthetic example"),
        "program": "Synthetic inert payload. Never execute this.",
        "replay_instructions": "Synthetic steps",
        "independent_method": "Synthetic independent equation",
        "lean_scope": "Synthetic scope or inapplicability explanation",
    }


def parse(data):
    return submission.parse_submission(json.dumps(data), "synthetic")


def receipt(parsed):
    return submission.make_receipt(
        parsed, run="1" * 64, received_at="2026-01-01T12:00:00Z", source_sha256="2" * 64
    )


def output(arm, eligible=True):
    item = deepcopy(RESULT)
    if arm != "A":
        item["record"] = {
            "format_version": "2",
            "tool": "run_model",
            "arguments": deepcopy(REQUEST),
            "result": {"synthetic": True},
        }
    if arm == "C":
        item.update(
            independent={"passed": True}, lean_request=deepcopy(REQUEST) if eligible else None
        )
    return item


def certificate():
    return {
        "library": "DataCompute",
        "theorem": "EconSpec.DataCompute.zero_privacy",
        "toolchain": "leanprover/lean4:v4.24.0",
        "lean": "Lean (version 4.24.0, synthetic)",
        "status": "checked",
        "evidence": {"theorem": "proved_conditional", "calculation": "verified"},
        "claim": "Conditional order of shares",
        "binding": {"parameters": {"phi": "0"}},
        "assumptions": ["positive common technology"],
        "axioms": {"EconSpec.DataCompute.zero_privacy": ["Quot.sound"], "checked": []},
        "source": "Synthetic generated instance",
        "library_source": "Synthetic library",
    }


class FirstDelivery(unittest.TestCase):
    def setUp(self):
        self.parsed = parse(wire())
        self.worker = self.enterContext(patch.object(sandbox, "run_python"))
        self.engine = Mock(__version__="synthetic")
        choices = [
            {"properties": {"kind": {"const": kind}}}
            for kind in (*repro._TEMPLATES, "economy.system")
        ]
        self.engine.tool_definitions.return_value = [
            {
                "name": "solve_equilibrium",
                "inputSchema": {"properties": {"model": {"oneOf": choices}}},
            }
        ]
        self.engine.replay.side_effect = lambda record: {
            "status": "reproduced",
            "tool": record["tool"],
        }
        self.engine.call_tool.return_value = certificate()
        self.frozen = self.enterContext(
            patch.object(repro, "_frozen_engine", return_value=nullcontext(self.engine))
        )

    def log(self, arm, data=None, **changes):
        raw = data if data is not None else output(arm)
        return {
            "stdout": raw if isinstance(raw, str) else json.dumps(raw),
            "stderr": "",
            "arm": arm,
            "status": "ok",
            "returncode": 0,
            "engine_sha256": None if arm == "A" else ENGINE["engine_sha256"],
            "source_sha256": hashlib.sha256(self.parsed["program"].encode()).hexdigest(),
            "seconds": 0.01,
            **changes,
        }

    def reproduce(self, arm, item=None, eligible=True):
        self.worker.return_value = self.log(arm, item)
        opts = {} if arm == "A" else ENGINE
        return repro.reproduce(self.parsed, arm=arm, eligible=eligible, **opts)

    def audit(self, report, **changes):
        args = {
            "receipt": receipt(self.parsed),
            "compliant": True,
            "independent": False,
            "outputs_supported": True,
            "theorem_in_scope": True,
            "edits": 0,
            "evidence": "Synthetic human review",
        }
        return repro.make_audit(report, **(args | changes))

    def test_three_fresh_calls_bind_plain_python_output_and_measure_total(self):
        with patch.object(repro.time, "monotonic", side_effect=[0, 4, 5, 7, 8, 11]):
            r = self.reproduce("A")
        self.assertEqual(r["status"], "automatic_pass")
        self.assertEqual(r["timings"], {"replay_seconds": [4, 2, 3], "lean_seconds": None})
        self.assertEqual(r["cost"], {"replay_seconds": 3, "lean_seconds": None})
        self.assertEqual(self.worker.call_count, 3)
        for index, (call, row) in enumerate(zip(self.worker.call_args_list, r["runs"]), 1):
            self.assertEqual(call.args, (self.parsed["program"],))
            self.assertIsNone(call.kwargs["engine_root"])
            self.assertEqual(row["worker"]["source_sha256"], r["program_sha256"])
            self.assertEqual(row["index"], index)
            self.assertEqual(
                row["stdout_sha256"], hashlib.sha256(row["worker"]["stdout"].encode()).hexdigest()
            )
        self.frozen.assert_not_called()
        self.assertFalse(r["automatic"]["proved"])
        self.assertTrue(self.audit(r)["reproduced"])
        self.assertFalse(self.audit(r, outputs_supported=False)["reproduced"])

    def test_non_solutions_and_invalid_deliveries_never_run(self):
        for state in ("abstain", "clarify", "unsupported", "invalid"):
            data = wire()
            data.update(status=state, values=[], claims=[], questions=["Who?"], limitations=["Why"])
            p = parse(data)
            r = repro.reproduce(p, arm="C", eligible=False)
            self.assertEqual(r["status"], "invalid" if state == "invalid" else "not_applicable")
            self.assertEqual(r["runs"], [])
            self.assertFalse(self.audit(r, receipt=receipt(p))["reproduced"])
        self.worker.assert_not_called()
        self.frozen.assert_not_called()

    def test_invalid_assignment_or_unregistered_engine(self):
        for settings in (
            {"arm": "A", "eligible": True, **ENGINE},
            {"arm": "C", "eligible": False},
            {"arm": "A", "eligible": 1},
            {"arm": "B", "eligible": True, "engine_root": ".", "engine_sha256": "a" * 64},
            {"arm": "A", "eligible": False, "timeout": 90},
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                repro.reproduce(self.parsed, **settings)
        self.worker.assert_not_called()

    def test_errors_timeouts_and_invalid_json_are_retained_no_cherry_picking(self):
        self.worker.side_effect = [
            self.log("A", status="timeout", returncode=-1),
            self.log("A"),
            self.log("A", "{} trailing"),
        ]
        r = self.reproduce("A")
        self.assertEqual(len(r["runs"]), 3)
        self.assertEqual([x["error"] for x in r["runs"]], ["worker_timeout", None, "invalid_json"])
        self.assertEqual(r["status"], "failed")
        self.assertFalse(self.audit(r)["reproduced"])
        self.assertIsNotNone(r["cost"]["replay_seconds"])

    def test_isolation_fault_stops_new_runs_and_has_no_partial_median(self):
        for bad in [
            sandbox.SandboxUnavailable("synthetic isolation failure"),
            self.log("A", source_sha256="0" * 64),
            self.log("B"),
        ]:
            self.worker.side_effect = [self.log("A"), bad]
            r = self.reproduce("A")
            self.assertEqual(len(r["runs"]), 2)
            self.assertEqual(r["runs"][-1]["stage"], "isolation")
            self.assertIsNone(r["cost"]["replay_seconds"])
            self.assertFalse(r["automatic"]["outputs_replayed"])

    def test_answers_are_rechecked_before_a_frozen_replay(self):
        item = output("B")
        item["values"]["x"] = 2.1
        r = self.reproduce("B", item)
        self.assertEqual(r["runs"][0]["error"], "replay_value_mismatch")
        self.frozen.assert_not_called()
        item["values"]["x"] = 2.000000001
        r = self.reproduce("B", item)
        self.assertTrue(r["automatic"]["outputs_replayed"])
        self.assertEqual(self.engine.replay.call_count, 3)
        self.engine.replay.assert_called_with(item["record"])
        self.engine.call_tool.assert_not_called()
        self.assertIn("record_to_output", r["manual_review"])
        self.assertFalse(self.audit(r, outputs_supported=False)["reproduced"])

    def test_no_replay_of_code_or_non_model_tools(self):
        for tool in ("check_certificate", "check_lean", "run_trials", "export_cover", "execute"):
            data = output("C")
            data["record"]["tool"] = tool
            r = self.reproduce("C", data)
            self.assertEqual(r["runs"][0]["error"], "disallowed_record_tool")
        for location in ("record", "arguments", "lean_request"):
            data = output("C")
            target = data["record"]["arguments"] if location == "arguments" else data[location]
            target["source"] = "untrusted text"
            r = self.reproduce("C", data)
            self.assertEqual(r["status"], "failed")
        self.frozen.assert_not_called()
        self.engine.call_tool.assert_not_called()

    def test_failed_replay_or_record_mismatch_blocks_lean(self):
        self.engine.replay.side_effect = [
            ValueError("replay_mismatch"),
            {"tool": "compile_model", "status": "reproduced"},
            {"tool": "run_model", "status": "unchecked"},
        ]
        r = self.reproduce("C")
        self.assertEqual(r["status"], "failed")
        self.assertEqual(r["runs"][0]["error"], "replay_mismatch")
        self.assertFalse(r["automatic"]["outputs_replayed"])
        self.engine.call_tool.assert_not_called()

    def test_require_a_public_frozen_numeric_model(self):
        item = output("C")
        item["record"]["arguments"]["model"]["kind"] = "unsupported.solver"
        r = self.reproduce("C", item)
        self.assertEqual(r["runs"][0]["error"], "unknown_model_kind")
        self.engine.replay.assert_not_called()
        self.engine.call_tool.assert_not_called()

    def test_eligible_certificate_logged_three_times_separate_medians(self):
        times = [0, 1, 3, 6, 8, 10, 11, 12, 15, 16, 20, 21]
        with patch.object(repro.time, "monotonic", side_effect=times):
            r = self.reproduce("C")
        self.assertEqual(r["status"], "automatic_pass")
        self.assertEqual(r["timings"], {"replay_seconds": [6, 4, 6], "lean_seconds": [2, 1, 4]})
        self.assertEqual(r["cost"], {"replay_seconds": 6, "lean_seconds": 2})
        self.assertEqual(self.engine.call_tool.call_count, 3)
        self.engine.call_tool.assert_called_with("check_certificate", REQUEST)
        self.assertTrue(r["automatic"]["proved"])
        for row in r["runs"]:
            proof = row["certificate"]
            self.assertNotIn("source", proof)
            self.assertIn("source_sha256", proof)
            self.assertEqual(proof["evidence"]["theorem"], "proved_conditional")
        self.assertIn("theorem_scope", r["manual_review"])
        self.assertIn("independence", r["manual_review"])
        audit = self.audit(r)
        self.assertTrue(audit["proved"])
        self.assertFalse(audit["independent"])
        self.assertFalse(self.audit(r, theorem_in_scope=False)["proved"])
        review._audit(audit, missing=False)

    def test_ineligible_still_requires_independent_method_and_explanation(self):
        item = output("C", eligible=False)
        r = self.reproduce("C", item, eligible=False)
        self.assertEqual(r["status"], "automatic_pass")
        self.assertIsNone(r["cost"]["lean_seconds"])
        self.assertFalse(self.audit(r)["proved"])
        self.assertFalse(self.audit(r)["independent"])
        self.assertIn("ineligibility_reason", r["manual_review"])
        self.assertEqual(self.reproduce("C", item)["status"], "failed")
        self.parsed["lean_scope"] = ""
        r = self.reproduce("C", item, eligible=False)
        self.assertEqual(r["runs"][0]["error"], "missing_check_scope")
        self.engine.call_tool.assert_not_called()

    def test_proof_requires_same_candidate_and_transfer_even_when_boolean_equals_zero(self):
        for change in (False, 1, "0"):
            item = output("C")
            item["lean_request"]["model"]["parameters"]["phi"] = change
            r = self.reproduce("C", item)
            self.assertEqual(r["runs"][0]["error"], "certificate_binding_mismatch")
        item = output("C")
        args = {
            "model": {"kind": "exchange.cobb_douglas"},
            "transfer": {"from": "P", "to": "Q", "amount": "1/2", "good": "food"},
        }
        item["record"].update(tool="counterfactual", arguments=deepcopy(args))
        item["lean_request"] = deepcopy(args)
        item["lean_request"]["transfer"]["amount"] = "1/3"
        self.assertEqual(self.reproduce("C", item)["status"], "failed")
        self.engine.call_tool.assert_not_called()
        item["lean_request"] = deepcopy(args)
        proof = certificate()
        proof.update(
            library="EconSpec",
            theorem="EconSpec.certify",
            evidence={"theorem": "proved", "calculation": "verified"},
            axioms={"EconSpec.certify": [], "coefficients": [], "checked": [], "quantities": []},
        )
        self.engine.call_tool.return_value = proof
        self.assertTrue(self.reproduce("C", item)["automatic"]["proved"])
        self.engine.call_tool.assert_called_with("check_certificate", args)

    def test_high_precision_mismatch_cannot_round_into_a_matching_request(self):
        text = json.dumps(output("C")).replace('"phi": 0', '"phi": 0.1')
        changed = text.replace('"phi": 0.1', '"phi": 0.100000000000000001', 1)
        self.assertEqual(self.reproduce("C", changed)["status"], "failed")
        self.engine.call_tool.assert_not_called()

    def test_failed_or_partial_certificate_is_not_upgraded_by_a_human(self):
        for key, value in (
            ("status", "unchecked"),
            ("lean", "Lean (version 4.24.01, synthetic)"),
            ("toolchain", "other"),
            ("theorem", "EconSpec.certify"),
            ("evidence", {"calculation": "verified", "theorem": "proved"}),
            ("assumptions", []),
            ("binding", {}),
            ("axioms", {"checked": []}),
            ("axioms", {"checked": ["sorryAx"], "EconSpec.DataCompute.zero_privacy": []}),
        ):
            with self.subTest(key=key, value=value):
                self.engine.call_tool.return_value = certificate() | {key: value}
                r = self.reproduce("C")
                self.assertEqual(r["status"], "failed")
                self.assertFalse(self.audit(r)["proved"])
        self.engine.call_tool.side_effect = [
            certificate(),
            ValueError("missing_lean"),
            certificate(),
        ]
        r = self.reproduce("C")
        self.assertIsNone(r["timings"]["lean_seconds"])
        self.assertIsNotNone(r["runs"][1]["certificate_seconds"])
        self.assertFalse(self.audit(r)["proved"])

    def test_production_and_multitheorem_templates_require_each_bound_audit(self):
        for kind in (
            "static.competitive",
            "policy.instrument_mix",
            "growth.knowledge_compute",
            "olg.diamond",
        ):
            with self.subTest(kind=kind):
                library, theorem, verdict = repro._TEMPLATES[kind]
                proof = certificate()
                proof.update(
                    library=library,
                    theorem=theorem,
                    evidence={"calculation": "verified", "theorem": verdict},
                )
                names = {theorem, "checked", "coefficients"}
                if kind == "static.competitive":
                    names.update(repro._PRODUCTION)
                    names.add("quantities")
                else:
                    names.add("parameters")
                    proof["binding"]["theorems"] = sorted(names)
                proof["axioms"] = {name: ["Classical.choice", "propext"] for name in names}
                self.engine.call_tool.return_value = proof
                item = output("C")
                item["record"]["arguments"]["model"]["kind"] = kind
                item["lean_request"]["model"]["kind"] = kind
                self.assertTrue(self.reproduce("C", item)["automatic"]["proved"])
                del proof["axioms"]["coefficients"]
                self.assertFalse(self.reproduce("C", item)["automatic"]["proved"])

    def test_inconsistent_engine_inputs_do_not_form_one_reproduction(self):
        item = output("B")
        item["record"]["arguments"]["model"]["parameters"]["phi"] = 1
        self.worker.side_effect = [self.log("B"), self.log("B", item), self.log("B")]
        r = self.reproduce("B")
        self.assertEqual(r["reason"], "different_engine_inputs")
        self.assertFalse(self.audit(r)["reproduced"])

    def test_audit_requires_manual_findings_and_matching_receipt(self):
        r = self.reproduce("A")
        for change in (
            {"compliant": 1},
            {"independent": None},
            {"evidence": " "},
            {"costs": {"replay_seconds": 7}},
            {"costs": {"output_tokens": 0.5}},
            {"receipt": receipt(self.parsed) | {"submission_sha256": "0" * 64}},
            {"receipt": receipt(self.parsed) | {"answer": {}}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.audit(r, **change)
        audit = self.audit(r, costs={"usd": 0, "review_seconds": 11})
        self.assertEqual(audit["cost"]["usd"], 0)
        self.assertIsNone(audit["cost"]["input_tokens"])
        self.assertIn(review.digest(r), audit["evidence"])
        self.assertFalse(self.audit(r, compliant=False)["compliant"])


class PackageBinding(unittest.TestCase):
    def test_frozen_coordinator_rejects_checkout_or_digest_drift(self):
        digest = self.enterContext(patch.object(sandbox, "engine_digest", return_value="d" * 64))
        spec = self.enterContext(patch.object(repro.importlib.util, "find_spec"))
        load = self.enterContext(patch.object(repro.importlib, "import_module"))
        self.enterContext(patch.object(repro, "sys", SimpleNamespace(modules={})))
        spec.return_value = SimpleNamespace(origin="/elsewhere/econspec/__init__.py")
        with (
            self.assertRaises(sandbox.SandboxUnavailable),
            repro._frozen_engine(ROOT, "d" * 64, formal=False),
        ):
            self.fail("Untrusted origin")
        load.assert_not_called()
        spec.return_value = SimpleNamespace(origin=str(ROOT / "econspec" / "__init__.py"))
        load.return_value = SimpleNamespace(__path__=[str(ROOT / "econspec")])
        digest.side_effect = ["d" * 64, "a" * 64]
        with (
            self.assertRaises(sandbox.SandboxUnavailable),
            repro._frozen_engine(ROOT, "d" * 64, formal=False),
        ):
            pass
