"""Verify the compact trial from public records without running participant programs."""

import json
import math
import statistics
import subprocess
import sys
import unittest
from copy import deepcopy

from tools import compact_evidence as audit
from tools import compact_reader
from tools import compact_results as scores


class CompactEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = scores.tech.design.build()
        cls.phases = audit.validate(cls.plan)
        cls.holdout = cls.phases["holdout"]

    def test_coverage_and_three_replays(self):
        self.assertEqual([len(r) for r in self.phases.values()], [96, 288])
        self.assertEqual(sum(r["requests"] for r in self.holdout), 997)
        self.assertEqual(sum(r["unknown"] for r in self.holdout), 2)
        self.assertEqual(sum(len(r["repeats"]) for r in self.holdout), 405)
        totals = scores.tech.summary(self.holdout)["complete"]
        for arm, expected in zip(
            "ABC", ((41, 46, 42, 35), (38, 42, 44, 38), (39, 39, 39, 39)), strict=True
        ):
            self.assertEqual(
                tuple(totals[arm][k] for k in ("numeric", "judgments", "replayed", "joint")),
                expected,
            )

    def test_issued_number_does_not_come_from_stdout(self):
        self.assertEqual(sum(r["preview"] for r in self.holdout), 135)
        self.assertEqual(sum(r["attached"] for r in self.holdout), 134)
        failed = [r for r in self.holdout if r["chosen_number"] and not r["attached"]]
        self.assertEqual(len(failed), 7)
        self.assertTrue(
            all(r["printed_marker"] and not r["preview"] and not r["repeats"] for r in failed)
        )
        self.assertEqual(sum(r["numeric"] for r in failed), 6)
        with self.assertRaisesRegex(ValueError, "Invalid preview"):
            audit.check_attachment(dict(failed[0], preview=True))
        with self.assertRaisesRegex(ValueError, "Unissued attachment"):
            audit.check_attachment(dict(failed[0], attached=True))
        valid = deepcopy(next(r for r in self.holdout if r["attached"]))
        valid["offered_sources"][str(int(valid["chosen_number"]))] = "1" * 64
        with self.assertRaisesRegex(ValueError, "source mismatch"):
            audit.check_attachment(valid)

    def test_ledger_rejects_free_unknown_and_token_drift(self):
        target = next(r for r in self.holdout if r["unknown"])
        with self.assertRaisesRegex(ValueError, "reserve"):
            audit.check_cost(dict(target, unknown_pico=0))
        with self.assertRaisesRegex(ValueError, "cost mismatch"):
            audit.check_cost(dict(target, input_tokens=target["input_tokens"] + 1))
        meter = json.loads((scores.ROOT / "meter.json").read_bytes())["shared"]
        with self.assertRaisesRegex(ValueError, "Meter mismatch"):
            audit.check_meter(self.holdout, meter)

    def test_ballot_is_fieldwise_and_missing_is_not_positive(self):
        def cast(bits):
            return {"bits": bits, "evidence": "independent note"}

        judges = [cast("11100"), cast("10110")]
        self.assertEqual(scores.majority([*judges, cast("01001")], True), "11100")
        with self.assertRaises(ValueError):
            scores.majority(judges, True)
        with self.assertRaises(ValueError):
            scores.majority([judges[0]] * 3, True)
        with self.assertRaises(ValueError):
            scores.majority(judges, False)
        self.assertIsNone(scores.majority([], False))

    def test_proof_needs_every_repetition_and_the_correct_instances(self):
        for family, (theorem, n) in scores.LEAN.items():
            evidence = {
                "proof": "checked",
                "theorem": theorem,
                "instances": {str(i): "a" * 64 for i in range(n)},
                "kernel_seconds": 1,
            }
            row = {
                "arm": "C",
                "family": family,
                "replayed": True,
                "repeats": [deepcopy(evidence) for _ in range(3)],
            }
            self.assertTrue(scores.verify_proof(row))
            self.assertFalse(scores.verify_proof(dict(row, repeats=[])))
            row["repeats"][1]["instances"]["0"] = "b" * 64
            self.assertFalse(scores.verify_proof(row))
            for rep in row["repeats"]:
                del rep["instances"]["0"]
            self.assertFalse(scores.verify_proof(row))

    def test_c_requires_evidence_even_when_outputs_match(self):
        row = next(
            r
            for r in self.holdout
            if r["arm"] == "C" and r["joint"] and self.plan["key"][r["id"]]["eligible"]
        )
        ref = self.plan["key"][row["id"]]
        opinion = {"bits": "11100", "evidence": "criteria met"}
        review = {
            "run": row["run"],
            "opinions": [opinion, opinion],
            "technical": {
                "source": "ok",
                "independent": True,
                "proof": False,
                "evidence": "residual",
            },
        }
        self.assertEqual(scores.grade(row, review, ref)["first_stop"], "certificate")
        review["technical"]["proof"] = True
        with self.assertRaisesRegex(ValueError, "kernel"):
            scores.grade(row, review, ref)
        review["technical"] = None
        with self.assertRaisesRegex(ValueError, "assessment"):
            scores.grade(row, review, ref)

    def test_replay_needs_numbers_and_not_the_two_separate_judgments(self):
        row = next(r for r in self.holdout if r["arm"] == "B" and r["joint"])
        ref = self.plan["key"][row["id"]]
        review = {
            "run": row["run"],
            "opinions": [{"bits": "11100", "evidence": "ok"}] * 2,
            "technical": {
                "source": "ok",
                "independent": False,
                "proof": False,
                "evidence": "from solver",
            },
        }
        self.assertTrue(
            scores.grade(dict(row, judgments=False, joint=False), review, ref)["passed"]
        )
        self.assertEqual(
            scores.grade(dict(row, numeric=False, joint=False), review, ref)["first_stop"],
            "numbers",
        )
        review["technical"]["source"] = "unknown"
        self.assertEqual(scores.grade(row, review, ref)["first_stop"], "source")


