"""Independent household demand, envelope and resource controls for two growth models."""

import math
import unittest
from copy import deepcopy
from fractions import Fraction

from econspec import SpecError, olg, ramsey


def saving_model(path, *, reference=None, **changes):
    parameters = {
        "alpha": "1/5",
        "beta": "4/5",
        "delta": "1/4",
        "sigma": 2,
        "initial_capital": 1,
        "bequest_weight": "20/81",
    }
    return ramsey.parse(
        {
            "kind": ramsey.KIND,
            "parameters": {**parameters, **changes},
            "productivity": path,
            "baseline_productivity": path if reference is None else reference,
        }
    )


def generations(*, periods=5, **changes):
    parameters = {
        "productivity": "5/2",
        "alpha": "1/5",
        "beta": "5/3",
        "depreciation": "1/4",
        "population_growth": "1/4",
        "initial_capital": 1,
        "baseline_tax": 0,
        "payroll_tax": "1/4",
    }
    return olg.parse(
        {
            "kind": olg.KIND,
            "parameters": {**parameters, **changes},
            "periods": periods,
        }
    )


def lifetime_demand(m, path, capital):
    """Solve the household's single present-value budget at competitive prices.

    Terminal capital is bought at T-1. Its *utility* gets weight beta^T b.
    Only productive capital and exogenous inputs enter this control.
    """
    a, beta, sigma, keep = m.alpha, m.beta, m.sigma, 1 - m.delta
    price, wealth = 1.0, 0.0
    prices, demands = [], []
    for t, productivity in enumerate(path):
        k = capital[t]
        y = productivity * k**a
        gross = keep + a * y / k
        if t == 0:
            wealth = gross * m.initial_capital
        else:
            price /= gross
        wealth += price * (1 - a) * y
        prices.append(price)
        demands.append((beta**t / price) ** (1 / sigma))
    prices.append(price)
    demands.append((beta ** len(path) * m.bequest_weight / price) ** (1 / sigma))
    multiplier = wealth / math.fsum(p * d for p, d in zip(prices, demands, strict=True))
    return [multiplier * d for d in demands]


def lifetime_wealth(m, rate, k, x):
    """Present value and retirement return for one new cohort."""
    a, A = float(m.alpha), float(m.productivity)
    G, keep = float(1 + m.population_growth), float(1 - m.depreciation)
    wage = (1 - a) * A * k**a
    return_next = keep + a * A * x ** (a - 1)
    pension_next = G * float(rate) * (1 - a) * A * x**a
    return float(1 - rate) * wage + pension_next / return_next, return_next


