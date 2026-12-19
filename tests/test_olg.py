"""Time, ownership, actuarial balance and independent checks in the OLG model."""

import json
import math
import unittest
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, olg
from econspec.jsonio import decode_json, encode_json


def example():
    return decode_json(
        (Path(__file__).resolve().parents[1] / "examples" / "generations.json").read_bytes()
    )


def savings_from_euler(m, k, tax):
    """Directly bisect in household saving, without the engine's capital equation."""
    A, a, b, G, q = map(
        float, (m.productivity, m.alpha, m.beta, 1 + m.population_growth, 1 - m.depreciation)
    )
    income = (1 - tax) * (1 - a) * A * k**a
    lo, hi = 0, income
    for _ in range(90):
        s = (lo + hi) / 2
        capital = s / G
        R = q + a * A * capital ** (a - 1)
        pension = tax * G * (1 - a) * A * capital**a
        if R * s + pension > b * R * (income - s):
            hi = s
        else:
            lo = s
    return (lo + hi) / 2


def mutations(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            for path, change in mutations(v):
                yield (k, *path), {**obj, k: change}
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            for path, change in mutations(v):
                yield (i, *path), obj[:i] + [change] + obj[i + 1 :]
    else:
        yield (), obj + 1 if type(obj) is int else obj * 1.02 if obj else 0.01


class GenerationsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = olg.parse(example())
        cls.result = olg.solve(cls.m)
        cls.c = cls.result["candidate"]

    def test_canonical_inputs_and_equation_templates(self):
        self.assertEqual(self.m.alpha, Fraction(1, 3))
        self.assertEqual(olg.parse(self.m.to_dict()), self.m)
        spec = example()
        del spec["parameters"]["baseline_tax"]
        self.assertEqual(olg.parse(spec), self.m)
        compiled = olg.compile_problem(self.m)
        rows = compiled["equations"]
        self.assertEqual(len(rows), len({r["id"] for r in rows}))
        self.assertTrue(
            all(
                r["source"]
                and r["expression"]
                and set(r["variables"]) <= set(compiled["variables"])
                for r in rows
            )
        )
        self.assertIn("resources", {r["id"] for r in rows if not r["used_for_closure"]})
        self.assertIn("1965", compiled["sources"][0]["work"])
        self.assertEqual(set(olg.CANDIDATE_SCHEMA["required"]), set(self.c))
        json.dumps([compiled, olg.MODEL_SCHEMA, olg.CANDIDATE_SCHEMA], allow_nan=False)
        self.assertTrue(olg.verify(self.m, decode_json(encode_json(self.c).encode()))["valid"])

    def test_hand_calculation_and_steady_state(self):
        self.assertEqual(self.result["status"], "verified")
        self.assertTrue(self.result["checks"]["valid"])
        self.assertLess(self.result["checks"]["residual"], 1e-13)
        base, policy = self.c["baseline"], self.c["policy"]
        for k, v in {
            "workers": 1,
            "retirees": 0.8,
            "capital": 8,
            "output": 12,
            "wage": 8,
            "gross_return": 1,
            "rental": 0.5,
            "benefit": 2.5,
            "contribution": 2,
            "old_consumption": 12.5,
        }.items():
            self.assertEqual(policy["path"][0][k], v, k)
        self.assertEqual(base["path"][0]["old_consumption"], 10)
        self.assertEqual(base["path"][0]["saving"], 4)
        self.assertEqual(base["path"][0]["gross_investment"], 0)
        self.assertEqual(base["path"][0]["net_investment"], -4)
        self.assertEqual(base["path"][0]["next_capital"], 3.2)
        self.assertAlmostEqual(base["steady"]["capital"], 1.6**1.5)
        self.assertAlmostEqual(base["steady"]["W"], math.log(11.2))
        for k, v in {
            "capital": 1,
            "next_capital": 1,
            "output": 6,
            "wage": 4,
            "gross_return": 2.5,
            "contribution": 1,
            "benefit": 1.25,
            "saving": 1.25,
            "gross_investment": 0.75,
            "net_investment": 0.25,
            "young_consumption": 1.75,
            "old_consumption": 4.375,
            "retirement_consumption": 4.375,
        }.items():
            self.assertEqual(policy["steady"][k], v, k)
        comp = self.c["comparison"]
        self.assertAlmostEqual(comp["initial_old"]["delta_W"], math.log(1.25))
        self.assertEqual(comp["initial_old"]["consumption_equivalent"], 0.25)
        self.assertAlmostEqual(
            comp["steady"]["consumption_equivalent"], math.sqrt(1.75 * 4.375 / 11.2) - 1
        )
        self.assertAlmostEqual(comp["cohorts"][0]["consumption_equivalent"], -0.0431640005241552)
        self.assertAlmostEqual(comp["cohorts"][-1]["consumption_equivalent"], -0.1731154656859003)

    def test_calendar_resources_and_household_deviations(self):
        path = self.c["policy"]["path"]
        for t, row in enumerate(path):
            workers = row["workers"]
            retirees = row["retirees"]
            self.assertAlmostEqual(workers, 1.25**t)
            self.assertAlmostEqual(retirees * row["benefit"], workers * row["contribution"])
            self.assertAlmostEqual(
                workers * (row["young_consumption"] + row["gross_investment"])
                + retirees * row["old_consumption"],
                workers * row["output"],
            )
            self.assertAlmostEqual(row["next_capital"] * 1.25, row["saving"])
            if t:
                self.assertEqual(path[t - 1]["retirement_consumption"], row["old_consumption"])
            for scale in (0.98, 1.02):
                trial = scale * row["saving"]
                young = 0.75 * row["wage"] - trial
                retired = row["next_gross_return"] * trial + row["next_benefit"]
                self.assertLess(math.log(young) + math.log(retired), row["W"])

    def test_extending_horizon_keeps_every_complete_lifetime(self):
        short = olg.solve(replace(self.m, periods=1))["candidate"]
        for key in ("policy", "baseline"):
            self.assertEqual(short[key]["path"], self.c[key]["path"][:1])
            self.assertEqual(short[key]["steady"], self.c[key]["steady"])
        first = short["policy"]["path"][0]
        self.assertNotEqual(first["next_capital"], short["policy"]["steady"]["capital"])
        self.assertEqual(
            first["retirement_consumption"], self.c["policy"]["path"][1]["old_consumption"]
        )
        self.assertEqual(short["comparison"]["cohorts"], self.c["comparison"]["cohorts"][:1])

    def test_partial_and_full_depreciation_with_population_decline(self):
        for delta, growth, alpha, beta, tax in (
            (0, "-1/5", "1/10", "9/10", "2/5"),
            (1, "-1/8", "2/5", "1/3", "3/5"),
            ("1/10", 0, "2/3", "6/5", "99/100"),
            ("1/2", "1/10", "1/5", 1, "999/1000"),
        ):
            with self.subTest(delta=delta, growth=growth):
                m = replace(
                    self.m,
                    depreciation=delta,
                    alpha=alpha,
                    beta=beta,
                    population_growth=growth,
                    baseline_tax="1/20",
                    payroll_tax=tax,
                    periods=4,
                )
                c = olg.solve(m)["candidate"]
                for case in ("policy", "baseline"):
                    scenario = c[case]
                    for z in (*scenario["path"], scenario["steady"]):
                        expected = savings_from_euler(m, z["capital"], scenario["tax_rate"])
                        self.assertAlmostEqual(z["saving"] / expected, 1, places=11)
                        self.assertGreater(z["young_consumption"], 0)
                comp = c["comparison"]["initial_old"]
                self.assertAlmostEqual(
                    comp["delta_W"], float(m.beta) * math.log1p(comp["consumption_equivalent"])
                )

    def test_full_depreciation_closed_form_and_monotone_convergence(self):
        m = replace(self.m, depreciation=1, periods=24, initial_capital="1/100")
        result = olg.solve(m)["candidate"]["policy"]
        # At delta=1, k' = C*k^(1/3) and steady k=C^(3/2).
        C = 0.75 * 4 / (1.25 * (2 + 0.25 * 4 / 2))
        target = C**1.5
        self.assertAlmostEqual(result["steady"]["capital"], target)
        for t, row in enumerate(result["path"]):
            self.assertAlmostEqual(row["capital"], target * (0.01 / target) ** ((1 / 3) ** t))
            self.assertGreater(row["next_capital"], row["capital"])
            self.assertLess(row["next_capital"], target)

    def test_policy_comparison_is_not_a_welfare_ranking_for_all_births(self):
        r = olg.solve(replace(self.m, alpha="1/5"))["candidate"]["comparison"]
        self.assertGreater(r["initial_old"]["delta_W"], 0)
        self.assertGreater(r["cohorts"][0]["delta_W"], 0)
        self.assertLess(r["cohorts"][1]["delta_W"], 0)
        self.assertLess(r["steady"]["delta_W"], 0)
        self.assertGreater(
            olg.solve(replace(self.m, alpha="1/6"))["candidate"]["comparison"]["steady"]["delta_W"],
            0,
        )
        equal = olg.solve(replace(self.m, baseline_tax=self.m.payroll_tax))["candidate"]
        self.assertEqual(equal["baseline"], equal["policy"])
        for row in (
            *equal["comparison"]["cohorts"],
            equal["comparison"]["steady"],
            equal["comparison"]["initial_old"],
        ):
            self.assertTrue(all(x == 0 for k, x in row.items() if k != "birth"))

    def test_verifier_does_not_solve_and_rejects_each_forged_field(self):
        m = replace(self.m, periods=1)
        candidate = olg.solve(m)["candidate"]
        with (
            patch.object(olg, "_next_capital", side_effect=AssertionError),
            patch.object(olg, "_stationary", side_effect=AssertionError),
            patch.object(olg, "_regime", side_effect=AssertionError),
            patch.object(olg, "_difference", side_effect=AssertionError),
        ):
            self.assertTrue(olg.verify(m, candidate)["valid"])
            for path, change in mutations(candidate):
                with self.subTest(path=path):
                    if path[-1] in ("t", "birth"):
                        with self.assertRaises(SpecError):
                            olg.verify(m, change)
                    else:
                        self.assertFalse(olg.verify(m, change)["valid"])

    def test_nearly_linear_production_needs_scaled_steady_check(self):
        m = olg.Economy(1, 2 * 10**17, "99999999999999999/100000000000000000", 1, 1, 0, 2, 0)
        candidate = olg.solve(m)["candidate"]
        for case in ("baseline", "policy"):
            r = candidate[case]
            self.assertEqual(r["steady"]["capital"], 1)
            self.assertEqual(r["path"][0]["next_capital"], 2)
            r["steady"] = {k: r["path"][0][k] for k in r["steady"]}
        audit = olg.verify(m, candidate)
        self.assertFalse(audit["valid"])
        self.assertAlmostEqual(audit["residuals"]["policy.steady.stationary_euler"], math.log(2))

    def test_near_one_tax_preserves_both_rates_and_checks_net_income(self):
        base, policy = "0.99999999999999998", "0.99999999999999999"
        m = olg.Economy(1, 1, "1/3", 1, 0, 0, 1, policy, base)
        c = olg.solve(m)["candidate"]
        self.assertNotEqual(c["baseline"]["tax_rate"], c["policy"]["tax_rate"])
        self.assertTrue(olg.verify(m, decode_json(encode_json(c).encode()))["valid"])
        for case, rate in (("baseline", base), ("policy", policy)):
            self.assertEqual(Fraction(str(c[case]["tax_rate"])), Fraction(rate))
            row = c[case]["path"][0]
            net = float((1 - Fraction(rate)) * Fraction(2, 3))
            self.assertAlmostEqual((row["young_consumption"] + row["saving"]) / net, 1)
        self.assertAlmostEqual(
            c["comparison"]["cohorts"][0]["consumption_equivalent"], -0.3700394750528235
        )
        for fake in (1.0, -1, base):
            forged = deepcopy(c)
            forged["policy"]["tax_rate"] = fake
            audit = olg.verify(m, forged)
            self.assertFalse(audit["valid"])
            self.assertEqual(audit["residuals"]["policy.tax_domain"], float(fake != base))
            self.assertGreaterEqual(abs(audit["residuals"]["policy.net_rate"]), 0.5)
        c["policy"]["path"][0]["young_consumption"] *= 0.9
        errors = olg.verify(m, c)["residuals"]
        self.assertLess(abs(errors["policy.path[0].young_budget"]), 1e-14)
        self.assertGreater(abs(errors["policy.path[0].net_budget"]), 0.05)

    def test_tax_labels_with_equal_float_images_remain_distinct(self):
        m = replace(self.m, baseline_tax="1/3", payroll_tax="0.3333333333333333", periods=1)
        c = olg.solve(m)["candidate"]
        self.assertEqual(c["policy"]["tax_rate"], 0.3333333333333333)
        self.assertEqual(c["baseline"]["tax_rate"], "1/3")
        c["baseline"]["tax_rate"] = c["policy"]["tax_rate"]
        self.assertFalse(olg.verify(m, c)["valid"])

    def test_initial_old_large_beta_and_equal_policy_changes(self):
        m = olg.Economy(1, 1, "1/3", "1e17", 0, 0, 1, "0.5000000000000001", "1/2")
        c = olg.solve(m)["candidate"]
        old = c["comparison"]["initial_old"]
        # The initial retiree consumes 5/3 in the baseline. Extra income
        # equals 2/3 times the exact tax change, even if levels round alike.
        self.assertEqual(old["delta_W"], 1e17 * math.log1p(4e-17))
        old["delta_W"] = -4
        audit = olg.verify(m, c)
        self.assertFalse(audit["valid"])
        self.assertEqual(audit["residuals"]["comparison.initial_old.welfare"], -2)

        same = replace(m, payroll_tax=m.baseline_tax)
        c = olg.solve(same)["candidate"]
        comp = c["comparison"]
        for z in (comp["initial_old"], comp["cohorts"][0], comp["steady"]):
            for key in z.keys() - {"birth"}:
                z[key] = 1e6 if key == "delta_W" else 1e-30
                with self.subTest(key=key):
                    self.assertFalse(olg.verify(same, c)["valid"])
                z[key] = 0

    def test_close_policies_large_beta_full_depreciation_closed_form(self):
        m = olg.Economy(3, 1, "1/4", "1e17", 1, "1/4", 1, "0.2500000000000001", "1/4")
        c = olg.solve(m)["candidate"]
        self.assertTrue(olg.verify(m, c)["valid"])
        comp = c["comparison"]
        # At full depreciation k'=D(tax)*k^alpha. Work in changes of
        # logarithms to avoid subtracting two nearly equal capital stocks.
        a, b, tax, dt = 0.25, 1e17, 0.25, 1e-16
        rate = (1 - a) / a
        log_D = math.log1p(-dt / (1 - tax)) - math.log1p(rate * dt / (1 + b + rate * tax))
        log_payout = math.log1p(rate * dt / (1 + rate * tax))
        for t, z in enumerate([*comp["cohorts"], comp["steady"]]):
            persist = a ** (t + 1) if t < m.periods else 0
            log_k = log_D * (1 - persist) / (1 - a)
            expected = (log_payout + log_k) + b * (log_payout + a * log_k)
            self.assertAlmostEqual(z["delta_W"], expected, places=11)
            self.assertLess(abs(z["consumption_equivalent"]), 1e-15)
            for key in ("delta_W", "consumption_equivalent"):
                z[key] *= -1
                with self.subTest(t=t, key=key):
                    self.assertFalse(olg.verify(m, c)["valid"])
                z[key] *= -1

    def test_small_saving_cannot_be_changed_with_next_capital(self):
        m = olg.Economy(2, 1, "1e-17", 1, 0, 0, 1, "1/2", "1/2")
        c = olg.solve(m)["candidate"]
        self.assertTrue(olg.verify(m, c)["valid"])
        for case in ("baseline", "policy"):
            row = c[case]["path"][1]
            for key in ("saving", "next_capital"):
                row[key] *= 1.01
            # Keep both investment accounts and the reported policy effects
            # consistent. The forward saving condition has to catch this.
            row["gross_investment"] = row["net_investment"] = row["saving"] - row["capital"]
        audit = olg.verify(m, c)
        self.assertFalse(audit["valid"])
        failures = {key: v for key, v in audit["residuals"].items() if abs(v) > olg.TOLERANCE}
        self.assertEqual(
            set(failures), {"baseline.path[1].saving_euler", "policy.path[1].saving_euler"}
        )
        for error in failures.values():
            self.assertAlmostEqual(error, 0.019703950547270855)

    def test_disconnected_path_and_false_terminal_prices(self):
        c = deepcopy(self.c)
        path = c["policy"]["path"]
        path[1] = {**path[1], **c["policy"]["steady"]}
        audit = olg.verify(self.m, c)
        self.assertLess(abs(audit["residuals"]["policy.path[1].euler"]), 1e-12)
        self.assertGreater(abs(audit["residuals"]["policy.path[1].link"]), 0.1)
        c = deepcopy(self.c)
        last = c["policy"]["path"][-1]
        last["next_benefit"] = last["benefit"]
        last["retirement_consumption"] = (
            last["saving"] * last["next_gross_return"] + last["benefit"]
        )
        audit = olg.verify(self.m, c)
        self.assertGreater(abs(audit["residuals"]["policy.path[7].forward_benefit"]), 1e-6)

    def test_invalid_shapes_domain_and_unrepresentable_levels(self):
        for k, v in (
            ("alpha", 0),
            ("alpha", 1),
            ("payroll_tax", 1),
            ("baseline_tax", -1),
            ("beta", 0),
            ("population_growth", -1),
            ("initial_capital", True),
            ("productivity", 0),
            ("depreciation", "11/10"),
            ("typo", 2),
        ):
            spec = example()
            spec["parameters"][k] = v
            with self.subTest(key=k), self.assertRaises(SpecError):
                olg.parse(spec)
        for length in (0, False, 1.5, olg.MAX_PERIODS + 1):
            with self.assertRaises(SpecError):
                olg.parse({**example(), "periods": length})
        for key, value in (("alpha", "0.999999999"), ("population_growth", "1e17")):
            with self.subTest(key=key), self.assertRaises(SpecError) as caught:
                olg.solve(replace(self.m, periods=olg.MAX_PERIODS, **{key: value}))
            self.assertEqual(caught.exception.code, "numeric_range")
        for field, value in (("capital", 0), ("W", math.nan), ("t", False), ("extra", 1)):
            candidate = deepcopy(self.c)
            candidate["baseline"]["path"][0][field] = value
            with self.assertRaises(SpecError):
                olg.verify(self.m, candidate)
        candidate = deepcopy(self.c)
        candidate["comparison"]["cohorts"].pop()
        with self.assertRaises(SpecError):
            olg.verify(self.m, candidate)
