"""Only synthetic reviews. No archive, private assignments or submitted programs."""

import csv
import io
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from tests.test_trial_review import absence, audit, review, submission
from tools import trial_review as blind
from tools import trial_review_stats as stats

study = blind.study
IDS = [f"H{i:016x}" for i in range(360)]


def synthetic_inputs(*, dispute=True, empty=False):
    plan = study.schedule(IDS, bytes(32))
    mapping = blind.registry(plan, IDS)
    receipts = [submission(a) for a in plan]
    if empty:
        for row in receipts:
            absence(row)
    else:
        for row, status in zip(receipts[-4:], ("missing", "timeout", "error", "invalid")):
            if status != "invalid":
                absence(row)
            row.update(receipt_status=status, answer=None, summary=None)
        for assignment, row in zip(plan[:3], receipts[:3]):
            row["summary"]["ownership"] = "=PRIVATE_SUMMARY"
            row["answer"]["values"] = {"=PRIVATE_VALUE": 1}
            if assignment["arm"] == "A":
                row["answer"].update(status="abstain", values={}, claims=[])

    audits = [audit(r) for r in receipts]
    audits[0].update(compliant=False, edits=2, evidence="=PRIVATE_AUDIT")
    packet = blind.prepare(mapping, receipts)
    first = review(packet, "PRIVATE_FIRST")
    second = review(packet, "PRIVATE_SECOND")
    inputs = {
        "plan": plan,
        "receipts": receipts,
        "first": first,
        "second": second,
        "audits": audits,
    }
    if empty:
        return inputs

    def by_arm(form):
        index = {row["run"]: row for row in form["rows"]}
        return {a["arm"]: index[a["run"]] for a in plan[:3] if a["run"] in index}

    left, right = by_arm(first), by_arm(second)
    left["A"].update(guess="A", evidence="=PRIVATE_REASON")
    left["B"]["guess"] = "C"
    left["C"]["guess"] = "C"
    right["A"]["guess"] = "B"
    if dispute:
        right["A"].update(checks=[False, False, True], wrong_model=True, unfounded=True)
        right["B"]["checks"] = [False, True, False]
        _, blank = blind.compare(packet, first, second)
        third = review(blank, "PRIVATE_THIRD")
        last = by_arm(third)
        # Third votes against consensus on A/check3, B/check2 and both B flags.
        last["A"].update(checks=[False, True, False], wrong_model=True, guess="A")
        last["B"].update(checks=[False] * 3, wrong_model=True, unfounded=True)
        inputs["third"] = third
    return inputs


def rows(files, table):
    return list(csv.DictReader(io.StringIO(files[f"review-{table}.csv"])))


class TrialReviewStatsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = synthetic_inputs()
        cls.files = stats.render(**cls.inputs, synthetic=True)

    def test_raw_agreement_and_changes_only_on_disputed_votes(self):
        expected = {
            "check1": (2, 2, 0, 0, 2),
            "check2": (1, 0, 1, 1, 0),
            "check3": (1, 1, 0, 0, 1),
            "wrong_model": (1, 1, 0, 1, 0),
            "unfounded": (1, 0, 1, 0, 1),
            "all_fields": (2, 2, 1, None, None),
        }
        table = rows(self.files, "agreement")
        self.assertEqual([r["field"] for r in table], list(expected))
        keys = (
            "disagree",
            "changed_from_first",
            "changed_from_second",
            "disputed_true",
            "disputed_false",
        )
        for row in table:
            counts = expected[row["field"]]
            self.assertEqual(tuple(int(row[k]) if row[k] else None for k in keys), counts)
            self.assertEqual(int(row["n"]), 2156)
            self.assertEqual(int(row["agree"]), 2156 - counts[0])
            self.assertEqual(float(row["rate"]), (2156 - counts[0]) / 2156)

    def test_reviewable_abstentions_and_distinct_guess_denominators(self):
        (coverage,) = rows(self.files, "coverage")
        self.assertEqual(coverage["scheduled"], "2160")
        self.assertEqual(coverage["submitted"], "2156")
        self.assertEqual(coverage["excluded_from_review"], "4")
        singles = ("missing", "timeout", "error", "invalid", "abstain")
        singles += ("edited_runs", "noncompliant")
        for key in singles:
            self.assertEqual(coverage[key], "1")
        expected = {
            "first": (2156, 1, 0, 2, 2153, 3, 2, 2 / 3),
            "second": (2156, 0, 1, 0, 2155, 1, 0, 0),
            "third": (2, 1, 0, 0, 1, 1, 1, 1),
        }
        table = rows(self.files, "guesses")
        self.assertEqual([r["reviewer"] for r in table], list(expected))
        keys = ("n", "A", "B", "C", "null", "valid", "hits", "hit_rate")
        for row in table:
            self.assertEqual(tuple(float(row[k]) for k in keys), expected[row["reviewer"]])

    def test_no_dispute_no_guesses_and_no_submissions(self):
        data = synthetic_inputs(dispute=False)
        for row in data["first"]["rows"]:
            row["guess"] = None
        files = stats.render(**data, synthetic=True)
        self.assertTrue(all(float(r["rate"]) == 1 for r in rows(files, "agreement")))
        first, second, third = rows(files, "guesses")
        self.assertEqual(first["hit_rate"], "")
        self.assertEqual(first["null"], "2156")
        self.assertEqual(second["n"], "2156")
        self.assertEqual(third["hit_rate"], "")
        self.assertEqual(third["n"], "0")
        with self.assertRaises(ValueError):
            stats.render(**data, third=self.inputs["third"], synthetic=True)
        files = stats.render(**synthetic_inputs(empty=True), synthetic=True)
        for row in rows(files, "agreement"):
            self.assertEqual((row["n"], row["agree"], row["rate"]), ("0", "0", ""))
        for row in rows(files, "guesses"):
            self.assertEqual((row["n"], row["null"], row["hit_rate"]), ("0", "0", ""))
        self.assertIn("—", files["review.md"])

    def test_every_vote_disputed_and_mixed_final_rows(self):
        plan = self.inputs["plan"]
        receipts = [submission(a) for a in plan]
        audits = [audit(r) for r in receipts]
        packet = blind.prepare(blind.registry(plan, IDS), receipts)
        first, second, third = (review(packet, role) for role in ("one", "two", "three"))
        for row in second["rows"]:
            row.update(checks=[False] * 3, wrong_model=True, unfounded=True)
        for row in third["rows"]:
            row.update(checks=[True, False, True], wrong_model=True, guess="C")
        with patch.object(blind, "merge", wraps=blind.merge) as merge:
            files = stats.render(plan, receipts, first, second, audits, third, synthetic=True)
            merge.assert_called_once()
        for row in rows(files, "agreement"):
            self.assertEqual(int(row["disagree"]), 2160)
            self.assertEqual(float(row["rate"]), 0)
            changes = int(row["changed_from_first"]) + int(row["changed_from_second"])
            self.assertEqual(changes, 4320 if row["field"] == "all_fields" else 2160)
        adjudicator = rows(files, "guesses")[-1]
        self.assertEqual((adjudicator["valid"], adjudicator["hits"]), ("2160", "720"))
        self.assertEqual(float(adjudicator["hit_rate"]), 1 / 3)

    def test_no_private_text_no_mutation_or_dependence_on_row_order(self):
        data = json.loads(json.dumps(self.inputs))
        for key in ("plan", "receipts", "audits"):
            data[key].reverse()
        for key in ("first", "second", "third"):
            data[key]["rows"].reverse()
        snapshot = json.dumps(data)
        self.assertEqual(stats.render(**data, synthetic=True), self.files)
        self.assertEqual(json.dumps(data), snapshot)
        self.assertIn("合成资料", self.files["review.md"])
        for name, body in self.files.items():
            if name.endswith(".csv"):
                values = csv.DictReader(io.StringIO(body))
                self.assertTrue(all(r["synthetic"] == "1" for r in values))
            for marker in (
                "PRIVATE_",
                "EconSpec",
                "private_program",
                "2026-",
                "f" * 64,
                self.inputs["first"]["batch"],
            ):
                self.assertNotIn(marker, body)
            for row in data["plan"]:
                self.assertNotIn(row["run"], body)
                self.assertNotIn(row["id"], body)

    def test_exact_public_item_set_required_outside_synthetic_mode(self):
        manifest = {
            "schema": "econspec.holdout.commitments.v2",
            "algorithm": "sha256",
            "counts": study.COUNTS,
            "families": study.FAMILIES,
            "items": [
                {"id": name, "question": f"{i * 2:064x}", "reference": f"{i * 2 + 1:064x}"}
                for i, name in enumerate(IDS)
            ],
        }
        with patch.object(study, "read", return_value=manifest) as read:
            files = stats.render(**self.inputs)
            read.assert_called_once_with(study.PUBLIC)
            self.assertEqual(rows(files, "coverage")[0]["synthetic"], "0")
            manifest["items"][0]["id"] = "Hffffffffffffffff"
            with self.assertRaisesRegex(ValueError, "allocation"):
                stats.render(**self.inputs)
        with self.assertRaises(ValueError):
            stats.render(**self.inputs, synthetic="false")

    def test_tampering_fails_closed_without_echoing_private_data(self):
        data = self.inputs
        plan, receipts, audits = (data[k] for k in ("plan", "receipts", "audits"))
        first, second, third = (data[k] for k in ("first", "second", "third"))
        judged = next(r for r in first["rows"] if r["status"] != "missing")
        absent = next(r for r in first["rows"] if r["status"] == "missing")
        cases = (
            (data, "plan", plan[:-1]),
            (data, "plan", plan[:-1] + plan[:1]),
            (plan[0], "arm", plan[1]["arm"]),
            (data, "receipts", receipts[:-1]),
            (receipts[0], "received_at", "PRIVATE_TIME"),
            (receipts[0]["summary"], "ownership", "Neutral but changed"),
            (first, "batch", "0" * 64),
            (second, "reviewer", first["reviewer"].lower()),
            (judged, "guess", "D"),
            (judged, "checks", [True, 1, False]),
            (absent, "guess", "A"),
            (data, "third", None),
            (third, "rows", third["rows"][:-1]),
            (third, "rows", second["rows"]),
            (third, "reviewer", second["reviewer"].lower()),
            (third["rows"][0], "evidence", ""),
            (data, "audits", audits[:-1] + audits[:1]),
            (audits[0], "edits", -1),
            (audits[-1], "reproduced", True),
        )
        for i, (obj, key, bad) in enumerate(cases):
            with self.subTest(case=i, field=key), patch.dict(obj, {key: bad}):
                with self.assertRaises(ValueError) as caught:
                    stats.render(**data, synthetic=True)
                self.assertNotIn("PRIVATE_", str(caught.exception))
                self.assertNotIn(plan[0]["run"], str(caught.exception))

    def test_isolated_sibling_import(self):
        script = (
            "import runpy, sys; "
            "module = runpy.run_path(sys.argv[1]); "
            "assert callable(module['render'])"
        )
        subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", script, stats.__file__],
            check=True,
        )
