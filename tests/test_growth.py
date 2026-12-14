"""Level checks and a feasible perturbation for the appendix IV proposition."""

import json
import math
import unittest

from econspec.growth import balanced_growth
from econspec.model import SpecError


class GrowthTests(unittest.TestCase):
    def setUp(self):
        # Explicit examples, not parameters from the static economy in table 1.
        self.args = {"n": 0.02, "rho": 0.04, "delta": 0.05, "eta": 0.6, "beta": 0.5}

    def test_published_rates_and_level_constraints(self):
        for alpha, regime, ss, sc, saved in (
            (0.03, "full", 0.105, 147 / 1100, 1),
            (0.4, "partial", 21 / 110, 14 / 110, 3 / 22),
        ):
            with self.subTest(alpha=alpha):
                p = balanced_growth(**self.args, alpha=alpha)
                json.dumps(p, allow_nan=False)
                self.assertEqual(p["regime"], regime)
                self.assertTrue(p["feasible"])
                self.assertTrue(p["kkt_consistent"])
                self.assertAlmostEqual(p["s_s"], ss)
                self.assertAlmostEqual(p["s_c"], sc)
                self.assertAlmostEqual(p["retention"], saved)
                self.assertAlmostEqual(p["growth_rate"], 0.02)
                self.assertLess(p["residual"], 1e-12)
                self.assertAlmostEqual(p["utility"], math.log(p["c"]) / 0.04)
                for t in (0, 1, 50):
                    L = math.exp(0.02 * t)
                    Ks, Kc, D = (L * p[k] for k in ("K_s", "K_c", "D"))
                    Y = (D**0.6 * Kc**0.4) ** 0.5 * L**0.5
                    Is, Ic = ss * Y, sc * Y
                    self.assertAlmostEqual(p["c"] * L + Is + Ic, Y)
                    self.assertAlmostEqual(0.02 * Ks, Is - 0.05 * Ks)
                    self.assertAlmostEqual(0.02 * Kc, Ic - 0.05 * Kc)
                    self.assertAlmostEqual(p["d"], alpha * Y / L)
                    self.assertLessEqual(D, Ks)
                    self.assertLessEqual(0.02 * D, min(0.02 * Ks, p["d"] * L) + 1e-12)

    def test_branch_boundaries(self):
        at_threshold = balanced_growth(**self.args, alpha="3/55")
        self.assertEqual(at_threshold["alpha_threshold"], 3 / 55)
        self.assertEqual(at_threshold["shadow"], 0)
        self.assertTrue(at_threshold["kkt_consistent"])
        at_one = balanced_growth(**self.args, alpha="2/7")
        self.assertEqual(at_one["paper_full_rates"]["s_s"], 1)
        self.assertEqual(at_one["regime"], "partial")
        for key in ("s_s", "s_c", "c", "D", "K_c"):
            self.assertAlmostEqual(at_threshold[key], at_one[key])

    def test_nonpositive_consumption_flagged(self):
        for a in ("102/385", 0.28):
            p = balanced_growth(**self.args, alpha=a)
            self.assertEqual(p["regime"], "full")
            self.assertTrue(0 < p["s_s"] < 1 and 0 < p["s_c"] < 1)
            self.assertLessEqual(p["c"], 0)
            self.assertFalse(p["feasible"])
            self.assertFalse(p["kkt_consistent"])
            self.assertIsNone(p["utility"])
            self.assertEqual(p["kkt_candidate"]["regime"], "partial")
            self.assertTrue(p["kkt_candidate"]["kkt_consistent"])

    def test_full_branch_can_be_dominated_from_the_same_initial_stocks(self):
        p = balanced_growth(**self.args, alpha=0.1)
        self.assertEqual(p["regime"], "full")
        self.assertTrue(p["feasible"])
        self.assertLess(p["shadow"], 0)
        self.assertFalse(p["kkt_consistent"])
        self.assertTrue(p["kkt_candidate"]["kkt_consistent"])
        # Direct feasible path from the *same* initial state. The proof for
        # every t >= 0, beyond the sample below, is in docs/growth.md.
        x0, k = p["K_s"], p["K_c"]
        for t in (0, 1, 5, 25, 100, 500, 1000):
            L = math.exp(0.02 * t)
            D = Ks = x0 * (0.95 * L + 0.05)
            Kc = k * L
            if t == 0:
                self.assertAlmostEqual(D, p["D"])
                self.assertAlmostEqual(Kc, p["K_c"])
            growth = 0.95 * x0 * 0.02 * L
            Y = (D**0.6 * Kc**0.4) ** 0.5 * L**0.5
            self.assertLess(growth, 0.1 * Y)
            Is, Ic = growth + 0.05 * Ks, 0.07 * Kc
            self.assertGreater((Y - Is - Ic) / L, p["c"])

    def test_validation(self):
        params = {**self.args, "alpha": 0.03}
        for key in params:
            with self.assertRaises(SpecError):
                balanced_growth(**{**params, key: -1})
        for key in ("eta", "beta"):
            with self.assertRaises(SpecError):
                balanced_growth(**{**params, key: 1})
        for invalid in (None, 0, True, math.inf):
            with self.assertRaises(SpecError):
                balanced_growth(**self.args, alpha=invalid)
        self.assertTrue(balanced_growth(**{**params, "delta": 0})["feasible"])
