"""Uniform PAYG sign bounds checked against the two private budgets."""

import json
import unittest
from decimal import ROUND_CEILING, Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, olg, pension_interval
from econspec.pension_interval import enclose

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/generations.json"
LO, HI = Fraction(1, 6), Fraction(1, 3)


def model(**parameters):
    raw = json.loads(EXAMPLE.read_bytes())
    raw["parameters"].update({"baseline_tax": "1/10", "payroll_tax": "3/20", **parameters})
    return raw


def _decimal(v):
    q = Fraction(v)
    return Decimal(q.numerator) / Decimal(q.denominator)


def control(spec, alpha):
    """Bracket household savings in levels at market-clearing retirement prices.

    This uses budgets, first derivatives and consumption, with no transformed
    welfare or implicit derivative formulas from the interval evaluator.
    """
    with localcontext() as ctx:
        ctx.prec = 60
        p = {k: _decimal(v) for k, v in spec["parameters"].items()}
        A, beta = p["productivity"], p["beta"]
        a = _decimal(alpha)
        keep, G = 1 - p["depreciation"], 1 + p["population_growth"]
        w0 = (1 - a) * A * p["initial_capital"] ** a

        def utility(tax):
            income = (1 - tax) * w0
            lo, hi = Decimal(0), income
            for _ in range(135):
                saving = (lo + hi) / 2
                capital = saving / G
                output = A * capital**a
                gross = keep + a * output / capital
                young = income - saving
                old = gross * saving + G * tax * (1 - a) * output
                if old > beta * gross * young:
                    hi = saving
                else:
                    lo = saving
            return (young.ln() + beta * old.ln()) / (1 + beta), capital

        ub, xb = utility(p["baseline_tax"])
        up, xp = utility(p["payroll_tax"])
        return {"log": up - ub, "cev": (up - ub).exp() - 1, "baseline": xb, "policy": xp}


class PensionIntervalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = model()
        with patch.object(olg, "solve", side_effect=AssertionError):
            cls.cover = enclose(cls.spec, LO, HI)

    def encloses(self, interval, value):
        low, high = map(Decimal, interval)
        self.assertLessEqual(low, value)
        self.assertGreaterEqual(high, value)

    def test_coverage_signs_unresolved_band_and_archive_size(self):
        result = self.cover
        self.assertEqual(result["scope"], "birth_zero_alpha")
        self.assertFalse(result["uniqueness_proved"])
        self.assertFalse(result["lean_checked"])
        self.assertTrue(result["coverage"])
        self.assertEqual(result["status"], "partial")
        self.assertEqual(sum(result["counts"].values()), len(result["leaves"]))
        self.assertLess(len(json.dumps(result)), 400 * 1024)
        self.assertEqual(len(result["unresolved_intervals"]), 1)
        band = result["unresolved_intervals"][0]
        left, right = Fraction(band["lower"]), Fraction(band["upper"])
        self.assertTrue(Fraction("0.263902") < left < right < Fraction("0.263904"))
        self.assertLess(right - left, Fraction(1, 10**8))
        self.assertEqual(Fraction(result["certified_fraction"]), 1 - (right - left) / (HI - LO))
        cursor = LO
        for row in result["leaves"]:
            lower, upper = Fraction(row["lower"]), Fraction(row["upper"])
            self.assertEqual(lower, cursor)
            self.assertLess(lower, upper)
            cursor = upper
            lo, hi = map(Decimal, row["consumption_equivalent"])
            if upper <= left:
                self.assertEqual(row["sign"], "positive")
                self.assertGreater(lo, 0)
            elif lower >= right:
                self.assertEqual(row["sign"], "negative")
                self.assertLess(hi, 0)
            else:
                self.assertEqual(row["sign"], "unresolved")
                self.assertTrue(lo <= 0 <= hi)
        self.assertEqual(cursor, HI)

    def test_boundary_and_midpoint_recomputation_from_original_budgets(self):
        points = {}
        for leaf in self.cover["leaves"]:
            lo, hi = Fraction(leaf["lower"]), Fraction(leaf["upper"])
            mid = (lo + hi) / 2
            for x in (lo, mid, hi):
                if x not in points:
                    points[x] = control(self.spec, x)
                computed = points[x]
                self.encloses(leaf["consumption_equivalent"], computed["cev"])
                for case in ("policy", "baseline"):
                    self.encloses(leaf["capital"][case], computed[case])
                if x == mid:
                    self.encloses(leaf["log_ratio_at_midpoint"], computed["log"])

    def test_independent_slopes_for_partial_and_full_depreciation(self):
        mid, radius = Fraction(1, 4), Fraction(1, 10**5)
        for changes in (
            {},
            {"beta": "2/3", "depreciation": 1, "baseline_tax": 0, "initial_capital": "1/10"},
            {"beta": 3, "depreciation": 0, "population_growth": "-1/4", "payroll_tax": 0},
            {"beta": "7/5", "productivity": "1/9", "payroll_tax": "8/9"},
        ):
            spec = model(**changes)
            leaf = enclose(spec, mid - radius, mid + radius, max_leaves=1)["leaves"][0]
            checks = [control(spec, x) for x in (mid - radius, mid, mid + radius)]
            for case in checks:
                self.encloses(leaf["consumption_equivalent"], case["cev"])
            slope = (checks[2]["log"] - checks[0]["log"]) / _decimal(2 * radius)
            self.encloses(leaf["log_ratio_derivative"], slope)

    def test_zero_and_reversed_reform(self):
        equal = enclose(model(payroll_tax="0.1"), LO, HI)
        self.assertEqual(equal["status"], "complete")
        self.assertEqual(equal["leaves"][0]["consumption_equivalent"], ["0", "0"])
        self.assertEqual(equal["counts"]["zero"], 1)
        rev = model(baseline_tax="3/20", payroll_tax="1/10")
        for lo, hi, sign in (
            ("0.17", "0.20", "negative"),
            ("0.30", "0.32", "positive"),
        ):
            result = enclose(rev, Fraction(lo), Fraction(hi))
            self.assertEqual(result["status"], "complete")
            self.assertEqual(result["counts"][sign], len(result["leaves"]))
            self.assertEqual(result["certified_fraction"], "1")

    def test_budget_exhaustion_and_arithmetic_failure_are_visible(self):
        few = enclose(self.spec, LO, HI, max_leaves=3)
        self.assertEqual(len(few["leaves"]), 3)
        self.assertTrue(few["unresolved_intervals"])
        with patch.object(pension_interval, "_exp", side_effect=ArithmeticError):
            bad = enclose(self.spec, LO, HI, max_leaves=2)
        self.assertEqual(bad["counts"]["unresolved"], 2)
        self.assertEqual(bad["unresolved_intervals"], [{"lower": "1/6", "upper": "1/3"}])
        self.assertEqual(bad["certified_fraction"], "0")
        self.assertTrue(all(row["reason"] == "arithmetic" for row in bad["leaves"]))

    def test_explicit_context_and_invalid_inputs(self):
        expected = enclose(self.spec, LO, HI, max_leaves=2)
        with localcontext() as ctx:
            ctx.prec, ctx.Emin, ctx.Emax = 2, -4, 4
            ctx.rounding = ROUND_CEILING
            ctx.capitals = 0
            for signal in ctx.traps:
                ctx.traps[signal] = True
            self.assertEqual(expected, enclose(self.spec, LO, HI, max_leaves=2))
        for lo, hi in ((0, HI), (LO, 1), (HI, LO), (LO, LO), (None, HI)):
            with self.assertRaises(SpecError):
                enclose(self.spec, lo, hi)
        for limit in (0, False, 257, "7"):
            with self.assertRaises(SpecError):
                enclose(self.spec, LO, HI, max_leaves=limit)
