"""Counterfactual accounting and a second solver in labor coordinates."""

import itertools
import json
import math
import unittest
from decimal import Decimal, localcontext
from unittest.mock import patch

from econspec import data_compute as dc
from econspec import policy
from econspec.jsonio import decode_json
from econspec.model import SpecError


def reference(p, rate):
    """Independent 60-digit Newton iteration on storage s and innovation labor j."""
    with localcontext() as ctx:
        ctx.prec = 60
        e, f, cs, cc, g, N, t, phi = (
            Decimal(str(getattr(p, k)))
            for k in ("eta1", "eta2", "chi_s", "chi_c", "gamma", "N", "theta", "phi")
        )
        q = 1 - Decimal(str(rate))
        b, h = 1 - 1 / g, 1 - f
        B, H = b * (1 - e), phi / cs**2

        def equations(s, j):
            u = 1 - s - j
            entry = N**t * (s / cs) ** f * (j / cc) ** h
            r = entry / (N + entry)
            storage = (b * e + f * r / g) / s - B / u - H * s
            innovation = h * r / (g * j) - q * B / u
            return storage, innovation, r, entry, max(abs(storage), abs(innovation))

        s, j = Decimal("0.3"), Decimal("0.2")
        for _ in range(100):
            u = 1 - s - j
            x, y, r, entry, residual = equations(s, j)
            if residual < Decimal("1e-44"):
                break
            v = r * (1 - r) / g
            ss = (f**2 * v - b * e - f * r / g) / s**2 - B / u**2 - H
            sj = f * h * v / (s * j) - B / u**2
            js = f * h * v / (s * j) - q * B / u**2
            jj = (h**2 * v - h * r / g) / j**2 - q * B / u**2
            determinant = ss * jj - sj * js
            ds = (sj * y - jj * x) / determinant
            dj = (js * x - ss * y) / determinant
            step = Decimal(1)
            for _ in range(80):
                a, b1 = s + step * ds, j + step * dj
                if min(a, b1) > 0 and a + b1 < 1 and equations(a, b1)[-1] < residual:
                    s, j = a, b1
                    break
                step /= 2
            else:
                raise ArithmeticError("Decimal line search failed")
        else:
            raise ArithmeticError("Decimal reference failed to converge")
        M = N + entry
        d, K1, K2 = s / cs, u / cc, j / cc
        per_line = d**e * (K1 / M) ** (1 - e)
        c = (M * per_line**b) ** (1 / b)
        w = c * ((b * e + r * f / g) / s - H * s)
        tax = w * j * (1 - q)
        return {
            "d": d,
            "K_c1": K1,
            "K_c2": K2,
            "delta_N": entry,
            "c": c,
            "W": c.ln() - phi * d**2 / 2,
            "w": w,
            "tax": tax,
            "household_profit": c + tax - w - c * phi * d**2,
        }


