import copy
import json
import math
import unittest
from dataclasses import replace
from decimal import Decimal, Inexact, localcontext
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, ramsey
from econspec.jsonio import MAX_INPUT, encode_json
from econspec.records import make_record


def example():
    p = Path(__file__).resolve().parents[1] / "examples" / "ramsey.json"
    return json.loads(p.read_text(encoding="utf-8"), parse_float=Decimal)


class RamseyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = ramsey.parse(example())
        cls.r = ramsey.solve(cls.m)

    def test_schema_and_equations_have_consistent_period_counts(self):
        self.assertEqual(ramsey.parse(self.m.to_dict()), self.m)
        self.assertEqual(self.m.alpha, 1 / 3)
        self.assertEqual(ramsey.MODEL_SCHEMA["properties"]["kind"]["const"], ramsey.KIND)
        for T in (1, 2, self.m.periods):
            m = replace(self.m, productivity=[1] * T, baseline_productivity=[1] * T)
            compiled = ramsey.compile_problem(m)
            rows = compiled["equations"]
            solution = ramsey.solve(m)
            self.assertEqual(compiled["model"], m.to_dict())
            self.assertEqual(set(compiled["variables"]), set(solution["candidate"]))
            self.assertEqual(set(ramsey.CANDIDATE_SCHEMA["required"]), set(solution["candidate"]))
            self.assertEqual(sum(compiled["variables"].values()), 8 * T + 2)
            self.assertEqual(
                sum(row["count"] for row in rows if row["used_for_closure"]), 8 * T + 2
            )
            self.assertEqual({row["id"] for row in rows}, set(solution["checks"]["residuals"]))
            self.assertTrue(all(row["source"] and row["first"] <= row["last"] for row in rows))
            self.assertEqual(sum(row["count"] for row in rows if row["id"] == "euler"), T - 1)
            json.dumps(
                [compiled, solution, ramsey.MODEL_SCHEMA, ramsey.CANDIDATE_SCHEMA], allow_nan=False
            )

    def test_announced_temporary_shock_changes_choices_before_it_arrives(self):
        result = self.r
        self.assertTrue(result["converged"])
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["checks"]["valid"] and result["baseline_checks"]["valid"])
        z, base, change = result["candidate"], result["baseline"], result["comparison"]
        self.assertEqual(change["first_change"], 4)
        self.assertEqual(z["capital"][0], base["capital"][0])
        self.assertEqual(z["output"][0], base["output"][0])
        self.assertAlmostEqual(base["consumption"][0], 1.166556027221, 10)
        self.assertAlmostEqual(z["consumption"][0], 1.191031812802, 10)
        self.assertLess(change["delta_saving_rate"][0], 0)
        self.assertGreater(change["delta_saving_rate"][4], 0)
        self.assertAlmostEqual(change["delta_W"], 0.265592154517, 10)
        self.assertEqual(change["welfare_direction"], "higher")
        self.assertEqual(result["steady_state"]["candidate"], result["steady_state"]["baseline"])
        self.assertFalse(ramsey.verify(self.m, base)["valid"])
        original = replace(self.m, productivity=self.m.baseline_productivity)
        self.assertTrue(ramsey.verify(original, base)["valid"])

    def test_prices_and_euler_use_next_period_marginal_product(self):
        m = self.m
        z = self.r["candidate"]
        k, c = z["capital"], z["consumption"]
        for t, A in enumerate(m.productivity):
            y = A * k[t] ** m.alpha
            R = 1 - m.delta + m.alpha * y / k[t]
            self.assertAlmostEqual(c[t] + k[t + 1], z["wage"][t] + R * k[t], 11)
            self.assertAlmostEqual(c[t] + z["investment"][t], y, 11)
            self.assertAlmostEqual(z["saving_rate"][t], 1 - c[t] / y, 11)
            if t:
                self.assertAlmostEqual(c[t - 1] ** (-m.sigma), m.beta * R * c[t] ** (-m.sigma), 11)
        self.assertAlmostEqual(k[-1] / c[-1], (m.beta * m.bequest_weight) ** (1 / m.sigma), 11)
        # The period-4 gain is already reflected in the return to period-3 saving.
        self.assertGreater(abs((c[4] / c[3]) ** m.sigma - m.beta * z["gross_return"][3]), 1e-3)

    def test_timing_is_not_an_unanticipated_restart(self):
        early = (1.5, 1.0, 1.0, 1.0)
        late = (1.0, 1.0, 1.0, 1.5)
        m = replace(self.m, productivity=early, baseline_productivity=late)
        direct = ramsey.solve(m)
        reverse = ramsey.solve(replace(m, productivity=late, baseline_productivity=early))
        self.assertEqual(direct["candidate"], reverse["baseline"])
        self.assertEqual(direct["baseline"], reverse["candidate"])
        self.assertNotAlmostEqual(direct["comparison"]["delta_W"], 0, 6)
        self.assertAlmostEqual(
            direct["comparison"]["delta_W"], -reverse["comparison"]["delta_W"], 12
        )
        self.assertGreater(
            reverse["steady_state"]["candidate"]["capital"],
            direct["steady_state"]["candidate"]["capital"],
        )

    def test_one_date_liquidation_or_utility_of_terminal_capital(self):
        m = replace(self.m, productivity=[1], baseline_productivity=[1], bequest_weight=0)
        gross = m.initial_capital**m.alpha + (1 - m.delta) * m.initial_capital
        zero = ramsey.solve(m)
        self.assertEqual(zero["candidate"]["capital"][-1], 0)
        self.assertAlmostEqual(zero["candidate"]["consumption"][0], gross)
        self.assertAlmostEqual(
            zero["candidate"]["investment"][0], -(1 - m.delta) * m.initial_capital
        )
        self.assertLess(zero["candidate"]["saving_rate"][0], 0)
        self.assertNotIn("euler", zero["checks"]["residuals"])
        self.assertIsNone(zero["comparison"]["first_change"])
        self.assertEqual(zero["comparison"]["welfare_direction"], "within_tolerance")
        self.assertEqual(zero["comparison"]["delta_W"], 0)
        with_gift = ramsey.solve(replace(m, beta=0.81, bequest_weight=4))
        self.assertAlmostEqual(with_gift["candidate"]["consumption"][0], gross / 2.8)
        self.assertAlmostEqual(with_gift["candidate"]["capital"][-1], gross * 1.8 / 2.8)
        bad = copy.deepcopy(zero["candidate"])
        bad["capital"][-1] = 1e-55
        self.assertEqual(ramsey.verify(m, bad)["first_failure"]["terminal"], 1)

    def test_two_dates_match_independent_scalar_bisection(self):
        m = replace(
            self.m,
            productivity=[0.7, 1.5],
            baseline_productivity=[1, 1],
            sigma=3.7,
            bequest_weight=0,
        )
        wealth = (1 - m.delta) * m.initial_capital + m.productivity[0] * m.initial_capital**m.alpha
        low, high = 0, wealth
        for _ in range(60):
            next_k = (low + high) / 2
            c0 = wealth - next_k
            c1 = (1 - m.delta) * next_k + m.productivity[1] * next_k**m.alpha
            marginal = 1 - m.delta + m.alpha * m.productivity[1] * next_k ** (m.alpha - 1)
            if m.beta * marginal * c1 ** (-m.sigma) > c0 ** (-m.sigma):
                low = next_k
            else:
                high = next_k
        self.assertAlmostEqual(ramsey.solve(m)["candidate"]["capital"][1], (low + high) / 2, 11)

    def test_log_full_depreciation_uses_closed_form_for_arbitrary_productivity(self):
        for b in (0, 2.5):
            m = replace(self.m, delta=1, sigma=1, bequest_weight=b)
            result = ramsey.solve(m)
            self.assertTrue(result["solver"]["analytic_check"]["valid"])
            self.assertLess(result["solver"]["analytic_check"]["residual"], 1e-11)
            for t in range(m.periods):
                remaining = m.periods - t
                q = sum((m.alpha * m.beta) ** i for i in range(1, remaining))
                q += m.beta**remaining * m.alpha ** (remaining - 1) * b
                for name in ("candidate", "baseline"):
                    self.assertAlmostEqual(result[name]["saving_rate"][t], q / (1 + q), 11)
            if not b:
                self.assertEqual(result["candidate"]["saving_rate"][-1], 0)
        stationary = replace(m, bequest_weight=m.alpha / (1 - m.beta * m.alpha))
        for share in ramsey.solve(stationary)["candidate"]["saving_rate"]:
            self.assertAlmostEqual(share, m.alpha * m.beta, 11)

    def test_long_horizon_matches_interior_steady_state_but_liquidates_at_end(self):
        T = ramsey.MAX_PERIODS
        m = replace(self.m, productivity=[1] * T, baseline_productivity=[1] * T, bequest_weight=0)
        result = ramsey.solve(m)
        k = result["candidate"]["capital"]
        self.assertEqual(len(k), T + 1)
        self.assertEqual(k[-1], 0)
        ss = result["steady_state"]["candidate"]
        self.assertTrue(ss["available"])
        self.assertAlmostEqual(ss["gross_return"], 1 / m.beta, 12)
        self.assertAlmostEqual(k[T // 2], ss["capital"], 9)
        self.assertNotAlmostEqual(k[-2], ss["capital"], 2)
        self.assertLess(result["checks"]["residual"], 1e-11)
        record = make_record(
            "run_model",
            {"model": m.to_dict()},
            {"compiled": ramsey.compile_problem(m), "solution": result},
        )
        self.assertLess(len(encode_json(record, pretty=True).encode()), MAX_INPUT)

    def test_zero_depreciation_and_utility_continuous_near_log(self):
        m = replace(self.m, delta=0, sigma=1)
        center = ramsey.solve(m)
        self.assertEqual(center["steady_state"]["candidate"]["saving_rate"], 0)
        for sigma in (1 - 1e-12, 1 + 1e-12):
            with self.subTest(sigma=sigma):
                near = ramsey.solve(replace(m, sigma=sigma))
                self.assertAlmostEqual(near["candidate"]["W"], center["candidate"]["W"], 9)
                self.assertAlmostEqual(
                    near["comparison"]["delta_W"], center["comparison"]["delta_W"], 9
                )

    def test_exact_complements_survive_export_replace_and_hostile_decimal_context(self):
        near = "0.99999999999999994"
        m = replace(self.m, beta=near, delta=near)
        self.assertEqual(1 - m.beta, Fraction("6e-17"))
        self.assertEqual(1 - m.delta, Fraction("6e-17"))
        encoded = json.dumps(m.to_dict(), allow_nan=False)
        restored = ramsey.parse(json.loads(encoded))
        self.assertEqual(restored, m)
        self.assertEqual(Fraction(restored.to_dict()["parameters"]["beta"]), Fraction(near))
        self.assertEqual(replace(m, sigma=1).delta, m.delta)
        expected = ramsey.solve(m)
        with localcontext() as ctx:
            ctx.prec = 4
            ctx.traps[Inexact] = True
            self.assertEqual(ramsey.solve(restored), expected)

    def test_steady_user_cost_distinguishes_two_beta_values_with_same_float(self):
        m = replace(
            self.m,
            alpha=0.5,
            beta="0.99999999999999994",
            delta=0,
            initial_capital=1,
            sigma=1,
            bequest_weight=0,
            productivity=[1],
            baseline_productivity=[1],
        )
        other = replace(m, beta="0.9999999999999999")
        self.assertEqual(float(m.beta), float(other.beta))
        self.assertNotEqual(m.to_dict(), other.to_dict())
        stocks = []
        for model in (m, other):
            ss = ramsey.solve(model)["steady_state"]["candidate"]
            expected = (model.beta / (2 * (1 - model.beta))) ** 2
            self.assertTrue(ss["available"])
            self.assertAlmostEqual(ss["capital"] / float(expected), 1, 14)
            self.assertLess(ss["euler_residual"], 1e-14)
            stocks.append(ss["capital"])
        self.assertAlmostEqual(stocks[0] / stocks[1], (10 / 6) ** 2, 13)

    def test_terminal_sale_remains_visible_when_tiny_relative_to_output(self):
        m = replace(
            self.m,
            delta="0.99999999999999994",
            initial_capital=1,
            sigma=1,
            bequest_weight=0,
            productivity=[1],
            baseline_productivity=[1],
        )
        z = ramsey.solve(m)["candidate"]
        self.assertEqual(z["investment"], [-6e-17])
        self.assertEqual(z["saving_rate"], [-6e-17])
        z["investment"][0] = z["saving_rate"][0] = 0
        audit = ramsey.verify(m, z)
        self.assertFalse(audit["valid"])
        self.assertEqual(audit["residuals"]["accumulation"], 1)

    def test_keep_rate_in_both_household_budget_and_next_period_euler(self):
        m = replace(
            self.m,
            alpha=0.01,
            delta="0.99999999999999994",
            initial_capital=1,
            beta=0.95,
            sigma=2,
            bequest_weight=1,
            productivity=[1e6, 1e-6],
            baseline_productivity=[1e6, 1e-6],
        )
        other = replace(m, delta="0.9999999999999999")
        self.assertEqual(float(m.delta), float(other.delta))
        for model in (m, other):
            z = ramsey.solve(model)["candidate"]
            c0, c1 = z["consumption"]
            k1, k2 = z["capital"][1:]
            keep = float(1 - model.delta)
            y1 = 1e-6 * k1**0.01
            R1 = keep + 0.01 * y1 / k1
            self.assertAlmostEqual(z["gross_return"][1] / R1, 1, 13)
            self.assertAlmostEqual((c1 + k2) / (0.99 * y1 + R1 * k1), 1, 11)
            self.assertAlmostEqual((c1 / c0) ** 2 / (0.95 * R1), 1, 11)
        mismatched = ramsey.verify(m, z)
        self.assertFalse(mismatched["valid"])
        self.assertEqual(mismatched["first_failure"]["euler"], 0)
        self.assertEqual(mismatched["first_failure"]["budget"], 1)

    def test_a_feasible_allocation_can_fail_only_the_euler_equation(self):
        m = replace(
            self.m,
            alpha=0.5,
            initial_capital=1,
            delta=1,
            sigma=1,
            beta=0.9,
            bequest_weight=0,
            productivity=[1, 1],
            baseline_productivity=[1, 1],
        )
        candidate = {
            "capital": [1, 0.25, 0],
            "output": [1, 0.5],
            "consumption": [0.75, 0.5],
            "investment": [0.25, 0],
            "saving_rate": [0.25, 0],
            "wage": [0.5, 0.25],
            "rental": [0.5, 1],
            "gross_return": [0.5, 1],
            "W": math.log(0.75) + 0.9 * math.log(0.5),
        }
        checks = ramsey.verify(m, candidate)
        self.assertFalse(checks["valid"])
        self.assertEqual(checks["first_failure"], {"euler": 0})

    def test_verification_does_not_resolve_or_trust_prices_or_reported_utility(self):
        good = self.r["candidate"]
        with (
            patch.object(ramsey, "solve", side_effect=AssertionError),
            patch.object(ramsey, "_newton", side_effect=AssertionError),
            patch.object(ramsey, "_discounted", side_effect=AssertionError),
        ):
            self.assertTrue(ramsey.verify(self.m, good)["valid"])
            for key in good:
                bad = copy.deepcopy(good)
                if key == "W":
                    bad[key] += 0.1
                else:
                    bad[key][3] += 0.01
                with self.subTest(key=key):
                    self.assertFalse(ramsey.verify(self.m, bad)["valid"])
        self.assertEqual(good, self.r["candidate"])

    def test_invalid_candidate_shape_domain_and_nonfinite_values(self):
        for key, item in (
            ("capital", []),
            ("output", [0] * 12),
            ("consumption", [-1] * 12),
            ("wage", [False] * 12),
            ("gross_return", [float("inf")] * 12),
            ("saving_rate", [1] * 12),
            ("W", float("nan")),
            ("unexpected", True),
        ):
            with self.subTest(key=key), self.assertRaises(SpecError):
                ramsey.verify(self.m, {**self.r["candidate"], key: item})

    def test_invalid_parameters_and_unsafe_precision_are_rejected(self):
        for key, value in (
            ("alpha", 0),
            ("alpha", 1),
            ("beta", 0),
            ("beta", 1),
            ("beta", "0.99999999999999999999999"),
            ("delta", -1),
            ("delta", "1.0000000000000000001"),
            ("delta", "1e-18"),
            ("sigma", 0),
            ("sigma", 11),
            ("sigma", "0.99999999999999999999"),
            ("initial_capital", None),
            ("initial_capital", -1),
            ("bequest_weight", -1),
            ("bequest_weight", 1e7),
            ("bequest_weight", False),
            ("alpha", float("nan")),
            ("beta", "1e-100"),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(SpecError):
                replace(self.m, **{key: value})
        for values in ([], [1] * 513, [True] * 12, [0] * 12, [1e12] * 12, [1] * 4, "123"):
            with self.subTest(values=str(values)[:12]), self.assertRaises(SpecError):
                ramsey.parse({**example(), "productivity": values})
        with self.assertRaises(SpecError) as caught:
            replace(
                self.m, productivity=["2.0000000000000000001"] * 12, baseline_productivity=[2] * 12
            )
        self.assertEqual(caught.exception.code, "precision_loss")
        with self.assertRaises(SpecError):
            ramsey.parse({**example(), "unexpected": {}})

    def test_failures_never_return_an_unverified_path(self):
        with patch.object(ramsey, "MAX_ITERATIONS", 0), self.assertRaises(SpecError) as caught:
            ramsey.solve(self.m)
        self.assertEqual(caught.exception.code, "no_convergence")
        with (
            patch.object(ramsey, "verify", return_value={"valid": False}),
            self.assertRaises(SpecError) as caught,
        ):
            ramsey.solve(self.m)
        self.assertEqual(caught.exception.code, "verification_failed")
        m = replace(
            self.m,
            alpha=0.99,
            beta=0.999999,
            delta=0,
            productivity=[1e6],
            baseline_productivity=[1],
        )
        result = ramsey.solve(m)
        self.assertTrue(result["checks"]["valid"])
        self.assertFalse(result["steady_state"]["candidate"]["available"])
