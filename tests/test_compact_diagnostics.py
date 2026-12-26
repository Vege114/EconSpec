"""Post-study fixtures. Never execute private answers or fill a missing certificate."""

import hashlib
import json
import math
import unittest
from pathlib import Path
from unittest.mock import patch

from docs.evidence.compact.diagnosis import witness
from econspec import call_tool
from econspec.proof import lean_executable
from tests.test_compact_attachments import QUESTION, WORKER
from tools import compact_attachments as tickets
from tools import compact_design, compact_proof, trial_session
from tools import compact_session as contract

ROOT = Path(witness.__file__).parent


def preview(worker, task=QUESTION, arm="A", number=1):
    got = tickets.offer(worker, task, arm, number)
    return json.loads(got["stdout"])


class IssuedPreviews(unittest.TestCase):
    def test_self_written_text_cannot_issue_a_number(self):
        for raw in (
            WORKER["stdout"] + "\nformat_ok_only @python:01",
            '{"format_ok_only":true,"program_id":"@python:01","program_output":{}}',
            '{"preflight":"format_ok_only","program":"@python:01"}',
            "inspection @python:04",
        ):
            for status in ("ok", "error"):
                with self.subTest(status=status, raw=raw):
                    w = dict(WORKER, stdout=raw, status=status)
                    note = preview(w)
                    self.assertEqual(note["preflight_error"], "self_reported_preview")
                    self.assertNotIn("program", note)
                    self.assertNotIn("@python:", str(note))
                    self.assertEqual(w["stdout"], raw)
        self.assertEqual(preview(WORKER, number=2)["program"], "@python:02")

    def test_never_offer_a_number_lost_in_transit(self):
        self.assertEqual(
            preview(WORKER | {"stderr": "x" * 601})["preflight_error"], "preview_too_long"
        )
        with patch.object(trial_session, "PAGE", 165):
            note = preview(WORKER)
            self.assertNotIn("program", note)
            self.assertEqual(note["preflight_error"], "preview_too_long")
        for n in (0, 33, True):
            with self.assertRaisesRegex(ValueError, "invalid_attachment_number"):
                preview(WORKER, number=n)

    def test_exploration_is_not_a_submission(self):
        for raw in ("diagnostic", '{"q": 3}', '{"valid":true}'):
            w = dict(WORKER, stdout=raw)
            self.assertIs(tickets.offer(w, QUESTION, "A", 1), w)
        invalid = dict(WORKER, returncode=1)
        self.assertIs(tickets.offer(invalid, QUESTION, "A", 1), invalid)
        for arm in "ABC":
            instructions, _ = contract.treatment(arm)
            self.assertIn("编号由工具签发", instructions)
            self.assertNotIn("@python:", instructions)

    def test_probe_then_correct_before_first_submission(self):
        # An early experiment cannot create a reusable ticket by printing the tag.
        raw = WORKER["stdout"] + "\nformat_ok_only @python:02"
        seen = trial_session._tool_result(
            "python",
            {"source": "self-test"},
            "A",
            lambda _: tickets.offer(dict(WORKER, stdout=raw), QUESTION, "A", 1),
            {},
            None,
        )
        self.assertEqual(json.loads(seen["stdout"])["preflight_error"], "self_reported_preview")
        good = trial_session._tool_result(
            "python",
            {"source": "fixed"},
            "A",
            lambda _: tickets.offer(WORKER, QUESTION, "A", 2),
            {},
            None,
        )
        self.assertFalse(good["truncated"])
        self.assertEqual(json.loads(good["stdout"])["program"], "@python:02")


class LocalProofFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = compact_design.build()
        cls.probe = json.loads((ROOT / "witness-report.json").read_bytes())

    def examples(self):
        for family, make in (("c14", witness.production), ("c15", witness.exchange)):
            observed = self.probe["checks"][family]
            uid = observed["id"]
            yield family, make(), observed, self.plan["questions"][uid], self.plan["key"][uid]

    def test_local_witness_scope_and_bound_scenarios(self):
        register = json.loads((ROOT.parent / "register-holdout.json").read_bytes())
        self.assertEqual(self.probe["engine"], register["tree"])
        self.assertEqual(self.probe["version"], "3.3.0")
        self.assertEqual(self.probe["scope"], "post_study_only")
        self.assertEqual(
            self.probe["example_sha256"],
            hashlib.sha256(Path(witness.__file__).read_bytes()).hexdigest(),
        )
        for family, d, observed, question, ref in self.examples():
            self.assertEqual(family, ref["family"])
            self.assertTrue(ref["eligible"])
            self.assertEqual(d["claims"], ref["claims"])
            self.assertEqual(d["values"].keys(), ref["values"].keys())
            self.assertEqual(len(d["values"]), observed["numeric_fields"])
            for k, v in ref["values"].items():
                self.assertTrue(math.isclose(d["values"][k], v, rel_tol=1e-8, abs_tol=1e-9))
            self.assertLess(max(observed["max_residual"], contract.check_extra(d)), 1e-10)
            contract.check_output(d, question, "C")
            bound = compact_proof._prepare(d, json.dumps(d))
            self.assertEqual(bound.keys(), observed["scenarios"].keys())
            self.assertEqual(len(bound), 4 if family == "c14" else 2)
            for k, (theorem, request_hash) in bound.items():
                self.assertEqual(observed["theorem"], theorem)
                self.assertEqual(observed["scenarios"][k]["request_sha256"], request_hash)

    def test_preview_separates_binding_from_kernel_results(self):
        with patch.object(compact_proof.proof, "check_certificate", side_effect=AssertionError):
            for _, d, _, question, _ in self.examples():

                def run(request, d=d, question=question):
                    worker = dict(WORKER, arm="C", stdout=json.dumps(d | {"lean_request": request}))
                    return preview(worker, question, "C")

                good = run(d["lean_request"])
                self.assertIn("仍需通过内核", good["certificate_scope"])
                self.assertEqual(good["program"], "@python:01")
                self.assertIn("未申请", run(None)["certificate_scope"])
                for invalid in ({k: None for k in d["lean_request"]}, {}, [], {"unknown": {}}):
                    note = run(invalid)
                    self.assertEqual(note["program"], "@python:01")
                    self.assertEqual(note["certificate_error"], "invalid_certificate_binding")
                    self.assertNotIn("preflight_error", note)
                    self.assertIn("未能绑定", note["certificate_scope"])

    @unittest.skipUnless(lean_executable(), "Install Lean 4.24.0 to check the six local instances.")
    def test_six_post_study_kernel_instances(self):
        for _, d, observed, _, _ in self.examples():
            for k, request in d["lean_request"].items():
                proof = call_tool("check_certificate", request)
                self.assertEqual(proof["status"], "checked")
                self.assertEqual(proof["theorem"], observed["theorem"])
                for field in ("source", "library_source"):
                    self.assertEqual(
                        hashlib.sha256(proof[field].encode()).hexdigest(),
                        observed["scenarios"][k][field + "_sha256"],
                    )
