import json
import math
import unittest
from decimal import Decimal

from econspec.algorithm import solve_algorithm
from econspec.data_compute import Parameters
from econspec.model import SpecError


class AlgorithmTests(unittest.TestCase):
    chart = Parameters(chi_s=0.5, chi_c=0.5)

    def test_symmetric_limit_reduces_to_the_market(self):
        from econspec.data_compute import solve

        for p in (Parameters(), Parameters(N=2.1, theta=0.3, eta2=0.41, phi=0)):
            market = solve(p, "market")
            for regime in ("open", "closed"):
                x = solve_algorithm(p, regime, 1, A=1, variant="foc")
                for key in ("L_s", "kappa", "d", "K_c", "delta_N", "log_c", "W"):
                    self.assertAlmostEqual(x[key], market[key], places=11)
                self.assertAlmostEqual(x["kappa_cn"] / x["kappa_co"], x["delta_N"] / p.N)

    def test_open_source_changes_output_but_not_allocation_as_q_varies(self):
        p = Parameters(eta2=0.47, N=2, gamma=3, chi_s=0.15)
        low = solve_algorithm(p, "open", Decimal("1.1"), A=1.7)
        high = solve_algorithm(p, "open", 4, A=1.7)
        for key in ("d", "K_c", "kappa", "kappa_cn", "delta_N"):
            self.assertEqual(low[key], high[key])
        self.assertAlmostEqual(high["W"] - low["W"], (1 - p.eta1) * math.log(4 / 1.1))
        self.assertAlmostEqual(
            low["delta_N"], 1.7 * p.N**p.theta * low["d"] ** p.eta2 * low["K_c2"] ** (1 - p.eta2)
        )
        self.assertAlmostEqual(low["d"] * p.chi_s + low["K_c"] * p.chi_c, 1)
        self.assertAlmostEqual(
            low["profit"], low["c"] * low["delta_N"] / (p.N + low["delta_N"]) / p.gamma
        )

    def test_closed_source_ces_and_equal_marginal_revenues(self):
        p = Parameters(N=1.3, eta1=0.42, eta2=0.81, chi_c=0.7, gamma=3.1)
        q = 2.7
        x = solve_algorithm(p, "closed", q, variant="foc")
        d, K, m = x["d"], x["K_c"], x["delta_N"]
        ko, kn, k = x["kappa_co"], x["kappa_cn"], x["kappa"]
        self.assertAlmostEqual(ko + kn + k, 1)
        self.assertAlmostEqual(m, p.N**p.theta * d**p.eta2 * (k * K) ** (1 - p.eta2))
        yo = d**p.eta1 * (ko * K / p.N) ** (1 - p.eta1)
        yn = d**p.eta1 * (q * kn * K / m) ** (1 - p.eta1)
        a, b = 1 / p.gamma, 1 - 1 / p.gamma
        c = (p.N * yo**b + m * yn**b) ** (1 / b)
        self.assertAlmostEqual(x["c"], c)
        self.assertAlmostEqual(x["W"], math.log(c) - 0.5 * p.phi * d**2)
        old = p.N * yo * (c / yo) ** a
        new = m * yn * (c / yn) ** a
        self.assertAlmostEqual(x["profit"], a * new)
        self.assertAlmostEqual(old / ko, new / kn)
        price = a * new * (1 - p.eta2) / (k * K)
        self.assertAlmostEqual(price, b * old * (1 - p.eta1) / (ko * K))
        data_receipts = (b * (old + new) * p.eta1 + a * new * p.eta2) / d
        self.assertAlmostEqual(data_receipts, c * p.phi * d + price * p.chi_s / p.chi_c)
        self.assertLess(x["foc_residual"], 1e-12)

    def test_printed_closed_equations_and_figure_reading_are_distinct(self):
        p = self.chart
        q = 4
        a, b = 1 / p.gamma, 1 - 1 / p.gamma
        orig = solve_algorithm(p, "closed", q)
        plot = solve_algorithm(p, "closed", q, variant="figure")
        for x, factor in ((orig, q ** (b * (1 - p.eta1))), (plot, q**b * (1 - p.eta1))):
            s = x["L_s"]
            r = x["kappa_cn"] / (1 - x["kappa"])
            self.assertAlmostEqual(
                (b * p.eta1 + a * p.eta2 * r) / s,
                (b * (1 - p.eta1) + a * p.eta2 * r) / (1 - s) + p.phi * s / p.chi_s**2,
            )
            self.assertAlmostEqual(x["kappa_co"] / x["kappa_cn"], p.N / (x["delta_N"] * factor))
            self.assertAlmostEqual(
                x["kappa"] / x["kappa_cn"], a * (1 - p.eta2) / (b * (1 - p.eta1))
            )
            self.assertLess(x["residual"], 1e-12)
            self.assertGreater(x["foc_residual"], 0.1)
        self.assertLess(orig["printed_residual"], 1e-12)
        self.assertGreater(plot["printed_residual"], 0.3)
        self.assertAlmostEqual(orig["kappa"], 0.230865, places=6)
        self.assertAlmostEqual(plot["kappa"], 0.169849, places=6)

    def test_figure_10_reconstruction_preserves_welfare_discrepancy(self):
        # Approximate visual readings at both ends of the chart. No welfare shift.
        for q, k, d, w, m, kn, w_open in (
            (1.1, 0.084, 1.105, 0.393, 0.432, 0.126, 0.979),
            (4.0, 0.170, 1.094, 0.657, 0.551, 0.255, 1.429),
        ):
            closed = solve_algorithm(self.chart, "closed", q, variant="figure")
            opened = solve_algorithm(self.chart, "open", q, A=2, variant="figure")
            targets = {"kappa": k, "d": d, "K_c": 2 - d, "W": w, "delta_N": m, "kappa_cn": kn}
            for key, target in targets.items():
                self.assertAlmostEqual(closed[key], target, delta=0.003)
            self.assertAlmostEqual(opened["d"], 1.163, delta=0.001)
            self.assertAlmostEqual(opened["delta_N"], 1.319, delta=0.001)
            self.assertAlmostEqual(opened["W"] - w_open, 0.020, delta=0.004)
            self.assertGreater(opened["profit"], closed["profit"])
            json.dumps([opened, closed], allow_nan=False)

    def test_invalid_and_out_of_range_inputs(self):
        for q in (None, -1, 0.9, True, float("nan"), float("inf")):
            with self.subTest(q=q), self.assertRaises(SpecError):
                solve_algorithm(Parameters(), "open", q)
        for kwargs in ({"A": 0.8}, {"variant": "fitted"}, {"A": False}):
            with self.assertRaises(SpecError):
                solve_algorithm(Parameters(), "closed", 2, **kwargs)
        with self.assertRaises(SpecError):
            solve_algorithm(Parameters(), "market", 2)
        with self.assertRaises(SpecError) as exc:
            solve_algorithm(Parameters(gamma=1.00001), "open", 4)
        self.assertEqual(exc.exception.code, "numeric_range")
