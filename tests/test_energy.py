"""Section IV(9) — resource accounting, optimization and limiting cases."""

import json
import math
import unittest
from decimal import Decimal
from itertools import product

from econspec.data_compute import METRICS, PRICES, Parameters, solve
from econspec.energy import solve_energy
from econspec.model import SpecError


class EnergyTests(unittest.TestCase):
    def test_slack_and_zero_intensity_recover_market(self):
        p = Parameters()
        market = solve(p, "market")
        for cap, rate in [(6, 1), (0.1, 0)]:
            row = solve_energy(p, E=cap, epsilon=rate)
            self.assertEqual(row["status"], "slack")
            self.assertEqual(row["p_e"], 0)
            self.assertGreater(row["energy_slack"], 0)
            self.assertTrue(row["full_energy_feasible"])
            for key in (*METRICS, *PRICES):
                self.assertAlmostEqual(market[key], row[key], places=12)

    def test_energy_units_and_budget(self):
        p = Parameters()
        row = solve_energy(p, E=Decimal("2.5"), epsilon=1)
        scaled = solve_energy(p, E=5, epsilon=2)
        self.assertEqual(row["status"], "binding")
        self.assertAlmostEqual(row["p_e"], 0.63884281)
        self.assertAlmostEqual(row["W"], 0.92244761)
        self.assertAlmostEqual(row["energy_use"], 2.5)
        self.assertAlmostEqual(row["p_e"], 2 * scaled["p_e"])
        self.assertEqual(row["extra_transfer"], 0)
        self.assertAlmostEqual(row["budget_gap_before_transfer"], 0)
        self.assertTrue(row["full_energy_feasible"])
        for key in (*METRICS, *PRICES, "energy_rent"):
            self.assertAlmostEqual(row[key], scaled[key], places=12)

    def test_printed_rule_additional_payment_is_visible(self):
        row = solve_energy(Parameters(), E="5/2", epsilon=1, variant="printed")
        n, y = row["delta_N"], row["Y_v"]
        self.assertAlmostEqual(2.5, n + y)
        self.assertAlmostEqual(row["energy_all"], n + (1 + n) * y)
        self.assertFalse(row["full_energy_feasible"])
        self.assertAlmostEqual(row["extra_transfer"], row["p_e"] * n * y)
        self.assertAlmostEqual(row["extra_transfer"], row["budget_gap_before_transfer"])
        self.assertAlmostEqual(row["extra_transfer"], 0.84002821)
        self.assertGreater(row["common_data_price_gap"], 0.09)
        # At a larger cap the two physical accounts still differ at a zero price.
        row = solve_energy(Parameters(), E=4, epsilon=1, variant="printed")
        self.assertEqual(row["p_e"], 0)
        self.assertFalse(row["full_energy_feasible"])

    def test_individual_deviations_and_market_clearing(self):
        p = Parameters(
            eta1=0.47, eta2=0.62, chi_c=0.23, chi_s=0.19, N=1.4, theta=0.7, gamma=2.2, phi=0.08
        )
        for variant in ("all", "printed"):
            slack = solve_energy(p, E=100, epsilon=0.7, variant=variant)
            cap = slack["energy_use"] * 0.93
            row = solve_energy(p, E=cap, epsilon=0.7, variant=variant)
            json.dumps(row, allow_nan=False)
            self.assertLess(row["residual"], 1e-12)
            self.assertEqual(row["status"], "binding")
            d, c, n, y, pi = (row[key] for key in ("d", "c", "delta_N", "Y_v", "pi"))
            t, pc = row["p_e"] * 0.7, row["p_Kc"]
            M = p.N + n
            count = M if variant == "all" else p.N
            self.assertAlmostEqual(cap, 0.7 * (n + count * y))
            self.assertAlmostEqual(row["w"] + p.N * pi + row["p_d"] * d + t * (n + M * y), c)
            self.assertAlmostEqual(row["W"], math.log(c) - p.phi * d * d / 2)
            # Evaluate both objectives in levels, including off-equilibrium
            # prices on each variety's downward-sloping CES demand curve.
            for dx, kx in product((0.85, 1, 1.12), repeat=2):
                D, K1, K2 = dx * d, kx * row["K_c1"] / M, kx * row["K_c2"]
                Y = D**p.eta1 * K1 ** (1 - p.eta1)
                price = (c / Y) ** (1 / p.gamma)
                prod = (price - t) * Y - row["p_D1"] * D - pc * K1
                entry = (
                    (pi - t) * p.N**p.theta * D**p.eta2 * K2 ** (1 - p.eta2)
                    - row["p_D2"] * D
                    - pc * K2
                )
                self.assertLessEqual(prod, pi + 1e-12)
                self.assertLessEqual(entry, 1e-12)
                if dx == kx == 1:
                    self.assertAlmostEqual(prod, pi)
                    self.assertAlmostEqual(entry, 0)

    def test_no_entry_and_zero_margin_cases(self):
        row = solve_energy(Parameters(), E=1, epsilon=1)
        self.assertEqual(row["status"], "no_entry")
        self.assertEqual(row["delta_N"], 0)
        self.assertEqual(row["kappa"], 0)
        self.assertLess(row["pi"], row["p_e"])
        self.assertAlmostEqual(row["Y_v"], 1)
        row = solve_energy(Parameters(phi=0), E=4, epsilon=1)
        self.assertTrue(row["zero_factor_prices"])
        self.assertEqual(row["w"], 0)
        self.assertAlmostEqual(row["pi"], row["p_e"])
        self.assertAlmostEqual(row["delta_N"], 1)
        self.assertAlmostEqual(row["Y_v"], 1.5)
        self.assertLess(row["residual"], 1e-12)

    def test_input_contract(self):
        for value in (True, 0, -1, math.nan, None, math.inf):
            with self.assertRaises(SpecError):
                solve_energy(Parameters(), E=value, epsilon=1)
        with self.assertRaises(SpecError):
            solve_energy(Parameters(), E=1, epsilon=-1)
        with self.assertRaises(SpecError):
            solve_energy(Parameters(), E=1, epsilon=1, variant="other")
