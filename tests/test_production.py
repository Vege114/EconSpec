"""Closed forms and candidate checks for the one-factor production compiler."""

import json
import unittest
from decimal import Decimal
from fractions import Fraction
from math import sqrt
from pathlib import Path
from unittest.mock import patch

from econspec import production
from econspec.model import SpecError
from econspec.static_model import parse

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def example(name="production"):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def candidate(solution):
    return {k: solution[k] for k in ("prices", "allocations", "firms")}


class ProductionCases(unittest.TestCase):
    def test_roadmap_and_productivity_scaling(self):
        raw = example()
        for value in (2, 5, "3/7", "1/10000000000000000"):
            with self.subTest(productivity=value):
                raw["parameters"]["A"]["value"] = value
                model = parse(raw)
                solution = production.solve(model)
                half = str(Fraction(value) / 2)
                self.assertEqual(solution["arithmetic"], "exact")
                self.assertEqual(solution["prices"], {"labor": half, "food": "1"})
                self.assertEqual(
                    solution["firms"]["farm"],
                    {
                        "input": "1",
                        "output": str(value),
                        "profit": half,
                    },
                )
                self.assertEqual(
                    solution["allocations"]["worker"], {"labor": "0", "food": str(value)}
                )
                self.assertTrue(solution["checks"]["valid"])
                self.assertEqual(solution["checks"]["relative_tolerance"], 0)
                reduced = production.revenue_system(model)
                self.assertEqual(reduced["matrix"], [["1/2"]])
                self.assertEqual(reduced["rhs"], ["1"])
                self.assertEqual(reduced["dropped_market"], "labor")

    def test_two_outputs_with_leisure_and_mixed_ownership(self):
        raw = example("two_sectors")
        result = production.solve(parse(raw))
        # Substituting profits into household demand gives 20 L_f − 3 L_m = 48
        # and −7 L_f + 15 L_m = 54 at a wage of 1.
        a, b = Fraction(98, 31), Fraction(472, 93)
        self.assertEqual(result["firms"]["farm"]["input"], str(a))
        self.assertEqual(result["firms"]["mill"]["input"], str(b))
        self.assertEqual(result["allocations"]["a"]["time"], str(10 - a - b))
        self.assertAlmostEqual(result["prices"]["food"], sqrt(a))
        self.assertAlmostEqual(result["prices"]["cloth"], 2 * sqrt(b) / 3)
        self.assertTrue(result["checks"]["valid"])
        self.assertEqual(result["arithmetic"], "mixed")
        self.assertEqual(result["checks"]["relative_tolerance"], 1e-12)
        # Lossless JSON decoding on the CLI parses non-integral values as Decimal.
        parsed = json.loads(json.dumps(candidate(result)), parse_float=Decimal)
        self.assertEqual(production.verify(parse(raw), **parsed), result["checks"])

        raw["numeraire"] = "cloth"
        raw["goods"].reverse()
        raw["firms"].reverse()
        raw["households"].reverse()
        other = production.solve(parse(raw))
        self.assertEqual(other["allocations"], result["allocations"])
        self.assertEqual(other["prices"]["cloth"], "1")
        self.assertAlmostEqual(other["prices"]["food"], sqrt(a) / (2 * sqrt(b) / 3))

    def test_same_output_competitors_and_different_owners(self):
        raw = example()
        raw["parameters"]["A"]["value"] = 3
        raw["resources"]["labor"] = 25
        worker, farm = raw["households"][0], raw["firms"][0]
        worker["endowment"]["labor"] = 5
        raw["households"].append({**worker, "id": "other", "endowment": {"labor": 20}})
        raw["firms"].append(
            {
                **farm,
                "id": "orchard",
                "owners": {"other": 1},
                "technology": {**farm["technology"], "productivity": 4},
            }
        )
        model = parse(raw)
        reduced = production.revenue_system(model)
        self.assertEqual(
            reduced["profit_shares"],
            {
                "worker": {"food": "9/25"},
                "other": {"food": "16/25"},
            },
        )
        result = production.solve(model)
        self.assertEqual(result["prices"]["labor"], "1/2")
        self.assertEqual(result["incomes"], {"worker": "7", "other": "18"})
        self.assertEqual(result["firms"]["farm"], {"input": "9", "output": "9", "profit": "9/2"})
        self.assertEqual(result["firms"]["orchard"], {"input": "16", "output": "16", "profit": "8"})

        # Reassigning ownership leaves aggregate profit and physical markets
        # unchanged, but invalidates both household budgets.
        farm["owners"] = {"other": 1}
        checks = production.verify(parse(raw), **candidate(result))
        self.assertFalse(checks["valid"])
        self.assertEqual(checks["market_residuals"], {"food": "0", "labor": "0"})
        self.assertEqual(checks["budget_residuals"], {"worker": "9/2", "other": "-9/2"})

    def test_zero_sales_in_a_self_financing_sector_is_diagnosed(self):
        raw = example("two_sectors")
        a, b = raw["households"]
        a["endowment"] = {"time": 10}
        b["endowment"] = {"time": 0}
        a["preferences"]["shares"] = {"food": 1}
        b["preferences"]["shares"] = {"cloth": 1}
        raw["firms"][0]["owners"] = {"a": 1}
        model = parse(raw)
        with self.assertRaises(SpecError) as caught:
            production.solve(model)
        self.assertEqual(caught.exception.code, "zero_sales")
        self.assertEqual(caught.exception.path, "model.goods[2]")

    def test_full_dimensions_and_irrational_prices(self):
        goods = ["time", *(f"g{i}" for i in range(11))]
        households = [f"h{i}" for i in range(32)]
        raw = {
            "kind": "static.competitive",
            "goods": goods,
            "numeraire": "time",
            "markets": goods,
            "resources": {"time": 32},
            "households": [
                {
                    "id": h,
                    "endowment": {"time": 1},
                    "preferences": {
                        "kind": "cobb_douglas",
                        "shares": {g: "1/11" for g in goods[1:]},
                    },
                }
                for h in households
            ],
            "firms": [
                {
                    "id": f"f{i}",
                    "technology": {
                        "kind": "sqrt",
                        "input": "time",
                        "output": goods[1 + i % 11],
                        "productivity": i + 1,
                    },
                    "owners": {h: "1/32" for h in households},
                }
                for i in range(32)
            ],
        }
        result = production.solve(parse(raw))
        self.assertTrue(result["checks"]["valid"])
        self.assertEqual(set(result["incomes"].values()), {"2"})
        for k, g in enumerate(goods[1:]):
            # Identical shares imply identical sector sales and employment.
            firms = list(range(k, 32, 11))
            industry_labor = sum(Fraction(result["firms"][f"f{i}"]["input"]) for i in firms)
            self.assertEqual(industry_labor, Fraction(32, 11))
            expected = 2 * sqrt(industry_labor / sum((i + 1) ** 2 for i in firms))
            self.assertAlmostEqual(result["prices"][g], expected)


