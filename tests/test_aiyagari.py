"""Stationary household policies, endogenous prices and independent distribution checks."""

import math
import unittest
from bisect import bisect_right
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, aiyagari
from econspec.jsonio import decode_json, encode_json

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/aiyagari.json"


def example(n=60):
    raw = decode_json(EXAMPLE.read_bytes())
    raw["grid"]["intervals"] = n
    return raw


def advance(case, transition, mass):
    """Transport mass conditional on earnings before splitting projected assets."""
    grid = case["grid"]
    after = [[0.0] * len(grid) for _ in range(2)]
    for z, row in enumerate(transition):
        for a, weight in enumerate(mass[z]):
            if not weight:
                continue
            target = case["savings"][z][a]
            j = min(len(grid) - 2, bisect_right(grid, target) - 1)
            share = (grid[j + 1] - target) / (grid[j + 1] - grid[j])
            for future, prob in enumerate(row):
                after[future][j] += weight * prob * share
                after[future][j + 1] += weight * prob * (1 - share)
    return after


class IncompleteMarkets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.economy = aiyagari.parse(decode_json(EXAMPLE.read_bytes()))
        cls.result = aiyagari.solve(cls.economy)
        cls.small = aiyagari.parse(example())
        cls.coarse = aiyagari.solve(cls.small)

    def test_two_stationary_distributions_and_market_clearing(self):
        result = self.result
        m = self.economy
        compiled = aiyagari.compile_problem(m)
        self.assertEqual(m, aiyagari.parse(compiled["model"]))
        self.assertEqual(compiled["states_per_case"], 482)
        self.assertEqual(len({x["id"] for x in compiled["equations"] if x["source"]}), 11)
        self.assertEqual(result["status"], "verified")
        self.assertLess(result["checks"]["residual"], 1e-8)
        for name in ("baseline", "policy"):
            case = result["candidate"][name]
            grid = case["grid"]
            self.assertIn(0.0, grid)
            self.assertEqual(len(grid), 241)
            mass = case["distribution"]
            marginal = [x + y for x, y in zip(*mass, strict=True)]
            self.assertAlmostEqual(sum(marginal), 1, places=13)
            self.assertTrue(all(p >= 0 for row in mass for p in row))
            forecast = advance(case, m.transition, mass)
            self.assertLess(
                sum(abs(x - y) for z in (0, 1) for x, y in zip(mass[z], forecast[z], strict=True)),
                1e-13,
            )
            assets = sum(a * p for a, p in zip(grid, marginal, strict=True))
            k, y, w, r = map(case.get, ("capital", "output", "wage", "interest"))
            self.assertAlmostEqual(assets, case["assets"], places=12)
            self.assertAlmostEqual(assets, k, places=8)
            self.assertAlmostEqual(r + m.depreciation, m.alpha * y / k, places=12)
            self.assertAlmostEqual(w, (1 - m.alpha) * y, places=12)
            self.assertAlmostEqual(y, k**m.alpha, places=12)
            self.assertAlmostEqual(y, case["consumption"] + m.depreciation * k, places=8)
            self.assertLess(m.beta * (1 + r), 1)
            for z in (0, 1):
                for j, a in enumerate(grid):
                    saving = case["savings"][z][j]
                    c = case["household_consumption"][z][j]
                    self.assertGreater(c, 0)
                    self.assertGreaterEqual(saving, grid[0])
                    self.assertAlmostEqual(saving + c, a * (1 + r) + m.efficiency[z] * w, places=11)
            for key in ("p10", "p25", "p50", "p75", "p90"):
                idx = grid.index(case[key])
                q = int(key[1:]) / 100
                self.assertLess(sum(marginal[:idx]), q)
                self.assertGreaterEqual(sum(marginal[: idx + 1]), q)

    def test_borrowing_limit_and_grid_sensitivity(self):
        c = self.result["candidate"]
        self.assertEqual(c["baseline"]["debt_share"], 0)
        self.assertAlmostEqual(c["policy"]["debt_share"], 0.112502, places=5)
        self.assertAlmostEqual(c["baseline"]["interest"], 0.0241993, places=6)
        self.assertAlmostEqual(c["policy"]["interest"], 0.0260090, places=6)
        self.assertLess(c["policy"]["p10"], 0)
        self.assertGreater(c["baseline"]["p10"], 0)
        self.assertLess(c["comparison"]["delta_capital"], 0)
        self.assertGreater(c["comparison"]["delta_interest"], 0)
        for key in ("baseline", "policy"):
            fine = self.result["checks"][key]["approximation"]
            rough = self.coarse["checks"][key]["approximation"]
            self.assertLess(fine["mean_euler_error"], rough["mean_euler_error"])
            self.assertLess(fine["max_euler_error"], 0.012)
            self.assertLess(fine["bellman_error_bound_on_grid"], 1e-10)
            self.assertEqual(fine["top_mass"], 0)
            self.assertIsNone(fine["grid_warning"])
        raw = example(72)
        raw["grid"]["asset_max"] = 12
        truncated = aiyagari.solve(aiyagari.parse(raw))
        self.assertGreater(truncated["checks"]["policy"]["approximation"]["top_mass"], 0.1)
        self.assertTrue(truncated["checks"]["policy"]["approximation"]["grid_warning"])

    def test_stationary_solver_against_forward_iteration_from_zero_wealth(self):
        case = self.coarse["candidate"]["policy"]
        grid = case["grid"]
        masses = [[0.0] * len(grid) for _ in range(2)]
        masses[0][grid.index(0)] = 1.0
        for _ in range(1200):
            masses = advance(case, self.small.transition, masses)
        for expected, actual in zip(case["distribution"], masses, strict=True):
            self.assertLess(
                math.fsum(abs(x - y) for x, y in zip(expected, actual, strict=True)), 1e-9
            )

    def test_unvisited_state_cannot_hide_a_profitable_deviation(self):
        bad = deepcopy(self.coarse["candidate"])
        p = bad["policy"]
        self.assertEqual(p["distribution"][1][-1], 0)
        original = p["savings"][1][-1]
        p["savings"][1][-1] = 0
        p["household_consumption"][1][-1] += original
        checks = aiyagari.verify(self.small, bad)
        self.assertFalse(checks["valid"])
        gaps = checks["policy"]["residuals"]
        self.assertLess(gaps["budget"], 1e-10)
        self.assertLess(gaps["stationarity"], 1e-10)
        self.assertGreater(gaps["profitable_deviation"], 0.01)

    def test_independent_checker_and_probability_mass_moved_at_fixed_total(self):
        saved = decode_json(encode_json(self.coarse["candidate"]).encode())
        with (
            patch.object(aiyagari, "_clear", side_effect=AssertionError),
            patch.object(aiyagari, "_improve", side_effect=AssertionError),
            patch.object(aiyagari, "_eliminate", side_effect=AssertionError),
            patch.object(aiyagari, "_prices", side_effect=AssertionError),
            patch.object(aiyagari, "_chain", side_effect=AssertionError),
        ):
            self.assertTrue(aiyagari.verify(self.small, saved)["valid"])
            mass = saved["baseline"]["distribution"][0]
            mass[0] -= Decimal("0.001")
            mass[1] += Decimal("0.001")
            checks = aiyagari.verify(self.small, saved)
            gaps = checks["baseline"]["residuals"]
            self.assertFalse(checks["valid"])
            self.assertLess(gaps["mass"], 1e-12)
            self.assertGreater(gaps["stationarity"], 1e-5)
            self.assertGreater(gaps["capital_market"], 1e-6)

    def test_value_prices_quantiles_and_comparisons_are_checked(self):
        for key in (
            "wage",
            "interest",
            "assets",
            "capital",
            "output",
            "debt_share",
            "p50",
            "values",
            "delta_p10",
        ):
            with self.subTest(key=key):
                bad = deepcopy(self.coarse["candidate"])
                if key == "values":
                    bad["policy"][key][1][0] += 0.3
                elif key == "delta_p10":
                    bad["comparison"][key] += 0.3
                else:
                    bad["policy"][key] += 0.001
                self.assertFalse(aiyagari.verify(self.small, bad)["valid"])
        for key, value in (
            ("savings", -2),
            ("distribution", -1e-16),
            ("household_consumption", 0),
            ("values", True),
        ):
            bad = deepcopy(self.coarse["candidate"])
            bad["policy"][key][0][0] = value
            with self.subTest(key=key), self.assertRaises(SpecError) as error:
                aiyagari.verify(self.small, bad)
            self.assertIn(key, error.exception.path)

    def test_identical_limits_and_non_normalized_efficiencies(self):
        raw = example()
        raw["income"]["transition"] = [["4/5", "1/5"], ["1/10", "9/10"]]
        raw["parameters"]["borrowing_limit"] = 0
        m = aiyagari.parse(raw)
        c = aiyagari.solve(m)["candidate"]
        self.assertEqual(c["baseline"], c["policy"])
        self.assertTrue(all(value == 0 for value in c["comparison"].values()))
        self.assertAlmostEqual(m.labor, 7 / 6, places=12)
        self.assertAlmostEqual(sum(c["policy"]["distribution"][0]), 1 / 3, places=12)

    def test_feasible_bracket_and_transient_states(self):
        raw = example()
        raw["parameters"]["borrowing_limit"] = 15
        result = aiyagari.solve(aiyagari.parse(raw))
        self.assertTrue(result["checks"]["valid"])
        masses = aiyagari._stationary([{1: 1.0}, {1: 0.75, 2: 0.25}, {1: 0.5, 2: 0.5}])
        self.assertEqual(masses, [0.0, 2 / 3, 1 / 3])
        with self.assertRaises(SpecError) as error:
            aiyagari._stationary([{0: 1.0}, {1: 1.0}])
        self.assertEqual(error.exception.code, "multiple_stationary_classes")

    def test_invalid_parameters_transitions_and_grid(self):
        for group, key, value in (
            ("parameters", "beta", 1),
            ("parameters", "alpha", 0),
            ("parameters", "depreciation", -1),
            ("parameters", "borrowing_limit", -1),
            ("income", "efficiency", [1, 1]),
            ("income", "transition", [[0.1, 0.9], [0.1, 0.8]]),
            ("income", "transition", [[1, 0], [0, 1]]),
            ("grid", "intervals", True),
            ("grid", "intervals", 361),
            ("grid", "asset_max", 0),
        ):
            with self.subTest(group=group, key=key), self.assertRaises(SpecError) as error:
                raw = example()
                raw[group][key] = value
                aiyagari.parse(raw)
            self.assertTrue(error.exception.path.startswith(f"model.{group}.{key}"))
        raw = example()
        raw["grid"]["asset_max"] = 2
        with self.assertRaises(SpecError) as error:
            aiyagari.solve(aiyagari.parse(raw))
        self.assertEqual(error.exception.code, "small_grid")
