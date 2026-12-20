"""Romer growth rates, patent ownership, corner conditions and fiscal accounting."""

import json
import math
import unittest
from copy import deepcopy
from dataclasses import replace
from decimal import localcontext
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, romer
from econspec.jsonio import decode_json, encode_json


def example():
    return decode_json((Path(__file__).resolve().parents[1] / "examples/romer.json").read_bytes())


def price_control(m, side):
    """Bisect durable demand and the wage gap, avoiding both published growth formulas."""
    alpha, beta = float(m.alpha), float(m.beta)
    H, L, A = map(float, (m.human_capital, m.labor, m.designs))
    eta = float(m.durable_cost)
    delta, rho, sigma = map(float, (m.research_productivity, m.discount_rate, m.risk_aversion))
    gamma = 1 - alpha - beta
    subsidy = float(m.subsidy) if side == "policy" else 0
    planner = side == "planner"

    def market(research):
        hy = H - research
        g = delta * research
        r = rho + sigma * g

        def price(quantity):
            return gamma * hy**alpha * L**beta * quantity ** (gamma - 1)

        def marginal(quantity):
            return price(quantity) * (1 if planner else gamma) - r * eta

        lo, hi = 0, 1
        while marginal(hi) > 0:
            hi *= 2
        for _ in range(80):
            x = (lo + hi) / 2
            if marginal(x) > 0:
                lo = x
            else:
                hi = x
        y = A * hy**alpha * L**beta * x**gamma
        if planner:
            knowledge_value = (alpha + beta) * y / A / (r - g)
        else:
            knowledge_value = (price(x) - r * eta) * x / r
        net = delta * A * knowledge_value - (1 - subsidy) * alpha * y / hy
        return net, g, x, knowledge_value

    if market(0)[0] <= 0:
        return market(0)
    lo, hi = 0, H
    for _ in range(60):
        h = (lo + hi) / 2
        if market(h)[0] > 0:
            lo = h
        else:
            hi = h
    return market(h)