class CandidateChecks(unittest.TestCase):
    def setUp(self):
        self.model = parse(example())
        self.candidate = candidate(production.solve(self.model))

    def check_candidate(self):
        with patch.object(production, "_system", side_effect=AssertionError("reused solver")):
            result = production.verify(self.model, **self.candidate)
        self.assertFalse(result["valid"])
        return result

    def test_wrong_consumption_breaks_budget_and_clearing(self):
        self.candidate["allocations"]["worker"]["food"] = 1
        checks = self.check_candidate()
        self.assertEqual(checks["budget_residuals"]["worker"], "-1")
        self.assertEqual(checks["market_residuals"]["food"], "-1")

    def test_profit_optimality_is_independent_of_feasibility(self):
        self.candidate["prices"]["labor"] = "1/2"
        self.candidate["firms"]["farm"]["profit"] = "3/2"
        checks = self.check_candidate()
        self.assertEqual(checks["budget_residuals"]["worker"], "0")
        self.assertEqual(checks["market_residuals"], {"food": "0", "labor": "0"})
        self.assertEqual(
            checks["firm_residuals"]["farm"],
            {
                "technology": "0",
                "profit": "0",
                "optimality": "-2",
            },
        )

    def test_check_dropped_factor_market_and_technology(self):
        self.candidate["firms"]["farm"]["input"] = 2
        checks = self.check_candidate()
        self.assertEqual(checks["market_residuals"]["labor"], "1")
        self.assertEqual(checks["firm_residuals"]["farm"]["technology"], "-4")
        self.assertEqual(checks["firm_residuals"]["farm"]["profit"], "-1")

    def test_normalization_and_signs(self):
        self.candidate["prices"] = {"labor": 2, "food": 2}
        self.candidate["firms"]["farm"]["profit"] = 2
        self.assertEqual(self.check_candidate()["numeraire_residual"], "1")
        self.candidate["prices"]["food"] = 0
        self.candidate["firms"]["farm"]["output"] = -2
        self.candidate["allocations"]["worker"]["food"] = -2
        checks = self.check_candidate()
        self.assertFalse(checks["firms_positive"])
        self.assertFalse(checks["prices_positive"])
        self.assertFalse(checks["allocations_nonnegative"])

    def test_no_fixed_absolute_tolerance_or_exact_rounding(self):
        epsilon = Fraction(1, 10**60)
        self.candidate["prices"]["labor"] = str(1 + epsilon)
        self.assertEqual(
            self.check_candidate()["firm_residuals"]["farm"]["optimality"], str(4 * epsilon)
        )
        self.candidate["prices"]["labor"] = 1.0
        self.candidate["allocations"]["worker"]["labor"] = 1e-50
        self.assertEqual(self.check_candidate()["share_residuals"]["worker"]["labor"], 1e-50)

    def test_candidate_shape_and_numbers(self):
        for value in (None, True, "1/0", float("inf")):
            self.candidate["firms"]["farm"]["profit"] = value
            with self.assertRaises(SpecError) as caught:
                production.verify(self.model, **self.candidate)
            self.assertEqual(caught.exception.path, "firms.farm.profit")
        self.candidate["firms"]["farm"].pop("input")
        with self.assertRaises(SpecError) as caught:
            production.verify(self.model, **self.candidate)
        self.assertEqual(caught.exception.path, "firms.farm.input")
