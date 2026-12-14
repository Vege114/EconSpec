"""Equation, branch, and held-out Table 3 checks for Appendix II."""

import json
import math
import unittest

from econspec.data_compute import METRICS, Parameters, solve
from econspec.model import SpecError
from econspec.resale import audit_row, solve_all

PRINTED_MIXED = {
    "d": 1.5373,
    "K_c": 3.4627,
    "kappa": 0.3932,
    "delta_N": 1.1114,
    "log_c": 1.5234,
    "privacy": -0.1182,
    "W": 1.4052,
}


class ResaleTests(unittest.TestCase):
    def test_four_baseline_candidates(self):
        result = solve_all(Parameters())
        json.dumps(result, allow_nan=False)
        for name, row in result.items():
            with self.subTest(branch=name):
                self.assertTrue(row["available"])
                self.assertLess(row["residual"], 1e-12)
        production = result["production"]
        self.assertEqual(production["kappa"], 0)
        self.assertEqual(production["delta_N"], 0)
        self.assertAlmostEqual(production["W"], 0.6165, places=4)
        self.assertAlmostEqual(production["log_c"], 0.75817681)
        self.assertAlmostEqual(production["entry_ratio"], 1.42292086)
        self.assertFalse(production["price_test_passed"])
        both = result["mixed"]
        self.assertAlmostEqual(both["psi"], 0.37127561)
        self.assertAlmostEqual(both["W"], 1.18707778)
        self.assertTrue(both["price_test_passed"])
        self.assertTrue(both["mixed_identity"]["rounding_compatible"])
        innovation = result["innovation"]
        self.assertAlmostEqual(innovation["W"], 1.4975, places=4)
        self.assertAlmostEqual(innovation["price_margin"], -0.09041996)
        self.assertFalse(innovation["price_test_passed"])
        market = solve(Parameters(), "market")
        for key in METRICS:
            self.assertEqual(result["protected"][key], market[key])
        self.assertIsNone(result["protected"]["psi"])

    def test_independent_technologies_and_unscaled_focs(self):
        # Asymmetric coefficients reveal swapped elasticities and unit costs.
        p = Parameters(
            eta1=0.55, eta2=0.73, chi_s=0.16, chi_c=0.24, N=2, theta=0.7, gamma=2.3, phi=0.08
        )
        results = solve_all(p)
        rho = 1 - 1 / p.gamma
        for branch in ("production", "mixed", "innovation"):
            with self.subTest(branch=branch):
                row = results[branch]
                d, d1, d2, k1, k2 = (row[x] for x in ("d", "D1", "D2", "K_c1", "K_c2"))
                self.assertAlmostEqual(d, d1 + d2)
                self.assertAlmostEqual(p.chi_s * d + p.chi_c * (k1 + k2), 1)
                dn = p.N**p.theta * d2**p.eta2 * k2 ** (1 - p.eta2)
                self.assertAlmostEqual(row["delta_N"], dn)
                varieties = p.N + dn
                y = (d1 + d2) ** p.eta1 * (k1 / varieties) ** (1 - p.eta1)
                c = (varieties * y**rho) ** (1 / rho)
                self.assertAlmostEqual(row["c"], c)
                self.assertAlmostEqual(row["W"], math.log(c) - p.phi * d**2 / 2)
                # Rebuild per-variety profit from (A.1) using actual payments.
                p1 = rho * p.eta1 * c / (d * varieties)
                pc = rho * (1 - p.eta1) * c / k1
                profit = c / varieties - p1 * d1 - pc * k1 / varieties
                wage = pc / p.chi_c
                self.assertAlmostEqual(c, wage + p.N * profit + c * p.phi * d**2)
                p2 = dn * profit * p.eta2 / d2 if d2 else 0
                if k2:
                    self.assertAlmostEqual(pc, dn * profit * (1 - p.eta2) / k2)
                if d1 and d2:
                    self.assertAlmostEqual(p1 * varieties, p2)
                self.assertAlmostEqual(
                    p1 * d1 * varieties + p2 * d2, (wage * p.chi_s + c * p.phi * d) * d
                )

    def test_reported_discrepancy_does_not_depend_on_data_share(self):
        audit = audit_row(Parameters(), "mixed", PRINTED_MIXED)
        self.assertAlmostEqual(audit["psi"], 0.64810009)
        self.assertAlmostEqual(audit["profit_share"], 0.65275904)
        self.assertAlmostEqual(audit["implied_profit_share"], 0.73861702)
        identity = audit["mixed_identity"]
        self.assertFalse(identity["rounding_compatible"])
        self.assertGreater(identity["left_range"][0] - identity["right_range"][1], 0.068)
        other = audit_row(Parameters(), "mixed", dict(PRINTED_MIXED, psi=0.3))
        self.assertEqual(identity, other["mixed_identity"])
        self.assertGreater(abs(other["residuals"]["knowledge"]), 0.1)

    def test_branch_availability_and_price_conditions_are_separate(self):
        for N, branch in ((0.1, "innovation"), (1, "mixed"), (2, "production")):
            rows = solve_all(Parameters(N=N, theta=0))
            self.assertEqual([k for k in rows if rows[k]["price_test_passed"]], [branch])
            self.assertEqual(rows["mixed"]["available"], branch == "mixed")
        rows = solve_all(Parameters(N=100, theta=0, phi=0))
        self.assertFalse(rows["innovation"]["available"])
        self.assertIsNone(rows["innovation"]["W"])
        self.assertAlmostEqual(rows["production"]["L_s"], 0.65)
        json.dumps(rows, allow_nan=False)

    def test_invalid_rows(self):
        for key, value in (("psi", 0), ("W", math.nan), ("kappa", 1), ("delta_N", 0), ("d", -1)):
            with self.assertRaises(SpecError):
                audit_row(Parameters(), "mixed", {**PRINTED_MIXED, key: value})
        with self.assertRaises(SpecError):
            audit_row(Parameters(), "another", PRINTED_MIXED)
