"""Independent checks of the technology and labor margins in appendix VII."""

import json
import math
import unittest
from decimal import Decimal

from econspec.data_compute import Parameters
from econspec.digital import solve_digital
from econspec.model import SpecError


class DigitalTests(unittest.TestCase):
    def setUp(self):
        # Figure-specific assumptions inferred from axes and resource clearing.
        self.p = Parameters(chi_s=0.5, chi_c=0.5)

    def test_technology_and_labor_margins(self):
        p = Parameters(eta1=0.42, eta2=0.58, chi_s=0.6, chi_c=0.27, gamma=3, N=1.4, theta=0.7)
        for regime in ("planner", "market"):
            for u, v in ((0.2, 0.5), (0.65, 0.7), (0.99, 0.95)):
                with self.subTest(regime=regime, beta1=u, beta2=v):
                    q = solve_digital(p, regime, u, beta2=v)
                    json.dumps(q, allow_nan=False)
                    L1, L2, s, Lc = (q[i] for i in ("L_1", "L_2", "L_s", "L_c"))
                    K1, K2, d = q["K_c1"], q["K_c2"], q["d"]
                    self.assertAlmostEqual(L1 + L2 + s + Lc, 1)
                    self.assertAlmostEqual(p.chi_c * (K1 + K2), Lc)
                    self.assertAlmostEqual(p.chi_s * d, s)
                    innovation = (
                        p.N**p.theta * (d**p.eta2 * K2 ** (1 - p.eta2)) ** v * L2 ** (1 - v)
                    )
                    self.assertAlmostEqual(q["delta_N"], innovation)
                    M = p.N + innovation
                    # Construct each variety independently before CES aggregation.
                    y = (d**p.eta1 * (K1 / M) ** (1 - p.eta1)) ** u * (L1 / M) ** (1 - u)
                    rho = (p.gamma - 1) / p.gamma
                    c = (M * y**rho) ** (1 / rho)
                    self.assertAlmostEqual(q["c"], c)
                    self.assertAlmostEqual(q["W"], math.log(c) - p.phi * d**2 / 2)
                    alpha = (
                        1 / p.gamma if regime == "market" else 1 / rho - u * (1 - p.eta1) - (1 - u)
                    )
                    beta = rho if regime == "market" else 1
                    entry = innovation / M * alpha
                    wage = beta * (1 - u) / L1
                    self.assertAlmostEqual(wage, entry * (1 - v) / L2)
                    self.assertAlmostEqual(wage, beta * u * (1 - p.eta1) / (p.chi_c * K1))
                    self.assertAlmostEqual(wage, entry * v * (1 - p.eta2) / (p.chi_c * K2))
                    self.assertAlmostEqual(
                        wage, (beta * u * p.eta1 + entry * v * p.eta2) / s - p.phi * d / p.chi_s
                    )
                    self.assertLess(q["residual"], 1e-12)

    def test_full_digitization_recovers_baseline(self):
        from econspec.data_compute import METRICS, solve

        for p in (Parameters(), Parameters(phi=0, eta1=0.75, N=5)):
            for regime in ("market", "planner"):
                base = solve(p, regime)
                q = solve_digital(p, regime, 1, beta2=1)
                self.assertEqual(q["L_1"] + q["L_2"], 0)
                for metric in METRICS:
                    self.assertAlmostEqual(q[metric], base[metric], places=12)

    def test_plot_and_definition_are_distinct(self):
        # Read at β₁ = 0.4 in the lower right panel. Allow line-width error.
        for regime, graphic, derived in (
            ("planner", -0.6053, -0.6455166),
            ("market", -0.6188, -0.6494757),
        ):
            q = solve_digital(self.p, regime, Decimal("0.4"))
            self.assertAlmostEqual(q["W_chart"], graphic, delta=0.001)
            self.assertAlmostEqual(q["W"], derived, places=6)
            self.assertGreater(q["W_chart"] - q["W"], 0.03)
            # The diagnostic collapses exactly when β₂ = η₂.
            same = solve_digital(self.p, regime, 0.4, beta2=self.p.eta2)
            self.assertEqual(same["W_chart"], same["W"])

    def test_literal_labor_equation(self):
        consistent = solve_digital(self.p, "market", 0.5)
        printed = solve_digital(self.p, "market", "1/2", literal=True)
        self.assertAlmostEqual(consistent["production_wedge"], 0)
        self.assertAlmostEqual(printed["production_wedge"], 0.5 / self.p.gamma)
        self.assertAlmostEqual(consistent["L_1"], 0.5129931, places=6)
        self.assertAlmostEqual(printed["L_1"], 0.6346607, places=6)
        self.assertLess(printed["residual"], 1e-12)

    def test_invalid_values(self):
        for invalid in (None, 0, -1, 1.1, True, math.nan, math.inf):
            with self.assertRaises(SpecError):
                solve_digital(self.p, "planner", invalid)
            with self.assertRaises(SpecError):
                solve_digital(self.p, "market", 0.5, beta2=invalid)
        with self.assertRaises(SpecError):
            solve_digital(self.p, "unknown", 0.5)
        with self.assertRaises(SpecError):
            solve_digital(self.p, "planner", 0.5, literal="false")
