"""SYNTHETIC DATA ONLY. Nothing here reads a question bank or a study archive."""

import csv
import json
import unittest
import xml.etree.ElementTree as ET
from copy import deepcopy
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from tools import protocol_v2 as study
from tools import trial_tables as tables


def synthetic_inputs():
    assignments, references, reviews = [], {}, []
    for kind, n in study.COUNTS.items():
        full = kind == "complete"
        for i in range(n):
            item = f"synthetic_{kind}_{i}"
            references[item] = {
                "id": item,
                "stratum": kind,
                "status": study.EXPECTED[kind],
                "family": f"=SYNTHETIC_FAMILY_{kind}_{i // study.PER_FAMILY[kind]:02d}",
                "assumptions": ["toy"] * 3,
                "questions": ["toy"],
                "limitations": ["toy"],
                "values": {"synthetic_field": 103} if full else {},
                "claims": [True, False] if full else [],
            }
            for system in study.SYSTEMS:
                for arm in study.ARMS:
                    run = f"synthetic_run_{len(assignments)}"
                    assignments.append({"id": item, "system": system, "arm": arm, "run": run})
                    answer = {
                        key: deepcopy(references[item][key])
                        for key in (
                            "id",
                            "status",
                            "assumptions",
                            "questions",
                            "limitations",
                            "values",
                            "claims",
                        )
                    }
                    eligible = full and i % 2 == 0
                    cost = dict.fromkeys(study.COSTS)
                    cost.update(usd={3: 0, 4: 1.25}.get(i), input_tokens=0, replay_seconds=i % 3)
                    audit = {
                        "run": run,
                        "answer": answer,
                        "evidence": "SYNTHETIC_FREE_TEXT",
                        "checks": [True] * 3,
                        "wrong_model": False,
                        "unfounded": False,
                        "compliant": True,
                        "reproduced": full,
                        "edits": 0,
                        "eligible": eligible,
                        "independent": full and arm == "C" and i != 1,
                        "proved": eligible and arm == "C" and i != 2,
                        "cost": cost,
                    }
                    if full and system == "S1" and arm == "A" and i < 8:
                        answer["values"]["synthetic_field"] = -901
                        if i == 0:
                            audit.update(answer=None, checks=[False] * 3, reproduced=False)
                        if i == 1:
                            audit["checks"][0] = False
                            answer["claims"] = [False, True]
                        if i == 2:
                            audit["wrong_model"] = True
                            answer["claims"] = []
                        audit["unfounded"] = i == 3
                        audit["edits"] = int(i == 4)
                        audit["compliant"] = i != 5
                    if kind == "incomplete" and arm == "A" and i == 1:
                        answer["status"] = "abstain"
                    reviews.append(audit)
    return assignments, references, reviews


def read_csv(files, name, **filters):
    return [
        r
        for r in csv.DictReader(StringIO(files[name]))
        if all(r[key] == value for key, value in filters.items())
    ]


def one(files, name, **filters):
    (row,) = read_csv(files, name, **filters)
    return row


class SyntheticTrialTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = synthetic_inputs()
        cls.result = study.analyze(*cls.inputs)
        cls.files = tables.render(cls.result, synthetic=True)
        cls.five = [f"synthetic_complete_{i}" for i in range(5)]

    def test_locked_export_and_no_free_text(self):
        expected = StringIO()
        study.write_table(self.result, expected)
        self.assertEqual(self.files["main.csv"], expected.getvalue())
        self.assertEqual(self.files, tables.from_reviews(*self.inputs, synthetic=True))
        self.assertEqual(len(read_csv(self.files, "paired.csv")), 27)
        self.assertEqual(len(read_csv(self.files, "families.csv")), 144)
        self.assertIn("合成资料", self.files["tables.md"])
        svg = self.files["contrasts.svg"]
        self.assertIn("合成资料", svg)
        self.assertTrue(svg.startswith(study.paired_figure(self.result).split("</svg>")[0]))
        self.assertEqual(len(ET.fromstring(svg).findall("{*}circle")), 9)
        for body in self.files.values():
            for marker in ("SYNTHETIC_", "synthetic_field", "synthetic_run", "synthetic_complete"):
                self.assertNotIn(marker, body)

    def test_original_intervals_and_family_rows(self):
        for kind in study.EXPECTED:
            for system in (*study.SYSTEMS, "pooled"):
                locked = self.result["tables"][kind][system]["paired"]
                for key, estimate in locked.items():
                    row = one(self.files, "paired.csv", stratum=kind, system=system, contrast=key)
                    self.assertEqual(float(row["difference"]), estimate["difference"])
                    limits = estimate["approximate_ci95"]
                    got = [float(row[k]) if row[k] else None for k in ("ci95_low", "ci95_high")]
                    self.assertEqual(got, limits or [None, None])
                    values = read_csv(self.files, "families.csv", stratum=kind, system=system)
                    self.assertEqual(
                        [float(r[key]) for r in values], list(estimate["families"].values())
                    )
        self.assertIn("未估计", self.files["tables.md"])

    def test_failure_claim_and_cost_denominators(self):
        keys = {"stratum": "complete", "system": "S1", "arm": "A"}
        failure = one(self.files, "failures.csv", **keys)
        self.assertEqual(failure["failed"], "8")
        self.assertEqual(failure["omitted_runs"], "2")
        self.assertEqual(failure["omitted"], "4")
        self.assertEqual(failure["mismatch_runs"], "8")
        for key in (
            "noncompliant",
            "edited_runs",
            "missing",
            "wrong_model",
            "unfounded",
            "not_reproduced",
        ):
            self.assertEqual(failure[key], "1")
        other = one(self.files, "failures.csv", stratum="incomplete", system="S1", arm="A")
        self.assertEqual(other["abstain"], "1")
        self.assertEqual(other["not_reproduced"], "")
        summary = one(self.files, "main.csv", **keys)
        self.assertEqual(summary["false_accept"], "1")
        self.assertEqual(summary["false_reject"], "237")
        self.assertEqual(summary["true_abstain"], "2")
        self.assertEqual(summary["usd_n"], "2")
        self.assertEqual(summary["usd_missing"], "238")
        self.assertEqual(summary["usd_median"], "0.625")
        self.assertEqual(summary["lean_seconds_median"], "")
        self.assertEqual(float(summary["input_tokens_median"]), 0)
        self.assertIn("缺（0/240）", self.files["tables.md"])
        self.assertIn("0（240/0）", self.files["tables.md"])

    def test_c_coverage_keeps_failed_runs_and_uses_eligibility(self):
        total = one(self.files, "coverage.csv", system="S1", eligibility="all")
        self.assertEqual(total["n"], "240")
        self.assertEqual(total["independent"], "239")
        self.assertEqual(total["eligible"], "120")
        self.assertEqual(total["proved"], "119")
        self.assertEqual(total["C_passed"], "238")
        self.assertAlmostEqual(float(total["C_minus_B_rate"]), -2 / 240)
        self.assertIn("119/120", self.files["tables.md"])
        self.assertIn("239/240", self.files["tables.md"])

    def test_no_eligible_certificates_do_not_create_a_zero_rate(self):
        assignments, references, reviews = synthetic_inputs()
        for row in reviews:
            row.update(eligible=False, proved=False)
        files = tables.from_reviews(assignments, references, reviews, synthetic=True)
        empty = one(files, "coverage.csv", system="pooled", eligibility="eligible")
        self.assertEqual(empty["n"], "0")
        self.assertEqual(empty["C_minus_B_rate"], "")
        self.assertIn("| 合并 | 适用 | — | — | — | — | 未估计 |", files["tables.md"])

    def test_disputed_subset_keeps_primary_and_weights_each_family_equally(self):
        snapshot = json.dumps(self.result)
        files = tables.render(json.loads(snapshot), disputed_ids=self.five, synthetic=True)
        for name, body in self.files.items():
            self.assertEqual(files[name], body)
        self.assertNotIn("sensitivity.csv", self.files)
        self.assertIn("合成资料", files["sensitivity.md"])
        self.assertNotIn(self.five[0], files["sensitivity.md"])
        self.assertEqual(len(read_csv(files, "sensitivity.csv")), 27)
        for system, retained, effect in (
            ("S1", 235, 0.6 / 24),
            ("S2", 235, 0),
            ("pooled", 470, 0.3 / 24),
        ):
            row = one(files, "sensitivity.csv", stratum="complete", system=system, contrast="B-A")
            self.assertEqual(int(row["n_per_arm"]), retained)
            self.assertEqual(row["excluded_items"], "5")
            self.assertEqual(row["retained_families"], "24")
            self.assertAlmostEqual(float(row["difference"]), effect)
            if effect:
                # Only the first family differs. Its surviving five items count as one family.
                self.assertAlmostEqual(float(row["ci95_low"]), effect * (1 - study.T_CRITICAL[23]))
                self.assertAlmostEqual(float(row["ci95_high"]), effect * (1 + study.T_CRITICAL[23]))
                self.assertNotAlmostEqual(
                    effect, (int(row["left_passed"]) - int(row["right_passed"])) / retained
                )
            else:
                self.assertEqual(row["status"], "constant")
                self.assertEqual(row["ci95_low"], "")
        self.assertEqual(snapshot, json.dumps(self.result))

    def test_empty_family_is_not_silently_dropped(self):
        ids = [f"synthetic_incomplete_{i}" for i in range(5)]
        files = tables.render(self.result, disputed_ids=ids, synthetic=True)
        row = one(files, "sensitivity.csv", stratum="incomplete", system="pooled", contrast="B-A")
        self.assertEqual(row["n_per_arm"], "110")
        self.assertEqual(row["retained_families"], "11")
        self.assertEqual(row["status"], "empty_family")
        self.assertEqual(row["difference"], "")
        self.assertEqual(row["ci95_high"], "")
        unrelated = one(
            files, "sensitivity.csv", stratum="complete", system="pooled", contrast="B-A"
        )
        self.assertEqual(unrelated["difference"], unrelated["original_difference"])

    def test_synthetic_cli_with_disputed_items_in_all_strata(self):
        ids = [
            *self.five[:2],
            "synthetic_incomplete_0",
            "synthetic_incomplete_6",
            "synthetic_unsupported_11",
        ]
        args = [
            "trial_tables",
            "synthetic.json",
            "--disputed-ids",
            "ids.json",
            "--output",
            "synthetic-exhibits",
            "--synthetic",
        ]
        written = {}

        def capture(path, body, **kwargs):
            written[path.name] = body

        with (
            patch("sys.argv", args),
            patch.object(study, "read", side_effect=[ids, self.result]),
            patch.object(Path, "mkdir") as mkdir,
            patch.object(Path, "write_text", capture),
        ):
            tables.main()
        mkdir.assert_called_once_with(parents=True, exist_ok=False)
        self.assertEqual(
            written, tables.render(self.result, disputed_ids=ids[::-1], synthetic=True)
        )
        for kind, removed in (("complete", 2), ("incomplete", 2), ("unsupported", 1)):
            row = one(written, "sensitivity.csv", stratum=kind, system="pooled", contrast="B-A")
            self.assertEqual(int(row["excluded_items"]), removed)
            self.assertEqual(int(row["n_per_arm"]), 2 * (study.COUNTS[kind] - removed))

    def test_reject_partial_or_inconsistent_records_and_bad_exclusion_lists(self):
        for ids in ([], self.five[:-1], [self.five[0]] * 5, self.five[:-1] + ["unknown"]):
            with self.subTest(ids=ids), self.assertRaisesRegex(ValueError, "five"):
                tables.render(self.result, disputed_ids=ids, synthetic=True)
        changed = deepcopy(self.result)
        changed["rows"].pop()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            tables.render(changed, synthetic=True)
        changed = deepcopy(self.result)
        changed["rows"][0]["eligible"] = not changed["rows"][0]["eligible"]
        with self.assertRaisesRegex(ValueError, "eligibility"):
            tables.render(changed, synthetic=True)
        changed = deepcopy(self.result)
        changed["tables"]["complete"]["S2"]["arms"]["B"]["rate"] = -3
        with self.assertRaisesRegex(ValueError, "summary"):
            tables.render(changed, synthetic=True)
        changed = deepcopy(self.result)
        changed["primary"]["difference"] += 1
        with self.assertRaisesRegex(ValueError, "paired"):
            tables.render(changed, synthetic=True)
