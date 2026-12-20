"""Melitz selection, independent demand integration, welfare and cutoff boundaries."""

import json
import math
import unittest
from copy import deepcopy
from dataclasses import replace
from decimal import localcontext
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, melitz
from econspec.jsonio import decode_json, encode_json


def example():
    return decode_json((Path(__file__).resolve().parents[1] / "examples/melitz.json").read_bytes())


def integrate(model, case):
    """Numerically integrate CES demand and actual labor, with no Pareto moment formulas."""
    sigma = float(model.sigma)
    floor, k = float(model.minimum), float(model.shape)
    f, fx = float(model.fixed_labor), float(model.export_labor)
    n, tau = int(model.partners), float(Fraction(case["iceberg"]))
    price_index = case["price_index"]
    composite = float(model.labor) / price_index
    # t = log(phi/minimum). Split at the export cutoff so the firm choice
    # stays fixed on each piece. The tested tails decay at least as exp(-2t).
    d = math.log(case["domestic_cutoff"] / floor)
    x = math.log(case["export_cutoff"] / floor)
    totals = [0.0] * 7
    count = 8192
    for start, end, destinations in ((d, x, 0), (x, x + 22, n)):
        if start == end:
            continue
        step = (end - start) / count
        for i in range(count + 1):
            t = start + i * step
            mass = k * math.exp(-k * t) * step / 3 * (1 if i in (0, count) else 2 + 2 * (i % 2))
            phi = floor * math.exp(t)
            p = sigma / ((sigma - 1) * phi)
            q = composite * (price_index / p) ** sigma
            abroad = destinations * composite * (price_index / (tau * p)) ** sigma
            revenue = p * q + tau * p * abroad
            production = (q + tau * abroad) / phi
            profit = revenue - production - f - destinations * fx
            index = p ** (1 - sigma) + destinations * (tau * p) ** (1 - sigma)
            for j, term in enumerate(
                (1, revenue, revenue / phi, profit, production, index, tau * p * abroad)
            ):
                totals[j] += mass * term
    survive, revenue, inverse, profit, production, index, foreign = totals
    mass = case["firms"] / survive
    return {
        "survival": survive,
        "industry_productivity": revenue / inverse,
        "mean_profit": profit / survive,
        "entry_labor": profit / float(model.exit_rate),
        "variable_labor": production * mass,
        "price_index": (index * mass) ** (1 / (1 - sigma)),
        "export_revenue": foreign * mass,
    }


