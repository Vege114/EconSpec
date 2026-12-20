"""Adversarial controls for blind review, using artificial labels and no real submissions."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from tools import protocol_v2 as study
from tools import trial_review as blind


def submission(assignment):
    return {
        "run": assignment["run"],
        "receipt_status": "submitted",
        "received_at": "2026-01-01T00:00:00+08:00",
        "source_sha256": "f" * 64,
        "answer": {
            "id": assignment["id"],
            "status": "solved",
            "values": {"synthetic": 1},
            "claims": [True, False],
            "assumptions": ["Raw text with method label EconSpec"],
            "questions": [],
            "limitations": [],
        },
        "summary": {key: f"Neutral {key}" for key in blind.SUMMARY},
        "private_program": "raise ValueError('never run submitted code')",
    }


def absence(row):
    row.update(
        receipt_status="timeout", answer=None, summary=None, source_sha256=None, received_at=None
    )


def review(packet, alias):
    form = deepcopy(packet)
    form["reviewer"] = alias
    for row in form["rows"]:
        if row["status"] != "missing":
            row.update(
                checks=[True] * 3,
                wrong_model=False,
                unfounded=False,
                evidence="Source row in the blind summary",
            )
    return form


def audit(row):
    complete = row["answer"] is not None
    return {
        "run": row["run"],
        "reproduced": complete,
        "compliant": True,
        "independent": complete,
        "eligible": False,
        "proved": False,
        "cost": dict.fromkeys(study.COSTS),
        "edits": 0,
        "evidence": "Archived command or failure log",
    }


class TrialReviewTests(unittest.TestCase):
    def setUp(self):
        self.names = ["H0123456789abcdef"]
        self.allocation = study.schedule(self.names, bytes(32))
        self.mapping = blind.registry(self.allocation, self.names)
        self.receipts = [submission(a) for a in self.allocation]
        absence(self.receipts[0])
        self.audits = [audit(r) for r in self.receipts]
        self.packet = blind.prepare(self.mapping, self.receipts)
        self.first = review(self.packet, "one")
        self.second = review(self.packet, "two")
        self.valid = next(r for r in self.second["rows"] if r["status"] == "solved")

    def merge(self, third=None):
        return blind.merge(self.mapping, self.receipts, self.first, self.second, self.audits, third)

    def test_fields_are_projected_and_order_hides_schedule(self):
        raw = json.dumps(self.packet)
        for text in ("EconSpec", "private_program", "sha256", "time", "2026-", "S1", "arm"):
            self.assertNotIn(text, raw)
        self.assertEqual(self.packet, blind.prepare(self.mapping, list(reversed(self.receipts))))
        self.assertEqual([r["run"] for r in self.packet["rows"]], sorted(self.mapping))
        for text in ("使用Python代码", "EconSpec", "A组", "arm C", "test.lean", "https://hidden"):
            self.receipts[-1]["summary"]["agents"] = text
            with self.assertRaisesRegex(ValueError, "redaction"):
                blind.prepare(self.mapping, self.receipts)

    def test_coverage_includes_all_missing_sessions_without_inflating_agreement(self):
        rows, report = self.merge()
        self.assertEqual(report["all_fields"], {"n": 5, "agree": 5, "rate": 1})
        self.assertEqual(report["missing"], 1)
        self.assertEqual(len(rows), 6)
        absent = next(r for r in rows if not r["answer"])
        self.assertFalse(absent["reproduced"])
        self.assertEqual(absent["checks"], [False] * 3)
        self.assertIn("timeout", absent["evidence"])
        ref = {
            "id": self.names[0],
            "family": "synthetic",
            "stratum": "complete",
            "values": {"synthetic": 1},
            "claims": [True, False],
        }
        for a in self.allocation:
            r = next(x for x in rows if x["run"] == a["run"])
            self.assertEqual(study.score(a, ref, r)["passed"], r["answer"] is not None)
        for row in self.receipts:
            absence(row)
        packet = blind.prepare(self.mapping, self.receipts)
        result, remaining = blind.compare(packet, review(packet, "one"), review(packet, "two"))
        self.assertEqual(result["missing"], 6)
        self.assertIsNone(result["all_fields"]["rate"])
        self.assertFalse(remaining["rows"])

    def test_disagreement_requires_distinct_adjudicator_and_preserves_consensus(self):
        self.valid["checks"][1] = False
        self.valid["wrong_model"] = True
        report, packet = blind.compare(self.packet, self.first, self.second)
        self.assertEqual(report["all_fields"]["rate"], 0.8)
        self.assertEqual(report["by_field"]["check1"]["rate"], 1)
        self.assertEqual(report["by_field"]["check2"]["rate"], 0.8)
        self.assertEqual(len(packet["rows"]), 1)
        self.assertEqual(packet["rows"][0]["checks"], [None] * 3)
        self.assertEqual(packet["rows"][0]["evidence"], "")
        for trial in (None, review(packet, "ONE"), review(self.packet, "three")):
            with self.assertRaises(ValueError):
                self.merge(trial)
        third = review(packet, "third")
        third["rows"][0]["checks"] = [False, False, False]
        rows, _ = self.merge(third)
        decided = next(r for r in rows if r["run"] == self.valid["run"])
        self.assertEqual(decided["checks"], [True, False, True])
        self.assertFalse(decided["wrong_model"])

    def test_bad_receipt_or_replaced_submission_cannot_be_graded(self):
        for key, invalid in (("source_sha256", "invalid"), ("received_at", "2026-01-01T00:00:00")):
            ledger = deepcopy(self.receipts)
            ledger[1][key] = invalid
            with self.assertRaises(ValueError):
                blind.prepare(self.mapping, ledger)
        with self.assertRaises(ValueError):
            blind.registry(self.allocation[1:], self.names)
        for ledger in (self.receipts[1:], self.receipts + self.receipts[:1]):
            with self.assertRaises(ValueError):
                blind.prepare(self.mapping, ledger)
        self.receipts[1]["answer"]["values"]["synthetic"] = 2
        with self.assertRaisesRegex(ValueError, "batch"):
            self.merge()

    def test_reviewers_cannot_edit_material_or_certify_absent_attempts(self):
        for field, invalid in (("checks", [1, True, True]), ("evidence", ""), ("summary", {})):
            bad = deepcopy(self.first)
            next(r for r in bad["rows"] if r["status"] == "solved")[field] = invalid
            with self.assertRaises(ValueError):
                blind.compare(self.packet, bad, self.second)
        self.audits[0]["reproduced"] = True
        with self.assertRaises(ValueError):
            self.merge()
        self.audits[0]["reproduced"] = False
        self.audits.pop()
        with self.assertRaises(ValueError):
            self.merge()

    def test_timing_medians_and_proof_scope_are_checked_before_merge(self):
        row = self.audits[1]
        row["cost"].update(replay_seconds=3, lean_seconds=1)
        row["timings"] = {"replay_seconds": [3, 2, 5], "lean_seconds": [2, 0, 1]}
        self.merge()
        row["cost"]["replay_seconds"] = 4
        with self.assertRaises(ValueError):
            self.merge()
        row["cost"]["replay_seconds"] = 3
        row["proved"] = True
        with self.assertRaises(ValueError):
            self.merge()
        row["eligible"] = True
        with self.assertRaises(ValueError):
            self.merge()

    def test_never_overwrite_locked_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "forms"
            blind.write_new(dest, {"blind.json": self.packet})
            with self.assertRaises(FileExistsError):
                blind.write_new(dest, {"blind.json": {}})
            self.assertEqual(study.read(dest / "blind.json"), self.packet)


if __name__ == "__main__":
    unittest.main()