class MacroControls(unittest.TestCase):
    def close(self, actual, expected, *, rel=2e-10, floor=0.0):
        self.assertTrue(
            math.isclose(actual, expected, rel_tol=rel, abs_tol=floor),
            f"{actual!r} differs from {expected!r}",
        )

    def test_present_value_reproduces_ramsey_consumption_and_bequest(self):
        path = [0.8, 1.7, 0.35, 2.1, 1.1, 3.0, 1.0]
        for sigma, delta, gift in [(1, 0, 0), (0.7, 0.45, 3.5), (4, 1, 0.01), (2.25, 1, 0)]:
            with self.subTest(sigma=sigma, delta=delta, gift=gift):
                m = saving_model(
                    path,
                    reference=[1] * len(path),
                    sigma=sigma,
                    delta=delta,
                    bequest_weight=gift,
                    initial_capital=2.7,
                )
                result = ramsey.solve(m)
                for name, levels in [
                    ("candidate", m.productivity),
                    ("baseline", m.baseline_productivity),
                ]:
                    row = result[name]
                    expected = lifetime_demand(m, levels, row["capital"])
                    actual = [*row["consumption"], row["capital"][-1]]
                    for observed, demand in zip(actual, expected, strict=True):
                        self.close(observed, demand)

    def test_ramsey_welfare_envelope_for_news_and_terminal_preference(self):
        path = [1.5, 0.8, 3.0, 0.5, 1.4]
        gift = 1.25
        m = saving_model(path, bequest_weight=gift)
        z = ramsey.solve(m)["candidate"]
        h = 1e-5
        for t in range(len(path)):
            with self.subTest(date=t):
                low, high = path.copy(), path.copy()
                low[t] -= h
                high[t] += h
                pair = saving_model(high, reference=low, bequest_weight=gift)
                change = ramsey.solve(pair)["comparison"]["delta_W"] / (2 * h)
                marginal = (
                    m.beta**t * z["consumption"][t] ** (-m.sigma) * z["capital"][t] ** m.alpha
                )
                self.close(change, marginal, rel=2e-7)
        w_high, w_low = (
            ramsey.solve(saving_model(path, bequest_weight=b))["candidate"]["W"]
            for b in (gift + h, gift - h)
        )
        terminal = z["capital"][-1]
        # u(k) = 1 - 1/k for sigma=2, irrespective of how the other dates adjust.
        self.close((w_high - w_low) / (2 * h), m.beta ** len(path) * (1 - 1 / terminal), rel=2e-7)

    def test_same_golden_rule_stock_different_per_worker_resources(self):
        # Prices are common: y=5/2, w=2, R=5/4=G. Stationary in both models.
        for count in (1, 12):
            with self.subTest(periods=count):
                r = ramsey.solve(saving_model([2.5] * count))["candidate"]
                d = olg.solve(generations(periods=count))["candidate"]["baseline"]
                self.close(r["capital"][-1], 1)
                self.close(d["steady"]["capital"], 1)
                for t, row in enumerate(d["path"]):
                    self.close(r["capital"][t], 1)
                    self.close(row["capital"], 1)
                    self.close(row["next_capital"], 1)
                    for key, expected in [("wage", 2), ("gross_return", 1.25), ("output", 2.5)]:
                        self.close(row[key], expected)
                        self.close(r[key][t], expected)
                    self.close(r["consumption"][t], 2.25)
                    self.close(row["young_consumption"], 0.75)
                    self.close(row["old_consumption"], 25 / 16)
                    total = row["young_consumption"] + row["old_consumption"] / 1.25
                    self.close(r["consumption"][t] - total, 0.25)
                    self.close(row["gross_investment"] - r["investment"][t], 0.25)

    def test_unit_change_preserves_prices_and_policy_rankings(self):
        # For alpha=1/5, multiplying capital by 32 and productivity by 16
        # scales physical flows by 32. Gross returns are dimensionless.
        original, enlarged = [], []
        for scale, factor, results in [(1, 1, original), (32, 16, enlarged)]:
            m = saving_model(
                [factor * a for a in [1.5, 0.5, 1.25]],
                reference=[factor] * 3,
                initial_capital=scale,
            )
            results.append(ramsey.solve(m))
            d = generations(initial_capital=scale, productivity=2.5 * factor)
            results.append(olg.solve(d)["candidate"])
        r0, d0 = original
        r1, d1 = enlarged
        for key in ("candidate", "baseline"):
            for field, factor in [("consumption", 32), ("capital", 32), ("gross_return", 1)]:
                for before, after in zip(r0[key][field], r1[key][field], strict=True):
                    self.close(after, factor * before)
        # CRRA with sigma=2 scales a *difference* in welfare by 1/32.
        self.close(r1["comparison"]["delta_W"], r0["comparison"]["delta_W"] / 32)
        for key in ("policy", "baseline"):
            for before, after in zip(d0[key]["path"], d1[key]["path"], strict=True):
                for field in ("young_consumption", "retirement_consumption", "saving"):
                    self.close(after[field], 32 * before[field])
                self.close(after["gross_return"], before["gross_return"])
        for before, after in zip(
            d0["comparison"]["cohorts"], d1["comparison"]["cohorts"], strict=True
        ):
            self.close(after["consumption_equivalent"], before["consumption_equivalent"])

    def test_marginal_pension_effect_switches_at_the_golden_rule(self):
        # With no payroll tax, G*k=beta*w/(1+beta) gives r=1/2 in this calibration.
        # Use a second-order right derivative because the tax cannot be negative.
        h = Fraction(1, 100000)
        for delta in (0, Fraction(1, 4), Fraction(1, 2)):
            with self.subTest(depreciation=delta):
                gains = []
                for tax in (h, 2 * h):
                    m = generations(depreciation=delta, payroll_tax=tax)
                    comparison = olg.solve(m)["candidate"]["comparison"]
                    gains.append(comparison["steady"]["consumption_equivalent"])
                derivative = (4 * gains[0] - gains[1]) / float(2 * h)
                ratio = 1.25 / (1.5 - float(delta))
                theory = (ratio - 1) * (1 + 0.2 * ratio / (5 / 3)) / 0.8
                self.close(derivative, theory, rel=2e-8, floor=2e-9)
                if theory == 0:
                    self.assertLess(gains[0], 0)

    def test_cohort_welfare_from_wealth_and_returns(self):
        for n, depreciation in [("-1/4", 1), ("1/4", 0), (0, "2/5")]:
            with self.subTest(population_growth=n, depreciation=depreciation):
                data = {
                    "initial_capital": 4,
                    "population_growth": n,
                    "depreciation": depreciation,
                    "beta": "7/5",
                    "baseline_tax": "2/15",
                    "payroll_tax": "3/8",
                }
                m = generations(**data)
                cases = olg.solve(m)["candidate"]
                reverse = generations(
                    **{**data, "baseline_tax": m.payroll_tax, "payroll_tax": m.baseline_tax}
                )
                flipped = olg.solve(reverse)["candidate"]["comparison"]
                effect = cases["comparison"]
                beta = float(m.beta)
                # The initial old hold G*k, so G cancels in their consumption ratio.
                k, a, A = map(float, (m.initial_capital, m.alpha, m.productivity))
                wage = (1 - a) * A * k**a
                income = float(1 - m.depreciation) * k + a * A * k**a
                old_gain = (
                    float(m.payroll_tax - m.baseline_tax)
                    * wage
                    / (income + float(m.baseline_tax) * wage)
                )
                self.close(effect["initial_old"]["consumption_equivalent"], old_gain)
                self.close(effect["initial_old"]["delta_W"], beta * math.log1p(old_gain))
                policy, baseline = cases["policy"], cases["baseline"]
                for new, old, delta, reverse_delta in zip(
                    [*policy["path"], policy["steady"]],
                    [*baseline["path"], baseline["steady"]],
                    [*effect["cohorts"], effect["steady"]],
                    [*flipped["cohorts"], flipped["steady"]],
                    strict=True,
                ):
                    prices = []
                    for row, rate in [(new, m.payroll_tax), (old, m.baseline_tax)]:
                        H, gross = lifetime_wealth(m, rate, row["capital"], row["next_capital"])
                        self.close(row["young_consumption"], H / (1 + beta))
                        self.close(row["retirement_consumption"], beta * gross * H / (1 + beta))
                        prices.append((H, gross))
                    (hp, rp), (hb, rb) = prices
                    multiplier = hp / hb * (rp / rb) ** (beta / (1 + beta))
                    self.close(1 + delta["consumption_equivalent"], multiplier)
                    self.close(delta["delta_W"], (1 + beta) * math.log(multiplier), floor=1e-12)
                    inverse = reverse_delta["consumption_equivalent"]
                    self.close((1 + inverse) * multiplier, 1)


