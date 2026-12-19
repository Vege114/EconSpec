"""Exercise offline displays on verified model outputs, including numerical boundaries."""

import csv
import json
import re
import unittest
from decimal import Decimal, localcontext
from pathlib import Path

from econspec import call_tool
from econspec.path_report import _percent, render

ROOT = Path(__file__).resolve().parents[1]


def example(name):
    return json.loads((ROOT / "examples" / (name + ".json")).read_bytes())


def outputs(model):
    result = call_tool("run_model", {"model": model})
    return render(result, brief=True), render(result)


def stationary_ramsey(*, shock=0):
    # R=5/4, c=9/4 and terminal capital=1 at every horizon with zero shock.
    model = example("ramsey")
    model["parameters"].update(
        alpha="1/5", beta="4/5", delta="1/4", sigma=2, initial_capital=1, bequest_weight="20/81"
    )
    model["baseline_productivity"] = [2.5] * 12
    model["productivity"] = [2.5] * 11 + [2.5 + shock]
    return model


class PathRenderingTests(unittest.TestCase):
    def test_default_report_files_are_byte_stable(self):
        for name in ("knowledge_growth", "ramsey", "generations"):
            root = ROOT / "docs" / "evidence" / "v2.0" / name
            record = json.loads((root / "record.json").read_bytes())
            for filename, text in render(record["result"]).items():
                with self.subTest(example=name, file=filename):
                    self.assertEqual(text.encode("utf-8"), (root / filename).read_bytes())

    def test_stationary_solution_does_not_magnify_roundoff(self):
        _, files = outputs(stationary_ramsey())
        data = list(csv.DictReader(files["paths.csv"].splitlines()))
        self.assertEqual(len(data), 24)
        values = [float(row["consumption"]) for row in data]
        self.assertTrue(all(abs(v - 2.25) < 1e-11 for v in values))
        self.assertNotIn("<svg", files["index.html"])
        if max(values) > min(values):
            self.assertIn("相对容差", files["index.html"])

    def test_small_resolved_shock_has_distinct_axis_labels(self):
        _, files = outputs(stationary_ramsey(shock=1e-7))
        html = files["index.html"]
        top, bottom = re.findall(r'<text x="82"[^>]*>([^<]+)</text>', html)
        self.assertGreater(float(top), float(bottom))
        self.assertAlmostEqual(float(bottom), 2.25, places=8)
        self.assertIn('viewBox="-', html)
        self.assertEqual(html.count("<polyline"), 2)

    def test_rates_and_small_changes_keep_their_sign_and_scale(self):
        model = example("generations")
        model["periods"] = 1
        for baseline, policy, expected in (
            ("1/7", "1/3", "从 1/7 调整为 1/3"),
            ("1e-13", "2e-13", "从 0.00000000001% 调整为 0.00000000002%"),
            (
                "0.9999999999999998",
                "0.9999999999999999",
                "从 99.99999999999998% 调整为 99.99999999999999%",
            ),
        ):
            with self.subTest(baseline=baseline, policy=policy):
                model["parameters"].update(baseline_tax=baseline, payroll_tax=policy)
                brief, files = outputs(model)
                for text in (brief, files["index.html"]):
                    self.assertIn(expected, text)
                    self.assertNotIn("100% 调整为 100%", text)
                    if baseline == "1e-13":
                        self.assertIn("+1.0000e-11%", text)
                        self.assertNotIn("-0.0000%", text)
                if baseline == "1/7":
                    rows = csv.DictReader(files["paths.csv"].splitlines())
                    self.assertEqual([row["tax_rate"] for row in rows], [baseline, policy])

    def test_finite_consumption_equivalent_can_exceed_float_range_in_percent(self):
        model = example("generations")
        model["periods"] = 1
        model["parameters"].update(
            alpha="0.9491",
            productivity=100,
            population_growth=0,
            depreciation=1,
            initial_capital=1,
            baseline_tax="0.9999999999999999",
            payroll_tax=0,
        )
        brief, files = outputs(model)
        steady = list(csv.DictReader(files["comparison.csv"].splitlines()))[-1]
        self.assertGreater(Decimal(steady["consumption_equivalent"]), Decimal("3e306"))
        for text in (brief, files["index.html"]):
            self.assertIn("+3.4609e+308%", text)
            self.assertNotIn("inf%", text.lower())

    def test_near_unit_changes_and_missing_values(self):
        with localcontext(prec=4):
            self.assertEqual(_percent(-0.9999999999999999), "-99.99999999999999%")
            self.assertEqual(_percent(1.0000000000000002, signed=True), "+100.00000000000002%")
            self.assertEqual(_percent(-0.0, signed=True), "+0.0000%")
            self.assertEqual(_percent(None), "—")
            self.assertEqual(_percent(1e-300), "1.0000e-298%")

    def test_tiny_negative_investment_and_positive_growth_remain_visible(self):
        model = example("ramsey")
        model["parameters"].update(delta="0.99999999999999994", initial_capital=1, bequest_weight=0)
        model["productivity"] = model["baseline_productivity"] = [1]
        brief, files = outputs(model)
        self.assertIn("-6.000e-15%", brief)
        self.assertIn("-6.0000e-15%", files["index.html"])

        model = example("knowledge_growth")
        model["parameters"].update(
            alpha="1/2", beta="1/2", sigma=1, depreciation="1/2", productivity="3/2"
        )
        model["policy"].update(timing="permanent", rate="0.50000002")
        brief, files = outputs(model)
        for text in (brief, files["index.html"]):
            self.assertIn("3.0000e-6%", text)
            self.assertIn("25000001/50000000", text)

    def test_absent_baseline_has_no_comparison_chart(self):
        model = example("knowledge_growth")
        model["parameters"].update(alpha="1/4", beta="1/2", sigma=2, depreciation=1, productivity=1)
        model["policy"].update(timing="permanent", rate="3/5")
        brief, files = outputs(model)
        self.assertIn("无补贴无法求解", brief)
        self.assertIn("<td>—</td>", files["index.html"])
        self.assertNotIn("<svg", files["index.html"])
        rows = csv.DictReader(files["comparison.csv"].splitlines())
        self.assertEqual(next(rows)["equivalent_gain"], "")