class TradeSelection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = melitz.parse(example())
        cls.result = melitz.solve(cls.model)
        cls.z = cls.result["candidate"]

    def test_schema_and_provenance(self):
        m = self.model
        self.assertEqual(m.iceberg, Fraction(6, 5))
        self.assertEqual(m, melitz.parse(m.to_dict()))
        compiled = melitz.compile_problem(m)
        self.assertIn("2003", compiled["reference"]["article"])
        self.assertEqual(compiled["model"], m.to_dict())
        self.assertEqual(compiled["cases"], {"baseline": "baseline_iceberg", "policy": "iceberg"})
        self.assertEqual(set(self.z), set(melitz.CANDIDATE_SCHEMA["required"]))
        variables = set(compiled["variables"])
        self.assertEqual(variables, self.z["baseline"].keys() - {"iceberg"})
        self.assertEqual(
            sum(row["used_for_closure"] for row in compiled["equations"]), len(variables)
        )
        for row in compiled["equations"]:
            self.assertTrue(row["source"] and row["variables"])
            self.assertLessEqual(set(row["variables"]), variables)
            for side in ("baseline", "policy"):
                self.assertIn(side + "." + row["id"], self.result["checks"]["residuals"])
        self.assertEqual(self.result["status"], "verified")
        self.assertLess(self.result["checks"]["residual"], 1e-13)
        json.dumps(
            [compiled, melitz.MODEL_SCHEMA, melitz.CANDIDATE_SCHEMA, self.result], allow_nan=False
        )
        with localcontext(prec=6):
            self.assertEqual(self.result, melitz.solve(m))

    def test_hand_calculation_with_split_export_status(self):
        for name, px in (("baseline", 4 / 81), ("policy", 625 / 5184)):
            c = self.z[name]
            d, x = c["domestic_cutoff"], c["export_cutoff"]
            tau = float(Fraction(c["iceberg"]))
            self.assertAlmostEqual(c["export_share"], px)
            self.assertAlmostEqual(d**4, 5 * (1 + 4 * px))
            self.assertAlmostEqual(x, d * tau * math.sqrt(2))
            self.assertAlmostEqual(c["domestic_productivity"], math.sqrt(2) * d)
            self.assertAlmostEqual(c["export_productivity"], math.sqrt(2) * x)
            self.assertAlmostEqual(c["firms"], 200 / (1 + 4 * px))
            self.assertAlmostEqual(c["exporters"], c["firms"] * px)
            self.assertAlmostEqual(c["entrants"], 100)
            self.assertAlmostEqual(c["welfare"], 40 * d / 3)
            self.assertAlmostEqual(1200 * (c["price_index"] * d / 1.5) ** 2 / 3, 1)
            self.assertAlmostEqual(1200 * (c["price_index"] * x / (tau * 1.5)) ** 2 / 3, 2)
            self.assertAlmostEqual(c["survival"] * c["mean_profit"] / 0.1, 2)
            self.assertAlmostEqual(c["firms"] * c["mean_profit"], c["entry_labor_used"])
            self.assertAlmostEqual(c["overhead_labor"] + c["export_labor_used"], 200)
            self.assertAlmostEqual(c["variable_labor"], 800)
            self.assertAlmostEqual(c["entry_labor_used"], 200)
            self.assertAlmostEqual(c["domestic_revenue"] + c["export_revenue"], 1200)
        comp = self.z["comparison"]
        self.assertGreater(comp["delta_domestic_cutoff"], 0)
        self.assertLess(comp["delta_export_cutoff"], 0)
        self.assertGreater(comp["delta_industry_productivity"], 0)
        self.assertGreater(comp["delta_export_share"], 0)
        self.assertAlmostEqual(comp["welfare_gain"], 0.054772775973193646)
        self.assertNotEqual(
            comp["delta_industry_productivity"], comp["delta_delivered_productivity"]
        )

    def test_quadrature_matches_market_and_ex_ante_entry(self):
        for changes in (
            {},
            {"export_labor": "1/2", "minimum": "4/5"},
            {"entry_labor": 20},
            {"entry_labor": 200},
            {"partners": 3, "shape": "9/2", "sigma": "5/2", "exit_rate": "1/6"},
        ):
            m = replace(self.model, **changes)
            z = melitz.solve(m)["candidate"]
            for name in ("baseline", "policy"):
                with self.subTest(changes=changes, side=name):
                    for key, number in integrate(m, z[name]).items():
                        reported = float(m.entry_labor) if key == "entry_labor" else z[name][key]
                        self.assertTrue(math.isclose(number, reported, rel_tol=2e-9), key)

    def test_partitions_and_firm_choices(self):
        rows = self.z["comparison"]["intervals"]
        self.assertEqual(
            [(r["baseline"], r["policy"]) for r in rows],
            [
                ("exit", "exit"),
                ("domestic_only", "exit"),
                ("domestic_only", "domestic_only"),
                ("domestic_only", "domestic_and_export"),
                ("domestic_and_export", "domestic_and_export"),
            ],
        )
        self.assertAlmostEqual(sum(r["draw_share"] for r in rows), 1)
        for row in rows:
            phi = (row["lower"] + row["upper"]) / 2 if row["upper"] else 2 * row["lower"]
            for name in ("baseline", "policy"):
                c = self.z[name]
                domestic = 1200 * (c["price_index"] * phi / 1.5) ** 2 / 3
                export = domestic / float(Fraction(c["iceberg"])) ** 2 - 2
                profits = {
                    "exit": 0,
                    "domestic_only": domestic - 1,
                    "domestic_and_export": domestic - 1 + 2 * export,
                }
                self.assertEqual(max(profits, key=profits.get), row[name])
            upper_tail = 0 if row["upper"] is None else row["upper"] ** -4
            self.assertAlmostEqual(row["draw_share"], row["lower"] ** -4 - upper_tail)

    def test_export_boundary_and_zero_fixed_cost(self):
        # tau^s*fx = f at tau = 3/2. At a larger cost only some firms export.
        m = replace(self.model, export_labor="4/9", iceberg="3/2", baseline_iceberg="8/5")
        z = melitz.solve(m)["candidate"]
        self.assertLess(z["baseline"]["export_share"], 1)
        self.assertEqual(z["policy"]["export_share"], 1)
        self.assertEqual(z["policy"]["domestic_cutoff"], z["policy"]["export_cutoff"])
        m = replace(self.model, export_labor=0, iceberg=1)
        z = melitz.solve(m)["candidate"]
        self.assertEqual(
            z["baseline"]["industry_productivity"], z["policy"]["industry_productivity"]
        )
        self.assertGreater(z["comparison"]["welfare_gain"], 0)
        for side in ("baseline", "policy"):
            a = z[side]
            self.assertEqual(a["export_labor_used"], 0)
            self.assertEqual(a["firms"], a["exporters"])
            self.assertAlmostEqual(a["varieties"], 3 * a["firms"])
            tau = float(Fraction(a["iceberg"]))
            dom = 1200 * (a["price_index"] * a["domestic_cutoff"] / 1.5) ** 2 / 3
            self.assertLess(dom, 1)
            self.assertAlmostEqual(dom * (1 + 2 / tau**2), 1)
        z["policy"]["export_labor_used"] = 1e-23
        self.assertFalse(melitz.verify(m, z)["valid"])

    def test_lower_support_and_all_export_corner(self):
        for cost, share in ((20, "some"), (200, "all")):
            m = replace(self.model, entry_labor=cost, minimum="1/3")
            z = melitz.solve(m)["candidate"]
            for name in ("baseline", "policy"):
                c = z[name]
                self.assertEqual(c["domestic_cutoff"], 1 / 3)
                self.assertEqual(c["survival"], 1)
                self.assertEqual(c["export_share"] == 1, share == "all")
                self.assertAlmostEqual(c["mean_profit"], 0.1 * cost)
                self.assertAlmostEqual(c["entrants"], 0.1 * c["firms"])
            self.assertEqual(z["comparison"]["intervals"][0]["lower"], 1 / 3)
            self.assertNotIn("exit", [row["policy"] for row in z["comparison"]["intervals"]])
            # Both a rational boundary and the published decimal denote the same floor.
            z["comparison"]["intervals"][0]["lower"] = "1/3"
            for name in ("baseline", "policy"):
                z[name]["domestic_cutoff"] = "1/3"
            self.assertTrue(melitz.verify(m, z)["valid"])

    def test_selection_is_discrete_even_inside_the_residual_tolerance(self):
        eps = Fraction(1, 10**12)
        for change, probability in (
            ({"export_labor": Fraction(4, 9) + eps}, "export_share"),
            ({"entry_labor": Fraction(970, 81) - eps}, "survival"),
        ):
            m = replace(self.model, **change)
            z = melitz.solve(m)["candidate"]
            self.assertTrue(0 < 1 - z["baseline"][probability] < melitz.TOLERANCE)
            z["baseline"][probability] = 1
            self.assertEqual(melitz.verify(m, z)["residuals"]["baseline.selection"], 1)
        # No representable gap remains at these smaller perturbations.
        for change in (
            {"export_labor": Fraction(4, 9) + Fraction(1, 10**17)},
            {"entry_labor": Fraction(970, 81) - Fraction(1, 10**15)},
        ):
            with self.subTest(change=change), self.assertRaises(SpecError) as err:
                melitz.solve(replace(self.model, **change))
            self.assertEqual(err.exception.code, "numeric_range")

    def test_reverse_policy_identity_and_scales(self):
        m = self.model
        same = melitz.solve(replace(m, iceberg=m.baseline_iceberg))["candidate"]
        self.assertEqual(same["baseline"], same["policy"])
        self.assertTrue(all(v == 0 for k, v in same["comparison"].items() if k != "intervals"))
        rev = melitz.solve(replace(m, iceberg=m.baseline_iceberg, baseline_iceberg=m.iceberg))[
            "candidate"
        ]
        self.assertEqual(rev["baseline"], self.z["policy"])
        self.assertLess(rev["comparison"]["welfare_gain"], 0)
        scaled = melitz.solve(replace(m, labor=m.labor * 4, minimum=m.minimum * 3))["candidate"]
        for side in ("baseline", "policy"):
            self.assertEqual(scaled[side]["export_share"], self.z[side]["export_share"])
            self.assertAlmostEqual(scaled[side]["firms"], 4 * self.z[side]["firms"])
            self.assertAlmostEqual(
                scaled[side]["industry_productivity"], 3 * self.z[side]["industry_productivity"]
            )
            self.assertAlmostEqual(scaled[side]["welfare"], 6 * self.z[side]["welfare"])

    def test_verify_each_level_and_comparison_without_solver(self):
        with (
            patch.object(melitz, "_market", side_effect=AssertionError),
            patch.object(melitz, "_comparison", side_effect=AssertionError),
            patch.object(melitz, "solve", side_effect=AssertionError),
        ):
            decoded = decode_json(encode_json(self.z).encode())
            self.assertTrue(melitz.verify(self.model, decoded)["valid"])
            for name, group in self.z.items():
                for key, value in group.items():
                    if key == "intervals":
                        continue
                    with self.subTest(group=name, field=key):
                        changed = deepcopy(self.z)
                        changed[name][key] = 1 if key == "iceberg" else value * 1.01
                        self.assertFalse(melitz.verify(self.model, changed)["valid"])
            for key, value in (
                ("lower", 1.7),
                ("upper", 3),
                ("baseline", "exit"),
                ("policy", "exit"),
                ("draw_share", 1),
            ):
                changed = deepcopy(self.z)
                changed["comparison"]["intervals"][2][key] = value
                self.assertFalse(melitz.verify(self.model, changed)["valid"])
            short = deepcopy(self.z)
            short["comparison"]["intervals"].pop(2)
            self.assertFalse(melitz.verify(self.model, short)["valid"])

    def test_invalid_inputs_and_range(self):
        for key, value in (
            ("sigma", 1),
            ("shape", 2),
            ("shape", "3/2"),
            ("fixed_labor", 0),
            ("export_labor", -1),
            ("entry_labor", 0),
            ("minimum", 0),
            ("labor", True),
            ("exit_rate", 0),
            ("exit_rate", 2),
            ("partners", 0),
            ("partners", "5/2"),
            ("iceberg", "4/5"),
            ("baseline_iceberg", 0),
            ("unknown", 1),
        ):
            sample = example()
            sample["parameters"][key] = value
            with self.subTest(field=key), self.assertRaises(SpecError) as caught:
                melitz.parse(sample)
            self.assertEqual(caught.exception.path, f"model.parameters.{key}")
        for value in ("NaN", True, -1, 0, float("inf")):
            changed = deepcopy(self.z)
            changed["policy"]["price_index"] = value
            with self.assertRaises(SpecError):
                melitz.verify(self.model, changed)
        for changes in (
            {"sigma": "1.000001"},
            {"shape": "1e10"},
            {"iceberg": "1.50000000000000001"},
        ):
            with self.subTest(**changes), self.assertRaises(SpecError) as caught:
                melitz.solve(replace(self.model, **changes))
            self.assertEqual(caught.exception.code, "numeric_range")