class BoundaryControls(unittest.TestCase):
    """At extreme scales an explicit precision error is preferable to a false result."""

    def test_tiny_discount_gap_does_not_create_false_steady_state(self):
        beta = "0.99999999999999994"
        try:
            m = saving_model([1], alpha=0.5, beta=beta, delta=0, sigma=1, bequest_weight=0)
            steady = ramsey.solve(m)["steady_state"]["candidate"]
        except SpecError as exc:
            self.assertIn(exc.code, {"precision_loss", "numeric_range"})
            return
        if steady["available"]:
            b = Fraction(beta)
            expected = (b / (2 * (1 - b))) ** 2
            self.assertAlmostEqual(steady["capital"] / float(expected), 1.0, places=8)

    def test_one_date_liquidation_uses_written_survival_rate(self):
        delta = "0.99999999999999994"
        k = 2**19
        try:
            m = saving_model(
                ["1e-6"],
                alpha=0.01,
                beta=0.95,
                delta=delta,
                sigma=1,
                initial_capital=k,
                bequest_weight=0,
            )
            z = ramsey.solve(m)["candidate"]
        except SpecError as exc:
            self.assertIn(exc.code, {"precision_loss", "numeric_range"})
            return
        amount = float((1 - Fraction(delta)) * k)
        self.assertAlmostEqual(z["consumption"][0] / (1e-6 * k**0.01 + amount), 1.0, places=9)
        self.assertAlmostEqual(z["investment"][0] / (-amount), 1.0, places=9)

    def test_legal_distinct_tax_rates_keep_their_take_home_share(self):
        base, policy = "0.99999999999999998", "0.99999999999999999"
        try:
            m = generations(
                periods=1,
                productivity=1,
                alpha="1/3",
                beta=1,
                depreciation=0,
                population_growth=0,
                baseline_tax=base,
                payroll_tax=policy,
            )
            z = olg.solve(m)["candidate"]
        except SpecError as exc:
            self.assertIn(exc.code, {"precision_loss", "numeric_range"})
            return
        for key, raw in (("baseline", base), ("policy", policy)):
            self.assertEqual(Fraction(str(z[key]["tax_rate"])), Fraction(raw))
            row = z[key]["path"][0]
            net = row["wage"] * float(1 - Fraction(raw))
            self.assertAlmostEqual((row["saving"] + row["young_consumption"]) / net, 1, places=10)
        bad = deepcopy(z)
        bad["policy"]["tax_rate"] = 1
        try:
            self.assertFalse(olg.verify(m, bad)["valid"])
        except SpecError as exc:
            self.assertIn(exc.code, {"invalid_candidate", "invalid_rate", "invalid_parameter"})

    def test_small_saving_cannot_be_perturbed_inside_large_pension(self):
        m = generations(
            periods=1,
            productivity=1,
            alpha="1e-17",
            beta=1,
            depreciation=0,
            population_growth=0,
            baseline_tax="1/2",
            payroll_tax="1/2",
        )
        z = olg.solve(m)["candidate"]
        self.assertTrue(olg.verify(m, z)["valid"])
        bad = deepcopy(z)
        for key in ("baseline", "policy"):
            row = bad[key]["path"][0]
            row["next_capital"] *= 1.01
            row["saving"] *= 1.01
        self.assertFalse(olg.verify(m, bad)["valid"])