class PolicyTests(unittest.TestCase):
    def test_zero_policy_recovers_the_market(self):
        for p in (dc.Parameters(), dc.Parameters(phi=0, eta1=0.7), dc.Parameters(N=5, gamma=4)):
            baseline = dc.solve(p, "market")
            row = policy.solve(p, 0)
            for key in (*dc.QUANTITIES, *dc.PRICES):
                self.assertAlmostEqual(row[key], baseline[key], delta=1e-12)
            self.assertEqual(row["tax"], 0)
            self.assertEqual(row["subsidy"], 0)
            self.assertEqual(row["p_Kc1"], row["p_Kc2"])
            self.assertTrue(policy.verify(p, 0, row)["valid"])

    def test_decimal_audit_at_positive_subsidies(self):
        for overrides, rate in [
            ({}, 0.25),
            ({}, 0.65),
            ({"eta1": 0.2, "eta2": 0.8}, 0.25),
            ({"phi": 0, "N": 2, "chi_c": 0.4}, 0.4),
            ({"gamma": 4, "theta": 0, "chi_s": 0.5}, 0.75),
        ]:
            with self.subTest(overrides=overrides, rate=rate):
                p = dc.Parameters(**overrides)
                row = policy.solve(p, rate)
                for k, expected in reference(p, rate).items():
                    self.assertAlmostEqual(row[k], float(expected), delta=1e-12, msg=k)

    def test_fiscal_settlement_and_profit_ownership(self):
        p = dc.Parameters(N=3)
        z = policy.solve(p, "1/4")
        self.assertEqual(z["production_subsidy"], 0)
        self.assertEqual(z["p_Kc1"], z["p_Kc"])
        self.assertAlmostEqual(z["p_Kc2"], 0.75 * z["p_Kc"])
        self.assertEqual(z["government_balance"], 0)
        self.assertEqual(z["tax"], z["subsidy"])
        self.assertAlmostEqual(z["tax"], 0.25 * z["p_Kc"] * z["K_c2"])
        self.assertAlmostEqual(z["entrant_payment"] + z["tax"], z["compute_bill"])
        self.assertAlmostEqual(z["entry_cost"], z["delta_N"] * z["pi"])
        self.assertAlmostEqual(z["gross_profit"] - z["entry_cost"], p.N * z["pi"])
        self.assertAlmostEqual(
            z["c"] + z["tax"], z["w"] + z["household_profit"] + z["p_d"] * z["d"]
        )
        self.assertAlmostEqual(z["W"], math.log(z["c"]) - p.phi * z["d"] ** 2 / 2)
        compiled = policy.compile_policy(p, "1/4")
        self.assertEqual(compiled["weights"]["q"], 0.75)
        self.assertIn("government", compiled["equations"])
        self.assertIn("innovation", compiled["equations"])
        self.assertIn("ownership", compiled["assumptions"])
        json.dumps(compiled, allow_nan=False)

    def test_verification_uses_no_solver_and_rechecks_every_field(self):
        p = dc.Parameters()
        z = policy.solve(p, 0.25)
        self.assertEqual(set(z), {*policy.CANDIDATE_FIELDS, "residual"})
        decoded = decode_json(json.dumps(z).encode())
        with patch.object(dc, "logit_root", side_effect=AssertionError("No roots allowed")):
            self.assertTrue(policy.verify(p, 0.25, {**decoded, "residual": 100.0})["valid"])
            for key in policy.CANDIDATE_FIELDS:
                with self.subTest(key=key):
                    altered = {**z, key: z[key] * 1.01 if z[key] else 0.01, "residual": 0.0}
                    self.assertFalse(policy.verify(p, 0.25, altered)["valid"])
            for change, residual in [
                ({"household_profit": z["gross_profit"]}, "profit_ownership"),
                ({"p_Kc2": z["p_Kc"]}, "innovation_price"),
                ({"p_Kc1": z["p_Kc2"]}, "production_price"),
                ({"production_subsidy": 1e-15}, "production_subsidy"),
                ({"tax": 0.0}, "government_budget"),
            ]:
                checks = policy.verify(p, 0.25, {**z, **change})
                self.assertGreater(abs(checks["residuals"][residual]), dc.TOL)
            self.assertFalse(policy.verify(p, 0.2, z)["valid"])

    def test_welfare_and_data_improvement_have_distinct_signs(self):
        for p, closer in [(dc.Parameters(), False), (dc.Parameters(eta1=0.2, eta2=0.8), True)]:
            market = policy.solve(p, 0)
            subsidy = policy.solve(p, 0.25)
            planner = dc.solve(p, "planner")
            self.assertGreater(subsidy["W"], market["W"])
            self.assertLess(subsidy["W"], planner["W"])
            self.assertEqual(
                abs(subsidy["d"] - planner["d"]) < abs(market["d"] - planner["d"]), closer
            )
        p = dc.Parameters()
        base = policy.solve(p, 0)["W"]
        self.assertGreater(policy.solve(p, 0.6)["W"], base)
        self.assertLess(policy.solve(p, 0.61)["W"], base)
        crossing = dc.bisect_zero(lambda t: policy.solve(p, t)["W"] - base, 0.6, 0.61)
        self.assertAlmostEqual(crossing, 0.60088769118, delta=1e-10)

    def test_interior_market_and_local_sharing_derivative(self):
        for e, f, phi in itertools.product((0.1, 0.65, 0.9), (0.2, 0.65, 0.9), (0, 0.1, 1)):
            p = dc.Parameters(eta1=e, eta2=f, phi=phi)
            previous = 0
            for rate in (0, 0.2, 0.6, 0.9, 0.99):
                z = policy.solve(p, rate)
                self.assertGreater(z["K_c2"], previous)
                previous = z["K_c2"]
                self.assertLess(z["residual"], dc.TOL)
                r = z["delta_N"] / (p.N + z["delta_N"])
                sign = (1 - rate) * f * (1 - r) * p.chi_c * z["K_c1"] - z["L_s"]
                step = policy.solve(p, rate + 1e-7)
                self.assertGreater(sign * (step["d"] - z["d"]), 0)

    def test_invalid_rates_and_candidates(self):
        p = dc.Parameters()
        for rate in (-1e-6, True, 1, 2, float("nan"), "1/0", "x"):
            with self.subTest(rate=rate), self.assertRaises(SpecError) as ctx:
                policy.solve(p, rate)
            self.assertEqual(ctx.exception.path, "rate")
        z = policy.solve(p, 0.25)
        for change in ({"p_Kc2": -1}, {"K_c2": 0}, {"subsidy": math.inf}, {"other": 1}):
            with self.assertRaises(SpecError):
                policy.verify(p, 0.25, {**z, **change})
        del z["tax"]
        with self.assertRaises(SpecError) as ctx:
            policy.verify(p, 0.25, z)
        self.assertEqual(ctx.exception.path, "candidate.tax")
