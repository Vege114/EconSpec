"""Tests using only frozen design/input files, with no economic solver imports."""

import json
import math
import unittest
from copy import deepcopy
from decimal import localcontext
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "docs" / "evidence" / "v2.5"
run = run_path(str(ROOT / "econspec" / "controls" / "shaaf.py"))["run"]


class ShaafControlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = json.loads((DESIGN / "input-map.json").read_text(encoding="utf-8"))
        cls.criteria = json.loads((DESIGN / "freeze.json").read_text(encoding="utf-8"))["criteria"]
        cls.result = run(deepcopy(cls.inputs))
        cls.p = {name: float(cell["value"]) for name, cell in cls.inputs["parameters"].items()}
        cls.rates = {s["id"]: float(s["saving_rate"]) for s in cls.inputs["scenarios"]}

    def close(self, actual, expected):
        self.assertTrue(
            math.isclose(
                actual,
                expected,
                abs_tol=self.criteria["absolute"],
                rel_tol=self.criteria["relative"],
            ),
            (actual, expected),
        )

    def test_table_and_figure_predictions(self):
        rows = self.result["rows"]
        self.assertEqual([r["k"] for r in rows], self.inputs["table"]["k"])
        columns = {c["id"] for c in self.inputs["table"]["columns"]}
        alternatives = {r["k"]: r for r in self.result["alternatives"]}
        groups = {"table": rows, **self.result["figures"]}
        for source, series in groups.items():
            for r in series:
                k = r["k"]
                with self.subTest(source=source, k=k):
                    self.assertEqual(set(r), columns)
                    options = alternatives[k]
                    y = self.p["productivity"] * k ** self.p["alpha"]
                    cost = self.p["depreciation"] * k
                    self.close(r["y"], y)
                    self.close(r["I"], cost)
                    self.close(r["c"], options["c_s1"])
                    self.close(r["c_prime"], y - cost)
                    self.close(options["c_replacement"], r["c_prime"])
                    for j, name in enumerate(("s1", "s2"), start=1):
                        saving = self.rates[name] * y
                        self.close(r[f"{name}_y"], saving)
                        self.close(options[f"c_{name}"], y - saving)
                        self.close(options[f"delta_k{j}"], saving - cost)
                        if k:
                            self.close(r[f"Gk{j}"], (saving - cost) / k)
                            self.close(options[f"gross_Gk{j}"], 1 + r[f"Gk{j}"])
                        else:
                            self.assertIsNone(r[f"Gk{j}"])
                            self.assertIsNone(options[f"gross_Gk{j}"])

    def test_figure_coordinates_preserve_all_numeric_labels(self):
        for name, axis in self.inputs["figures"].items():
            points = self.result["figures"][name]
            capitals = list(range(max(axis["capital_labels"]) + 1))
            self.assertEqual([r["k"] for r in points], capitals)
            for k in axis["capital_labels"]:
                self.assertEqual(points[k]["k"], k)
        axis = self.inputs["figures"]["7"]
        ticks = axis["tick_x_px"]
        self.assertEqual(len(ticks) - 2, len(self.result["figures"]["7"]))
        for k, x in zip(axis["capital_labels"], axis["label_x_px"]):
            self.assertLess(ticks[k + 1], x)
            self.assertLess(x, ticks[k + 2])

    def test_positive_steady_states_by_forward_iteration(self):
        d = self.p["depreciation"]
        a = self.p["alpha"]
        scale = self.p["productivity"]
        for name, rate in self.rates.items():
            star = self.result["steady"][name]
            k = 1.0
            for _ in range(1000):
                k = (1 - d) * k + rate * scale * k**a
            y = scale * k**a
            self.assertGreater(star["k_star"], 0)
            self.close(star["k_star"], k)
            self.close(star["y_star"], y)
            self.close(star["i_star"], rate * y)
            self.close(star["c_star"], (1 - rate) * y)
            golden_k = star["k_golden"]
            self.close(a * scale * golden_k ** (a - 1), d)
            peak = scale * golden_k**a - d * golden_k
            self.assertGreaterEqual(peak + self.criteria["absolute"], star["c_star"])
        states = self.result["steady"]
        self.assertEqual(set(self.result["counterfactual"]), set(states["s1"]))
        for key, change in self.result["counterfactual"].items():
            self.close(change, states["s2"][key] - states["s1"][key])

    def test_no_state_or_order_dependence(self):
        inputs = deepcopy(self.inputs)
        inputs["scenarios"].reverse()
        with localcontext() as ctx:
            ctx.prec = 5
            self.assertEqual(run(inputs), self.result)
        self.assertEqual(inputs["scenarios"], self.inputs["scenarios"][::-1])
        self.assertLessEqual(self.result["diagnostics"]["max_residual"], self.criteria["residual"])
        json.dumps(self.result, allow_nan=False)

    def test_out_of_scope_technology_and_growth_are_rejected(self):
        for field, value in (
            ("alpha", "1"),
            ("population_growth", "0.01"),
            ("efficiency_growth", "0.01"),
        ):
            inputs = deepcopy(self.inputs)
            inputs["parameters"][field]["value"] = value
            with self.assertRaises(ValueError):
                run(inputs)


if __name__ == "__main__":
    unittest.main()