class BalancedGrowth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = romer.parse(example())
        cls.result = romer.solve(cls.m)
        cls.z = cls.result["candidate"]

    def test_provenance_and_round_trip(self):
        m = self.m
        self.assertEqual(romer.parse(m.to_dict()), m)
        self.assertEqual(m.subsidy, Fraction(1, 4))
        compiled = romer.compile_problem(m)
        self.assertEqual(compiled["model"], m.to_dict())
        self.assertIn("1990", compiled["reference"]["article"])
        self.assertEqual(set(self.z), set(romer.CANDIDATE_SCHEMA["required"]))
        rows = compiled["equations"]
        self.assertEqual(len({row["id"] for row in rows}), len(rows))
        for row in rows:
            self.assertTrue(row["variables"] and row["source"])
            for name in row["cases"]:
                self.assertLessEqual(set(row["variables"]), self.z[name].keys())
                self.assertIn(name + "." + row["condition"], self.result["checks"]["residuals"])
        self.assertIn("(13)", compiled["cases"]["baseline"])
        self.assertIn("(14)", compiled["cases"]["planner"])
        self.assertIn("EconSpec", compiled["cases"]["policy"])
        self.assertEqual(self.result["status"], "verified")
        self.assertTrue(self.result["checks"]["valid"])
        self.assertLess(self.result["checks"]["residual"], 1e-13)
        json.dumps(
            [compiled, self.result, romer.MODEL_SCHEMA, romer.CANDIDATE_SCHEMA], allow_nan=False
        )
        with localcontext(prec=5):
            self.assertEqual(romer.solve(m), self.result)

    def test_original_equations_13_and_14(self):
        reference = self.result["checks"]["reference_rates"]
        self.assertEqual(reference["baseline"]["growth"], "1/50")
        self.assertEqual(reference["planner"]["growth"], "4/75")
        self.assertEqual(reference["policy"]["growth"], "7/250")
        self.assertIn("EconSpec", reference["policy"]["source"])
        base, planner = self.z["baseline"], self.z["planner"]
        for key, expected in {
            "growth": 0.02,
            "return_rate": 0.08,
            "research_human": 2,
            "production_human": 8,
            "output": 40,
            "investment": 2.5,
            "consumption": 37.5,
            "capital": 125,
            "human_marginal_product": 1.25,
            "labor_wage": 1.25,
            "durable_price": 0.4,
            "quantity_per_design": 12.5,
            "profit_per_design": 2.5,
            "patent_value": 31.25,
            "patent_purchases": 2.5,
            "wealth": 250,
            "new_designs": 0.08,
            "subsidy_bill": 0,
        }.items():
            self.assertEqual(base[key], expected, key)
        self.assertAlmostEqual(planner["growth"], 4 / 75)
        self.assertAlmostEqual(planner["return_rate"], 11 / 75)
        self.assertAlmostEqual(planner["research_human"], 16 / 3)
        self.assertAlmostEqual(planner["production_human"], 14 / 3)
        self.assertAlmostEqual(
            planner["knowledge_shadow"] * 0.04, planner["human_marginal_product"]
        )
        self.assertNotIn("patent_value", planner)
        self.assertNotIn("knowledge_shadow", base)

    def test_subsidy_finance_and_household_wealth(self):
        base, z = self.z["baseline"], self.z["policy"]
        self.assertEqual(z["growth"], 0.028)
        self.assertEqual(z["research_human"], 2.8)
        self.assertEqual(z["production_human"], 7.2)
        self.assertLess(z["patent_value"], base["patent_value"])
        self.assertLess(z["quantity_per_design"], base["quantity_per_design"])
        wage_bill = z["research_human"] * z["human_marginal_product"]
        self.assertAlmostEqual(z["subsidy_bill"], wage_bill / 4)
        self.assertEqual(z["lump_sum_tax"], z["subsidy_bill"])
        self.assertEqual(z["government_balance"], 0)
        self.assertAlmostEqual(z["patent_purchases"], 3 * wage_bill / 4)
        self.assertAlmostEqual(z["patent_value"] * z["return_rate"], z["profit_per_design"])
        self.assertAlmostEqual(z["consumption"] + z["investment"], z["output"])
        self.assertAlmostEqual(z["growth"] * z["wealth"], z["investment"] + z["patent_purchases"])
        wage = 10 * z["human_marginal_product"] + 8 * z["labor_wage"] - z["lump_sum_tax"]
        self.assertAlmostEqual(
            (z["consumption"] - wage) / (z["return_rate"] - z["growth"]), z["wealth"]
        )
        # Numerically discount the per-patent profit flow over 40 discount horizons.
        count = 8192
        value = (
            math.fsum(
                (1 if i in (0, count) else 2 + 2 * (i % 2)) * math.exp(-40 * i / count)
                for i in range(count + 1)
            )
            * z["profit_per_design"]
            * 40
            / (3 * count * z["return_rate"])
        )
        self.assertAlmostEqual(value, z["patent_value"], places=9)

    def test_bisection_control_from_original_price_and_wage_conditions(self):
        for params in (
            {},
            {
                "alpha": "1/5",
                "beta": "1/3",
                "labor": 1,
                "subsidy": "2/3",
                "research_productivity": "1/50",
            },
            {"risk_aversion": 1, "discount_rate": "1/30", "human_capital": 7},
            {"risk_aversion": "1/2", "discount_rate": "2/25", "durable_cost": "7/5"},
            {"human_capital": "7/2"},
            {"human_capital": 1},
        ):
            m = replace(self.m, **params)
            candidate = romer.solve(m)["candidate"]
            for name in ("baseline", "policy", "planner"):
                with self.subTest(params=params, side=name):
                    _, g, quantity, value = price_control(m, name)
                    row = candidate[name]
                    self.assertAlmostEqual(g, row["growth"], places=12)
                    self.assertTrue(
                        math.isclose(quantity, row["quantity_per_design"], rel_tol=2e-13)
                    )
                    key = "knowledge_shadow" if name == "planner" else "patent_value"
                    self.assertTrue(math.isclose(value, row[key], rel_tol=2e-13))

    def test_zero_research_thresholds_and_small_perturbations(self):
        for h, regime in ((2, "planner"), (3, "policy"), (4, "baseline")):
            for shift, status in ((-1, "inactive"), (0, "threshold"), (1, "active")):
                m = replace(self.m, human_capital=Fraction(h) + Fraction(shift, 10**16))
                z = romer.solve(m)["candidate"][regime]
                self.assertEqual(z["research_status"], status)
                self.assertEqual(z["research_slack"] > 0, shift < 0)
                self.assertEqual(z["growth"] > 0, shift > 0)
                self.assertEqual(z["new_designs"] > 0, shift > 0)
                if shift <= 0:
                    self.assertEqual(z["investment"], 0)
                    self.assertEqual(z["consumption"], z["output"])
        m = replace(self.m, human_capital="7/2")
        z = romer.solve(m)["candidate"]
        self.assertEqual(z["baseline"]["growth"], 0)
        self.assertGreater(z["policy"]["growth"], 0)
        self.assertGreater(z["policy"]["subsidy_bill"], 0)

    def test_equal_growth_need_not_equalize_allocations(self):
        m = replace(self.m, subsidy="15/22")
        z = romer.solve(m)["candidate"]
        self.assertEqual(z["comparison"]["planner_minus_policy"], 0)
        self.assertEqual(z["planner"]["research_human"], z["policy"]["research_human"])
        self.assertAlmostEqual(z["planner"]["capital"], 4 * z["policy"]["capital"])
        more = romer.solve(replace(m, subsidy="9/10"))["candidate"]
        self.assertLess(more["comparison"]["planner_minus_policy"], 0)

    def test_no_subsidy_and_scale_invariance(self):
        m = replace(self.m, subsidy=0)
        z = romer.solve(m)["candidate"]
        self.assertEqual(z["baseline"], z["policy"])
        self.assertTrue(all(v == 0 for k, v in z["comparison"].items() if k.startswith("delta_")))
        scaled = romer.solve(replace(self.m, designs=20))["candidate"]
        larger_labor = romer.solve(replace(self.m, labor=32))["candidate"]
        for name in ("baseline", "planner", "policy"):
            before = self.z[name]
            self.assertEqual(before["growth"], larger_labor[name]["growth"])
            self.assertEqual(before["growth"], scaled[name]["growth"])
            self.assertEqual(before["quantity_per_design"], scaled[name]["quantity_per_design"])
            key = "knowledge_shadow" if name == "planner" else "patent_value"
            self.assertEqual(before[key], scaled[name][key])
            for key in ("capital", "output", "consumption", "investment", "new_designs"):
                self.assertAlmostEqual(5 * before[key], scaled[name][key])
            self.assertAlmostEqual(2 * before["output"], larger_labor[name]["output"])

    def test_all_reported_fields_and_government_are_audited(self):
        with (
            patch.object(romer, "_allocation", side_effect=AssertionError),
            patch.object(romer, "solve", side_effect=AssertionError),
        ):
            self.assertTrue(
                romer.verify(self.m, decode_json(encode_json(self.z).encode()))["valid"]
            )
            for name, row in self.z.items():
                for key, value in row.items():
                    with self.subTest(group=name, key=key):
                        changed = deepcopy(self.z)
                        if key == "research_status":
                            changed[name][key] = "inactive"
                        elif key == "subsidy":
                            changed[name][key] = "1/2"
                        else:
                            changed[name][key] = value * 1.02 if value else 1e-25
                        self.assertFalse(romer.verify(self.m, changed)["valid"])
            changed = deepcopy(self.z)
            changed["policy"]["lump_sum_tax"] = math.nextafter(changed["policy"]["lump_sum_tax"], 0)
            self.assertEqual(romer.verify(self.m, changed)["residuals"]["policy.government"], 1)
        m = replace(self.m, subsidy="1e-17")
        z = romer.solve(m)["candidate"]
        self.assertGreater(z["comparison"]["delta_growth"], 0)
        self.assertEqual(z["baseline"]["patent_value"], z["policy"]["patent_value"])
        self.assertEqual(z["comparison"]["delta_patent_value"], -4.6875e-16)
        self.assertEqual(z["comparison"]["delta_quantity_per_design"], -1.875e-16)
        changed = deepcopy(z)
        changed["comparison"]["delta_patent_value"] = 0
        self.assertFalse(romer.verify(m, changed)["valid"])
        self.assertGreater(z["policy"]["subsidy_bill"], 0)
        z["policy"]["subsidy_bill"] = z["policy"]["lump_sum_tax"] = 0
        self.assertFalse(romer.verify(m, z)["valid"])

    def test_fiscal_precision_at_an_almost_full_reimbursement(self):
        m = replace(self.m, subsidy="0.99999999999999999")
        result = romer.solve(m)
        self.assertTrue(result["checks"]["valid"])
        self.assertLess(abs(result["checks"]["residuals"]["policy.present_value"]), 1e-13)
        z = result["candidate"]
        self.assertGreater(z["policy"]["production_human"], 0)
        self.assertEqual(z["policy"]["research_human"], float(m.human_capital))
        self.assertGreater(z["policy"]["lump_sum_tax"], z["policy"]["output"])
        z["policy"]["lump_sum_tax"] = str(
            Fraction(str(z["policy"]["lump_sum_tax"])) + Fraction(1, 10**95)
        )
        self.assertEqual(romer.verify(m, z)["residuals"]["policy.government"], 1)

    def test_validation_finite_utility_and_numeric_range(self):
        for key, value in (
            ("alpha", 0),
            ("alpha", 1),
            ("beta", "3/4"),
            ("labor", 0),
            ("durable_cost", True),
            ("designs", -1),
            ("discount_rate", 0),
            ("human_capital", 0),
            ("risk_aversion", 0),
            ("research_productivity", 0),
            ("subsidy", 1),
            ("subsidy", "-1/4"),
            ("extra", 1),
        ):
            obj = example()
            obj["parameters"][key] = value
            with self.subTest(key=key), self.assertRaises(SpecError) as caught:
                romer.parse(obj)
            self.assertEqual(caught.exception.path, "model.parameters." + key)
        for sigma in ("3/5", "1/2"):
            with self.assertRaises(SpecError) as caught:
                replace(self.m, risk_aversion=sigma)
            self.assertEqual(caught.exception.code, "nonfinite_utility")
        with self.assertRaises(SpecError) as caught:
            romer.solve(replace(self.m, alpha="1/10000", beta="1/10000"))
        self.assertEqual(caught.exception.code, "numeric_range")
        for val in (True, "NaN", math.inf, 0, -1):
            changed = deepcopy(self.z)
            changed["planner"]["knowledge_shadow"] = val
            with self.assertRaises(SpecError):
                romer.verify(self.m, changed)