class PublishedCompactTables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.tables = scores.results()

    def test_primary_contrast_against_direct_family_computation(self):
        methods = self.tables["complete"]["pooled"]
        comparison = methods["contrasts"]["B-A"]
        pairs = {
            (r["family"], r["system"], r["arm"]): int(r["passed"])
            for r in self.rows
            if r["stratum"] == "complete"
        }
        families = {k[0] for k in pairs}
        self.assertEqual(len(families), 24)
        diffs = [
            sum(pairs[f, s, "B"] - pairs[f, s, "A"] for s in ("S1", "S2")) / 2 for f in families
        ]
        mean = statistics.mean(diffs)
        length = 2.06865761041904 * statistics.stdev(diffs) / math.sqrt(24)
        self.assertAlmostEqual(comparison["difference"], mean)
        for x, y in zip(
            comparison["approximate_ci95"], [mean - length, mean + length], strict=True
        ):
            self.assertAlmostEqual(x, y)
        self.assertEqual(comparison["only_left"] - comparison["only_right"], round(48 * mean))
        self.assertEqual([methods["arms"][a]["old_passed"] for a in "ABC"], [35, 0, 0])

    def test_separate_replication_compares_every_verdict(self):
        folder = scores.ROOT / "replication"
        computed = json.loads(
            subprocess.check_output([sys.executable, "-ISB", str(folder / "check.py")])
        )
        self.assertEqual(computed, json.loads((folder / "result.json").read_bytes()))
        self.assertEqual(computed["pass_bits"], {r["run"]: int(r["passed"]) for r in self.rows})
        for stratum, arms in computed["first_pass"].items():
            for arm, outcome in arms.items():
                public = self.tables[stratum]["pooled"]["arms"][arm]
                self.assertEqual((public["passed"], public["n"]), (outcome["pass"], outcome["n"]))
        for label, pair in computed["complete_pairs"].items():
            public = self.tables["complete"]["pooled"]["contrasts"][label]
            self.assertEqual(pair["left_only"], public["only_left"])
            self.assertEqual(pair["right_only"], public["only_right"])
            self.assertAlmostEqual(pair["difference"], public["difference"])
            for key, independent in (
                ("approximate_ci95", "t95"),
                ("leave_one_family_out", "delete_one"),
            ):
                for a, b in zip(public[key], pair[independent], strict=True):
                    self.assertAlmostEqual(a, b)
        self.assertEqual(
            sum(scores.agreement(self.rows)["disagreements"].values()),
            computed["reviews"]["disputed_bits"],
        )

    def test_public_files_rebuild_and_no_missing_reviews(self):
        summary = scores.agreement(self.rows)
        self.assertEqual((summary["n"], summary["missing"]), (278, 10))
        self.assertEqual(sum(r["usage"] is not None for r in self.rows), 125)
        for name, output in scores.files(self.rows, self.tables).items():
            self.assertEqual((scores.ROOT / name).read_bytes(), output.encode(), name)
        page = compact_reader.render()
        self.assertEqual((scores.ROOT / "reader.html").read_bytes(), page.encode())
        self.assertNotIn("__PAYLOAD__", page)
        self.assertNotIn("raw_submission", page)
        self.assertEqual(page.count("</script>"), 1)
