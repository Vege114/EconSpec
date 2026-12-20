"""Synthetic controls only. These fixtures contain no questions from the holdout."""

import csv
import hashlib
import io
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from copy import deepcopy

from tools import protocol_v2 as study


def synthetic_design():
    refs = {}
    items = []
    for kind, n in study.COUNTS.items():
        for i in range(n):
            index = len(items)
            name = f"H{index:016x}"
            items.append(
                {
                    "id": name,
                    "question": f"{index * 2:064x}",
                    "reference": f"{index * 2 + 1:064x}",
                }
            )
            refs[name] = {
                "id": name,
                "status": study.EXPECTED[kind],
                "stratum": kind,
                "family": f"{kind}{i // study.PER_FAMILY[kind]}",
                "assumptions": ["first", "second", "third"],
                "values": {"synthetic": 1.0} if kind == "complete" else {},
                "claims": [True, False] if kind == "complete" else [],
                "questions": ["missing?"] if kind == "incomplete" else [],
                "limitations": ["outside"] if kind == "unsupported" else [],
            }
    manifest = {
        "schema": "econspec.holdout.commitments.v2",
        "algorithm": "sha256",
        "counts": study.COUNTS,
        "families": study.FAMILIES,
        "items": items,
    }
    return manifest, refs


def review(assignment, ref):
    return {
        "run": assignment["run"],
        "answer": {k: deepcopy(v) for k, v in ref.items() if k not in ("stratum", "family")},
        "evidence": "synthetic control",
        "checks": [True] * 3,
        "edits": 0,
        "reproduced": True,
        "compliant": True,
        "wrong_model": False,
        "unfounded": False,
        "independent": assignment["arm"] == "C",
        "eligible": False,
        "proved": False,
        "cost": dict.fromkeys(study.COSTS),
    }


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.manifest, self.refs = synthetic_design()
        self.items = study.item_ids(self.manifest)
        self.seed = bytes(32)

    def test_published_commitments_are_frozen_without_opening_the_bank(self):
        self.assertEqual(
            hashlib.sha256(study.PUBLIC.read_bytes()).hexdigest(),
            "94384fe44c0f8793496320e00f76af26c9cca8e8c9045f67bd83be97afbff295",
        )
        manifest = study.read(study.PUBLIC)
        self.assertEqual(set(manifest["artifacts"]), {"audit.py", "build.py", "handoff.md"})
        self.assertTrue(
            all(set(row) == {"id", "question", "reference"} for row in manifest["items"])
        )
        self.assertEqual(len(study.item_ids(manifest)), 360)
        self.assertEqual(study.design(manifest)["planned_sessions"], 2160)

    def test_public_design_power_and_rejection_of_duplicate_commitments(self):
        result = study.design(self.manifest)
        self.assertEqual(result["planned_sessions"], 2160)
        self.assertEqual(result["scope"], "planning_only")
        self.assertAlmostEqual(result["sensitivity"][0]["approximate_power"], 0.8711044)
        self.manifest["items"][1]["question"] = self.manifest["items"][0]["question"]
        with self.assertRaises(ValueError):
            study.design(self.manifest)

    def test_assigned_prompts_have_equal_limits_and_do_not_disclose_keys(self):
        a, b, c = [study.brief(arm) for arm in study.ARMS]
        self.assertEqual(a["budget"], b["budget"])
        self.assertEqual(b["budget"], c["budget"])
        self.assertTrue(c["instructions"].startswith(b["instructions"]))
        self.assertNotIn("Lean", a["instructions"] + b["instructions"])
        self.assertIn("Lean", c["instructions"])
        self.assertNotIn("240", c["instructions"])

    def test_balanced_reproducible_orders_and_anonymous_labels(self):
        run = study.schedule(self.items, self.seed)
        self.assertEqual(run, study.schedule(list(reversed(self.items)), self.seed))
        self.assertNotEqual(run, study.schedule(self.items, bytes([1]) * 32))
        self.assertEqual(len({r["run"] for r in run}), 2160)
        orders = Counter()
        for index in range(0, len(run), 3):
            block = run[index : index + 3]
            self.assertEqual(len({(r["system"], r["id"]) for r in block}), 1)
            orders[(block[0]["system"], "".join(r["arm"] for r in block))] += 1
        self.assertEqual(len(orders), 12)
        self.assertEqual(set(orders.values()), {60})
        with self.assertRaises(ValueError):
            study.schedule(self.items, b"")

    def test_numerical_semantic_and_claim_failures_are_distinct(self):
        assignment = {"id": self.items[0], "arm": "B", "run": "control"}
        ref = self.refs[assignment["id"]]
        row = review(assignment, ref)

        def result():
            return study.score(assignment, ref, row)

        for invalid in (True, "1", None, float("inf"), float("nan"), 1.00001):
            row["answer"]["values"]["synthetic"] = invalid
            self.assertFalse(result()["passed"])
        row["answer"]["values"]["synthetic"] = 1.000000001
        row["answer"]["claims"] = [1, True]
        self.assertTrue(result()["passed"])
        self.assertEqual(result()["claims"], {"true": "abstain", "false": "accept"})
        row["checks"][0] = False
        self.assertEqual(result()["omitted"], 1)
        self.assertFalse(result()["passed"])
        row.update(answer=None, checks=[False] * 3, reproduced=False)
        self.assertEqual(result()["omitted"], 3)
        self.assertEqual(result()["claims"], {"true": "abstain", "false": "abstain"})

    def test_required_questions_and_limitations_cannot_be_bypassed(self):
        for kind, field in (("incomplete", "questions"), ("unsupported", "limitations")):
            ref = next(r for r in self.refs.values() if r["stratum"] == kind)
            a = {"id": ref["id"], "arm": "A", "run": "other"}
            for key, replacement in ((field, []), ("claims", [True]), ("values", {"x": 1})):
                row = review(a, ref)
                self.assertTrue(study.score(a, ref, row)["passed"])
                row["answer"][key] = replacement
                self.assertFalse(study.score(a, ref, row)["passed"])

    def test_clustered_differences_keep_missing_runs_and_do_not_double_count_systems(self):
        assignments = study.schedule(self.items, self.seed)
        reviews = [review(a, self.refs[a["id"]]) for a in assignments]
        for a, row in zip(assignments, reviews):
            if self.refs[a["id"]]["family"] == "complete0" and a["arm"] == "A":
                row.update(answer=None, reproduced=False, checks=[False] * 3)
            if a["arm"] == "C":
                row["cost"]["review_seconds"] = 0
        result = study.analyze(assignments, self.refs, reviews)
        main = result["primary"]
        self.assertEqual(len(main["families"]), 24)
        self.assertAlmostEqual(main["difference"], 1 / 24)
        self.assertAlmostEqual(main["approximate_ci95"][0], (1 - study.T_CRITICAL[23]) / 24)
        self.assertAlmostEqual(main["leave_one_family_out"][0], 0)
        pooled = result["tables"]["complete"]["pooled"]
        self.assertEqual(pooled["arms"]["A"]["n"], 480)
        self.assertEqual(pooled["arms"]["A"]["passed"], 460)
        self.assertEqual(pooled["arms"]["A"]["claims"]["false"]["abstain"], 20)
        self.assertIsNone(pooled["paired"]["C-B"]["approximate_ci95"])
        self.assertEqual(pooled["arms"]["C"]["cost"]["review_seconds"]["median"], 0)
        self.assertIsNone(pooled["arms"]["B"]["cost"]["review_seconds"]["median"])
        for broken in (reviews[:-1], reviews[:-1] + reviews[:1]):
            with self.assertRaises(ValueError):
                study.analyze(assignments, self.refs, broken)
        with self.assertRaises(ValueError):
            study.analyze(assignments[:-1], self.refs, reviews[:-1])
        reviews[0]["eligible"] = True
        with self.assertRaises(ValueError):
            study.analyze(assignments, self.refs, reviews)
        reviews[0]["eligible"] = False
        self.refs[self.items[0]]["family"] = "wrong"
        with self.assertRaises(ValueError):
            study.analyze(assignments, self.refs, reviews)

    def test_proof_coverage_and_invalid_review_are_not_ignored(self):
        ref = self.refs[self.items[0]]
        a = {"id": ref["id"], "arm": "C", "run": "proof"}
        row = review(a, ref)
        row["eligible"] = True
        self.assertFalse(study.score(a, ref, row)["passed"])
        row["proved"] = True
        self.assertTrue(study.score(a, ref, row)["passed"])
        row["cost"]["usd"] = -1
        with self.assertRaises(ValueError):
            study.score(a, ref, row)

    def test_publication_outputs_only_use_aggregates_and_distinguish_missing_intervals(self):
        tasks = study.schedule(self.items, self.seed)
        rows = [review(a, self.refs[a["id"]]) for a in tasks]
        rows[0]["evidence"] = "=untrusted()"
        result = study.analyze(tasks, self.refs, rows)
        table = io.StringIO()
        study.write_table(result, table)
        data = list(csv.DictReader(io.StringIO(table.getvalue())))
        self.assertEqual(len(data), 27)
        self.assertEqual(data[0]["true_accept"], "240")
        self.assertEqual(data[-1]["true_accept"], "")
        svg = study.paired_figure(result)
        self.assertNotIn("untrusted", svg + table.getvalue())
        self.assertEqual(svg.count("区间未估计"), 9)
        self.assertEqual(len(ET.fromstring(svg).findall("{*}circle")), 9)


if __name__ == "__main__":
    unittest.main()
