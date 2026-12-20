"""History-weighted independent control and two distinct RBC innovations."""

import json
import math
import subprocess
import sys
import unittest
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from econspec import dynamic
from econspec.controls import rbc
from econspec.records import make_record

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "rbc.json"


def record(initial, **changes):
    model = json.loads(EXAMPLE.read_bytes())
    model["process"]["initial"] = initial
    model.update(changes)
    parsed = dynamic.parse(model)
    return make_record(
        "run_model",
        {"model": model},
        {"compiled": dynamic.compile_problem(parsed), "solution": dynamic.solve(parsed)},
    )


class RBCControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.low, cls.high = record(0), record(1)

    def test_history_products_euler_and_objectives(self):
        trimmed = deepcopy(self.low)
        del trimmed["result"]["compiled"]
        trimmed["result"]["solution"].pop("checks")
        with (
            patch.object(dynamic, "parse", side_effect=AssertionError),
            patch.object(dynamic, "solve", side_effect=AssertionError),
            patch.object(dynamic, "verify", side_effect=AssertionError),
        ):
            result = rbc.audit(trimmed)
        self.assertTrue(result["valid"])
        self.assertLess(result["largest_error"], 1e-9)
        histories = result["histories"]
        self.assertEqual(len(histories), 15)
        self.assertEqual(histories[5]["history"], [0, 1, 0])
        self.assertEqual(Fraction(histories[5]["probability"]), Fraction(1, 25))
        for t in range(4):
            level = [row for row in histories if len(row["history"]) == t + 1]
            self.assertEqual(sum(Fraction(row["probability"]) for row in level), 1)
        errors = result["residuals"]
        self.assertEqual(sum(k.endswith("conditional_euler") for k in errors), 7)
        self.assertEqual(sum(k.endswith("terminal_euler") for k in errors), 8)
        self.assertAlmostEqual(result["expected_utility"]["family"], -0.72206165081, places=9)
        self.assertAlmostEqual(result["expected_utility"]["firm"], 0, places=9)

    def test_expected_changes_do_not_fix_future_capital(self):
        response = rbc.compare(self.low, self.high)
        self.assertTrue(response["valid"])
        rows = response["expected_changes"]
        self.assertEqual([r["period"] for r in rows], [0, 1, 2, 3])
        for label, expected in (
            ("consumption", ["up"] * 4),
            ("hours", ["up", "down", "down", "down"]),
            ("investment", ["up", "up", "down", "down"]),
        ):
            self.assertEqual([r[label]["direction"] for r in rows], expected)
        self.assertAlmostEqual(rows[1]["hours"]["change"], -0.000146289043, places=9)
        self.assertLess(rows[0]["investment"]["high"], 0)
        self.assertGreater(rows[0]["investment"]["change"], 0)
        # Probabilities for paths LL, LH, HL, HH after a low initial shock.
        nodes = self.low["result"]["solution"]["candidate"]["nodes"]
        value = (
            sum(w * nodes[j]["values"]["investment"] for j, w in enumerate((16, 4, 1, 4), 3)) / 25
        )
        self.assertAlmostEqual(rows[2]["investment"]["low"], value, places=12)

    def test_sibling_innovations_share_capital_and_average_to_zero(self):
        response = rbc.compare(self.low, self.high)
        for i, row in enumerate(response["surprises"]):
            source = (self.low, self.high)[i]["result"]["solution"]["candidate"]["nodes"]
            self.assertEqual(row["initial"], i)
            for j in (1, 2):
                self.assertEqual(row["inherited_capital"], source[j]["states"]["k"])
            p = (0.8, 0.2)[i]
            for key in ("consumption", "hours", "investment"):
                v = row[key]
                self.assertEqual(v["direction"], "up")
                self.assertAlmostEqual(v["forecast"], p * v["low"] + (1 - p) * v["high"])
                self.assertAlmostEqual(p * v["low_innovation"] + (1 - p) * v["high_innovation"], 0)
                self.assertAlmostEqual(v["change"], v["high_innovation"] - v["low_innovation"])

    def test_rejects_altered_points_and_suppresses_comparison(self):
        for i, block, key, condition in (
            (1, "states", "k", "n1.inheritance"),
            (2, "values", "c", "n0.conditional_euler"),
            (3, "values", "w", "n3.wage"),
            (4, "values", "r", "n4.rental"),
            (5, "values", "hours", "n5.hours"),
            (6, "values", "investment", "n6.resources"),
            (7, "values", "y", "n7.production"),
            (8, "values", "next_k", "n8.terminal_euler"),
            (9, "multipliers", "mu_family_budget", "n9.marginal_utility"),
        ):
            changed = deepcopy(self.low)
            changed["result"]["solution"]["candidate"]["nodes"][i][block][key] += 0.001
            report = rbc.audit(changed)
            self.assertFalse(report["valid"], condition)
            self.assertGreater(report["residuals"][condition], report["tolerance"])
        changed = deepcopy(self.high)
        changed["result"]["solution"]["candidate"]["utilities"]["family"] += 0.1
        pair = rbc.compare(self.low, changed)
        self.assertFalse(pair["valid"])
        self.assertEqual(pair["expected_changes"], [])
        self.assertEqual(pair["surprises"], [])

    def test_invalid_inputs_and_conditional_probabilities(self):
        wrong = deepcopy(self.high)
        wrong["arguments"]["model"]["process"]["transition"][0] = ["1/2", "1/2"]
        with self.assertRaises(ValueError):
            rbc.compare(self.low, wrong)
        self.assertGreater(rbc.audit(wrong)["residuals"]["n1.conditional_euler"], 1e-5)
        for change in (
            lambda m: m["arguments"]["model"]["agents"][0].update(objective="log(c)"),
            lambda m: m["arguments"]["model"]["process"].update(transition=[[1, 1], [0, 1]]),
            lambda m: m["result"]["solution"]["candidate"]["nodes"].pop(),
            lambda m: m["result"]["solution"]["candidate"]["nodes"][0]["values"].update(c=math.nan),
        ):
            bad = deepcopy(self.low)
            change(bad)
            with self.assertRaises(ValueError):
                rbc.audit(bad)

    def test_cli_recomputes_both_records(self):
        with TemporaryDirectory() as temp:
            paths = []
            for i, run in enumerate((self.low, self.high)):
                path = Path(temp) / f"rbc{i}.json"
                path.write_text(json.dumps(run))
                paths.append(path)
            command = [sys.executable, "-m", "econspec.controls.rbc", *paths]
            output = subprocess.run(command, check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(output.stdout), rbc.compare(self.low, self.high))
