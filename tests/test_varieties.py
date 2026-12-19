"""Dixit–Stiglitz free entry, transfers and the planner's allocation."""

import json
import math
import unittest
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError
from econspec import varieties as v


def example():
    path = Path(__file__).resolve().parents[1] / "examples" / "varieties.json"
    return json.loads(path.read_text(encoding="utf-8"))


class VarietiesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = v.parse(example())
        cls.r = v.solve(cls.m)

    def test_model_and_compiled_equations_round_trip(self):
        spec = self.m.to_dict()
        self.assertEqual(v.parse(spec), self.m)
        self.assertEqual(self.m.marginal_labor, Fraction(2, 3))
        compiled = v.compile_problem(self.m)
        self.assertEqual(compiled["model"], spec)
        self.assertEqual(set(compiled["variables"]), set(self.r["candidate"]))
        self.assertEqual(set(v.CANDIDATE_SCHEMA["required"]), set(self.r["candidate"]))
        self.assertEqual(v.MODEL_SCHEMA["properties"]["kind"]["const"], spec["kind"])
        rows = compiled["equations"]
        self.assertEqual(sum(row["used_for_closure"] for row in rows), len(compiled["variables"]))
        self.assertEqual({row["id"] for row in rows}, set(self.r["checks"]["residuals"]))
        self.assertEqual(
            {row["id"] for row in rows if not row["used_for_closure"]},
            {"resources", "budget", "ces_spending", "ces_demand"},
        )
        self.assertTrue(all(row["variables"] and row["source"] for row in rows))
        self.assertIn("1977", compiled["reference"]["article"])
        self.assertIn("entry_fee", next(r for r in rows if r["id"] == "license")["parameters"])
        json.dumps([compiled, self.r, v.MODEL_SCHEMA, v.CANDIDATE_SCHEMA], allow_nan=False)

    def test_balanced_budget_and_manually_computed_levels(self):
        r = self.r
        self.assertEqual(r["status"], "verified")
        self.assertTrue(r["converged"])
        for audit in (r["checks"], *r["reference_checks"].values()):
            self.assertTrue(audit["valid"])
            self.assertLess(audit["residual"], 1e-13)
        z = r["candidate"]
        for key, target in {
            "wage": 1,
            "price": 1,
            "markup": 1.5,
            "varieties": 60,
            "output_per_firm": 12,
            "labor_per_firm": 10,
            "revenue_per_firm": 12,
            "profit_per_firm": 0,
            "total_profit": 0,
            "industry_labor": 600,
            "compliance_total": 0,
            "fee_revenue": 120,
            "rebate": 120,
            "income": 1440,
            "outside": 720,
            "spending": 720,
            "price_index": 1 / math.sqrt(60),
            "ces_quantity": 720 * math.sqrt(60),
            "utility": 720 * 60**0.25,
            "W": math.log(720) + math.log(60) / 4,
        }.items():
            self.assertAlmostEqual(z[key], target, places=10, msg=key)
        for key, n, x, outside in (
            ("baseline", 110, 6, 660),
            ("labor_barrier", 55, 12, 660),
            ("planner", 132, 6, 528),
        ):
            row = r[key]
            self.assertEqual(
                (row["varieties"], row["output_per_firm"], row["outside"]), (n, x, outside)
            )
            self.assertAlmostEqual(row["utility"], math.sqrt(outside * x * n**1.5))
        self.assertEqual(r["labor_barrier"]["compliance_total"], 110)
        self.assertEqual(r["labor_barrier"]["rebate"], 0)
        self.assertAlmostEqual(r["comparison"]["vs_baseline"]["delta_W"], -0.06452257390294847)
        self.assertAlmostEqual(
            r["comparison"]["vs_labor_barrier"]["delta_W"], 1.25 * math.log(60 / 55)
        )
        self.assertAlmostEqual(r["comparison"]["planner_minus_market"]["W"], 0.08969196584131023)

    def test_price_deviations_lose_money_holding_index_fixed(self):
        z = self.r["candidate"]
        for p in (0.5, 0.9, 0.999, 1.001, 1.1, 1.5, 100):
            x = z["spending"] * z["price_index"] ** 2 / p**3
            profit = (p - 2 / 3) * x - 2 - 2
            self.assertLess(profit, z["profit_per_firm"])

    def test_planner_dominates_feasible_perturbations(self):
        optimum = self.r["planner"]
        self.assertTrue(v.verify_planner(self.m, optimum)["valid"])
        market = {k: self.r["candidate"][k] for k in optimum}
        audit = v.verify_planner(self.m, market)
        self.assertEqual(audit["residuals"]["resources"], 0)
        self.assertFalse(audit["valid"])
        for n, quantity in ((131, 792), (133, 792), (132, 791), (132, 793), (88, 700)):
            outside = 1320 - 2 * n - (2 / 3) * quantity
            self.assertLess(math.sqrt(outside * quantity * math.sqrt(n)), optimum["utility"])

    def test_compliance_absorbs_labor_and_fee_is_a_transfer(self):
        for share, sigma in (("1/4", "5/3"), ("4/5", 6), ("1/10", "3/2")):
            with self.subTest(share=share, sigma=sigma):
                m = replace(self.m, labor=1307, share=share, sigma=sigma, compliance_labor="1/5")
                r = v.solve(m)
                z, barrier, planner = r["candidate"], r["labor_barrier"], r["planner"]
                self.assertNotEqual(z["varieties"], round(z["varieties"]))
                self.assertAlmostEqual(z["compliance_total"], z["varieties"] / 5)
                self.assertAlmostEqual(z["industry_labor"] + z["outside"], 1307)
                self.assertAlmostEqual(z["income"], 1307 + 2 * z["varieties"])
                self.assertAlmostEqual(z["price_index"] * z["ces_quantity"], z["spending"])
                self.assertEqual(z["output_per_firm"], barrier["output_per_firm"])
                self.assertEqual(z["price"], r["baseline"]["price"])
                self.assertLess(barrier["varieties"], z["varieties"])
                self.assertLess(z["varieties"], r["baseline"]["varieties"])
                self.assertLess(barrier["utility"], z["utility"])
                self.assertLess(z["utility"], planner["utility"])
                self.assertEqual(planner, v.solve(replace(m, entry_fee=0))["planner"])
                self.assertLess(
                    planner["varieties"],
                    v.solve(replace(m, compliance_labor=0))["planner"]["varieties"],
                )
                self.assertAlmostEqual(
                    planner["industry_labor"],
                    planner["varieties"] * (2.2 + (2 / 3) * planner["output_per_firm"]),
                )

    def test_no_policy_defaults_and_free_entry(self):
        spec = example()
        del spec["parameters"]["entry_fee"], spec["parameters"]["compliance_labor"]
        r = v.solve(v.parse(spec))
        self.assertEqual(r["candidate"], self.r["baseline"])
        self.assertEqual(r["candidate"], r["labor_barrier"])
        self.assertEqual(r["candidate"]["output_per_firm"], r["planner"]["output_per_firm"])
        self.assertLess(r["candidate"]["varieties"], r["planner"]["varieties"])
        self.assertTrue(all(value == 0 for value in r["comparison"]["vs_baseline"].values()))

    def test_every_field_is_audited_without_solving(self):
        with patch.object(v, "_allocation", side_effect=AssertionError):
            for key, verify in (("candidate", v.verify), ("planner", v.verify_planner)):
                z = self.r[key]
                self.assertTrue(verify(self.m, z)["valid"])
                for field, value in z.items():
                    with self.subTest(kind=key, field=field):
                        tampered = {**z, field: 1.01 * value if value else 0.01}
                        self.assertFalse(verify(self.m, tampered)["valid"])
            wrong = v.verify(self.m, self.r["labor_barrier"])
            self.assertFalse(wrong["valid"])
            self.assertNotEqual(wrong["residuals"]["license"], 0)

    def test_tiny_transfers_and_invalid_candidates(self):
        m = replace(self.m, entry_fee="1e-25")
        z = v.solve(m)["candidate"]
        self.assertGreater(z["rebate"], 0)
        self.assertLess(z["rebate"], v.TOLERANCE)
        self.assertFalse(v.verify(m, {**z, "rebate": 0})["valid"])
        for change in (
            {"price": 0},
            {"price": True},
            {"W": math.inf},
            {"W": "1e399"},
            {"varieties": -1},
            {"checks": {}},
            {"utility": "NaN"},
        ):
            with self.subTest(change=change), self.assertRaises(SpecError):
                v.verify(m, {**z, **change})
        with self.assertRaises(SpecError):
            v.verify(m, {})

    def test_model_domain_and_finite_arithmetic(self):
        for key, value in (
            ("share", 0),
            ("share", 1),
            ("labor", True),
            ("sigma", 1),
            ("marginal_labor", 0),
            ("entry_fee", -1),
            ("compliance_labor", -1),
            ("fixed_labor", 0),
            ("unknown", 2),
            ("share", "1/0"),
        ):
            spec = example()
            spec["parameters"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(SpecError) as caught:
                v.parse(spec)
            self.assertEqual(caught.exception.path, f"model.parameters.{key}")
        with self.assertRaises(SpecError):
            v.parse({**example(), "kind": "another.kind"})
        for sigma in ("1.00001", "1e30"):
            with self.subTest(sigma=sigma), self.assertRaises(SpecError) as caught:
                v.solve(replace(self.m, sigma=sigma))
            self.assertEqual(caught.exception.code, "numeric_range")
