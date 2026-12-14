"""Regression cases with independent closed forms and invalid candidates."""

import json
import random
import unittest
from dataclasses import replace
from fractions import Fraction as Q

from econspec.model import Agent, Economy, SpecError, parse_model
from econspec.solver import compile_model, solve_equilibrium, verify_equilibrium


def exchange(transfer=0):
    return parse_model(
        {
            "goods": ["x", "y"],
            "numeraire": "y",
            "agents": [
                {
                    "id": "A",
                    "shares": {"x": "0.7", "y": "0.3"},
                    "endowment": {"x": 5, "y": 5 + transfer},
                },
                {
                    "id": "B",
                    "shares": {"x": "0.3", "y": "0.7"},
                    "endowment": {"x": 5, "y": 5 - transfer},
                },
            ],
        }
    )


class ExactSolverTests(unittest.TestCase):
    def test_system_and_solution_after_transfer(self):
        model = exchange(2)
        equations = compile_model(model)
        self.assertEqual(equations["supply"], {"x": "10", "y": "10"})
        self.assertEqual(equations["market_matrix"], [["5", "-29/5"], ["-5", "29/5"]])
        self.assertEqual(equations["dropped_market"], "y")
        self.assertEqual(equations["matrix"], [["5", "-29/5"], ["0", "1"]])
        self.assertEqual(equations["rhs"], ["0", "1"])

        result = solve_equilibrium(model)
        self.assertEqual(result.prices, (Q(29, 25), 1))
        self.assertEqual(result.incomes, (Q(64, 5), Q(44, 5)))
        self.assertEqual(result.allocations, ((Q(224, 29), Q(96, 25)), (Q(66, 29), Q(154, 25))))
        report = json.loads(json.dumps(result.to_dict()))
        self.assertEqual(report["prices"], {"x": "29/25", "y": "1"})
        self.assertEqual(report["incomes"], {"A": "64/5", "B": "44/5"})
        self.assertEqual(report["allocations"]["A"], {"x": "224/29", "y": "96/25"})
        self.assertTrue(report["checks"]["valid"])

    def test_three_goods_specialized_endowments(self):
        # The share matrix is doubly stochastic. Each household therefore
        # has the same income, so prices are inversely proportional to supplies.
        agents = (
            Agent("A", (Q(1, 2), Q(1, 3), Q(1, 6)), (Q(2), Q(0), Q(0))),
            Agent("B", (Q(1, 6), Q(1, 2), Q(1, 3)), (Q(0), Q(3), Q(0))),
            Agent("C", (Q(1, 3), Q(1, 6), Q(1, 2)), (Q(0), Q(0), Q(7))),
        )
        model = Economy(("x", "y", "z"), "y", agents)
        solved = solve_equilibrium(model)
        self.assertEqual(solved.prices, (Q(3, 2), 1, Q(3, 7)))
        self.assertEqual(solved.incomes, (3, 3, 3))
        self.assertEqual(solved.allocations[0], (1, 1, Q(7, 6)))
        for k, name in enumerate(model.goods):
            other = solve_equilibrium(replace(model, numeraire=name))
            self.assertEqual(other.allocations, solved.allocations)
            self.assertEqual(other.prices, tuple(p / solved.prices[k] for p in solved.prices))

    def test_two_good_formula_for_many_households(self):
        rng = random.Random(314159)
        for n in (1, 2, 4, 9, 32):
            with self.subTest(n=n):
                agents = []
                for i in range(n):
                    alpha = Q(rng.randrange(1, 100), 100)
                    amounts = (Q(rng.randrange(1, 50), 7), Q(rng.randrange(1, 50), 3))
                    agents.append(Agent(str(i), (alpha, 1 - alpha), amounts))
                model = Economy(("x", "y"), "y", tuple(agents))
                expected = sum(a.shares[0] * a.endowment[1] for a in agents) / sum(
                    a.shares[1] * a.endowment[0] for a in agents
                )
                self.assertEqual(solve_equilibrium(model).prices, (expected, 1))

    def test_one_owner_consumes_exact_endowment_at_small_positive_prices(self):
        share = Q(1, 10**17)
        owner = Agent("A", (share, 1 - share), (Q(10**17), Q(1, 10**17)))
        result = solve_equilibrium(Economy(("x", "y"), "y", (owner,)))
        self.assertEqual(result.allocations, (owner.endowment,))
        self.assertEqual(result.prices[0], Q(1, (10**17 - 1) * 10**34))

    def test_max_dimensions_and_goods_order(self):
        goods = tuple(f"g{i}" for i in range(12))
        rng = random.Random(88)
        prices = tuple(Q(k + 1, 5) for k in range(12))
        spending = [[rng.randrange(10, 50) for _ in goods] for _ in range(32)]
        values = [row.copy() for row in spending]
        # Engineer endowments at known equilibrium prices by moving value
        # while preserving each household's income and each good's supply.
        for i in range(32):
            j = (i + 1) % 32
            g, h = rng.sample(range(12), 2)
            values[i][g] += 1
            values[i][h] -= 1
            values[j][g] -= 1
            values[j][h] += 1
        agents = []
        for i, row in enumerate(spending):
            shares = tuple(Q(w, sum(row)) for w in row)
            endowments = tuple(v / p for v, p in zip(values[i], prices))
            agents.append(Agent(str(i), shares, endowments))
        model = Economy(goods, goods[4], tuple(agents))
        solved = solve_equilibrium(model)
        self.assertEqual(solved.prices, prices)
        self.assertEqual(solved.incomes, tuple(map(sum, spending)))
        raw = model.to_dict()
        raw["goods"].reverse()
        raw["agents"].reverse()
        self.assertEqual(solve_equilibrium(parse_model(raw)).to_dict(), solved.to_dict())


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.model = exchange()
        self.optimal = ((7, 3), (3, 7))

    def test_normalization_is_required_even_if_relative_prices_are_correct(self):
        self.assertTrue(verify_equilibrium(self.model, (1, 1), self.optimal)["valid"])
        scaled = verify_equilibrium(self.model, (2, 2), self.optimal)
        self.assertFalse(scaled["valid"])
        self.assertEqual(scaled["numeraire_residual"], "1")

    def test_budget_balance_and_clearing_do_not_guarantee_optimality(self):
        checks = verify_equilibrium(self.model, (1, 1), ((5, 5), (5, 5)))
        self.assertFalse(checks["valid"])
        self.assertEqual(checks["budget_residuals"], {"A": "0", "B": "0"})
        self.assertEqual(checks["market_residuals"], {"x": "0", "y": "0"})
        self.assertEqual(checks["share_residuals"]["A"], {"x": "-2", "y": "2"})

    def test_walras_law_does_not_guarantee_market_clearing(self):
        optimal_at_wrong_prices = ((Q(21, 4), Q(9, 2)), (Q(9, 4), Q(21, 2)))
        checks = verify_equilibrium(self.model, (2, 1), optimal_at_wrong_prices)
        self.assertFalse(checks["valid"])
        self.assertEqual(checks["walras_residual"], "0")
        self.assertEqual(checks["market_residuals"], {"x": "-5/2", "y": "5"})
        self.assertEqual(checks["share_residuals"]["B"], {"x": "0", "y": "0"})

    def test_tiny_budget_gap_is_not_rounded_away(self):
        epsilon = Q(1, 10**40)
        checks = verify_equilibrium(self.model, (1, 1), ((7 + epsilon, 3), (3, 7)))
        self.assertFalse(checks["valid"])
        self.assertEqual(checks["budget_residuals"]["A"], str(epsilon))
        self.assertEqual(checks["walras_residual"], str(epsilon))

    def test_zero_and_negative_candidates_do_not_crash(self):
        checks = verify_equilibrium(self.model, (0, 0), self.optimal)
        self.assertFalse(checks["prices_positive"])
        self.assertFalse(checks["incomes_positive"])
        self.assertFalse(checks["valid"])
        bad = verify_equilibrium(self.model, (1, 1), ((-1, 0), (11, 10)))
        self.assertFalse(bad["allocations_positive"])
        self.assertFalse(bad["valid"])

    def test_reject_ambiguous_shape_or_inexact_numbers(self):
        for prices, bundles in [
            ((1,), self.optimal),
            ((True, 1), self.optimal),
            ((1, 1), ((7, 3),)),
            ((1, 1), ((7, 3), (3, 7, 0))),
            ((1, 1), ((7, 3), (3.0, 7))),
        ]:
            with self.subTest(prices=prices, bundles=bundles), self.assertRaises(SpecError):
                verify_equilibrium(self.model, prices, bundles)
