"""Exogenous policy dates, endogenous saving, patent prices and a genuine infinite tail."""

import json
import math
import unittest
from copy import deepcopy
from itertools import pairwise
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, replay
from econspec import knowledge_growth as growth
from econspec.growth import balanced_growth

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "knowledge_growth.json"


def model(*, policy=None, periods=8, **parameters):
    raw = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    raw["parameters"].update(parameters)
    raw["policy"].update(policy or {})
    raw["periods"] = periods
    return raw


def solve(**options):
    return growth.solve(growth.parse(model(**options)))


class KnowledgeGrowthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = model()
        cls.m = growth.parse(cls.raw)
        cls.s = growth.solve(cls.m)

    def test_api_compiler_and_legacy_appendix(self):
        args = {"model": self.raw}
        valid = call_tool("validate_model", args)
        self.assertEqual(valid["model"], self.m.to_dict())
        self.assertEqual(growth.parse(valid["model"]), self.m)
        compiled = call_tool("compile_model", args)
        self.assertEqual(compiled["model_origin"], "original_extension")
        self.assertEqual(compiled["tail_start"], 7)
        self.assertEqual(compiled["policy_path"], ["0"] * 3 + ["1/4"] * 4 + ["0"])
        equations = {e["id"]: e for e in compiled["equations"]}
        self.assertIn("euler", equations)
        self.assertIn("transversality", equations)
        for row in equations.values():
            self.assertTrue(row["source"])
            self.assertTrue(set(row["variables"]) <= compiled["variables"].keys())
        record = call_tool("export_experiment", args)
        self.assertEqual(record["result"]["solution"], self.s)
        self.assertEqual(replay(json.loads(json.dumps(record)))["status"], "reproduced")
        audit = call_tool("verify_knowledge_growth", {**args, "candidate": self.s["candidate"]})
        self.assertTrue(audit["valid"])
        record["result"]["solution"]["temporary"]["path"][0]["asset_price"] = 0.6
        with self.assertRaises(SpecError) as ctx:
            replay(record)
        self.assertTrue(ctx.exception.path.endswith("temporary.path[0].asset_price"))
        self.assertTrue(
            balanced_growth(n=0.02, rho=0.04, delta=0.05, eta=0.6, beta=0.5, alpha=0.03)["feasible"]
        )

    def test_each_budget_market_and_euler_condition(self):
        for name in ("candidate", *growth.REFERENCES):
            m = self.m if name == "candidate" else self.m.reference(name)
            candidate = self.s[name]
            path = candidate["path"]
            self.assertTrue(growth.verify(m, candidate)["valid"])
            for t, row in enumerate(path):
                K, K1, C, I = (
                    row[k]
                    for k in ("knowledge", "next_knowledge", "consumption", "innovation_compute")
                )
                self.assertAlmostEqual(K1, 0.92 * K + I)
                self.assertAlmostEqual(C + I, 0.35 * K)
                self.assertAlmostEqual(row["wage"] + row["rental"] * K, C + I)
                self.assertAlmostEqual(row["tax"], row["rate"] * I)
                self.assertAlmostEqual(row["subsidy"], row["tax"])
                self.assertEqual(row["government_balance"], 0)
                self.assertAlmostEqual(row["compute_payment"] + row["subsidy"], I)
                self.assertAlmostEqual(
                    row["asset_price"] * row["new_knowledge"], row["compute_payment"]
                )
                self.assertAlmostEqual(
                    C + row["tax"] + row["asset_price"] * K1,
                    row["wage"] + K * (row["rental"] + 0.92 * row["asset_price"]),
                )
                if t + 1 < len(path):
                    future = path[t + 1]
                    self.assertAlmostEqual(future["knowledge"], K1)
                    self.assertAlmostEqual(
                        row["asset_price"] / C**2,
                        0.96
                        * (future["rental"] + 0.92 * future["asset_price"])
                        / future["consumption"] ** 2,
                    )

    def test_independent_forward_present_value(self):
        # For strictly positive investment, independently propagate consumption
        # factors, then recover C0 from the present value of all resource costs.
        for name in ("candidate", "temporary", "permanent", "announced"):
            sol = self.s[name]
            path = sol["path"]
            self.assertTrue(all(z["branch"] == "active" for z in path))
            T = sol["tail"]["start"]
            g = math.sqrt(0.96 * (0.92 + 0.45 * 0.35 / (1 - path[T]["rate"])))
            factors = [1.0]
            for current, future in pairwise(path):
                gross = (0.45 * 0.35 + 0.92 * (1 - future["rate"])) / (1 - current["rate"])
                factors.append(factors[-1] * math.sqrt(0.96 * gross))
            M = 1.27
            mass = sum(factors[t] / M**t for t in range(T)) + factors[T] / M**T / (1 - g / M)
            initial = M / mass
            K = 1
            for t, z in enumerate(path):
                c = initial * factors[t]
                self.assertAlmostEqual(c, z["consumption"], places=12)
                self.assertAlmostEqual(K, z["knowledge"], places=12)
                K = M * K - c

    def test_infinite_utility_versus_long_direct_sum(self):
        for name in ("candidate", *growth.REFERENCES):
            sol = self.s[name]
            T = sol["tail"]["start"]
            g = 1 + sol["long_run_growth"]
            consumption = [z["consumption"] for z in sol["path"]]
            expected = math.fsum(
                0.96**t * (1 - 1 / (consumption[t] if t < T else consumption[T] * g ** (t - T)))
                for t in range(1500)
            )
            self.assertAlmostEqual(sol["W"], expected, places=11)
            self.assertAlmostEqual(
                (1 - 1 / sol["equivalent_consumption"]) / 0.04, expected, places=11
            )
            self.assertLess(sol["tail"]["discount_ratio"], 1)
            self.assertAlmostEqual(sol["tail"]["discount_ratio"], 0.96 / g)
        longer = solve(periods=25)
        for name in ("candidate", *growth.REFERENCES):
            self.assertEqual(longer[name]["path"][:8], self.s[name]["path"])
            self.assertEqual(longer[name]["W"], self.s[name]["W"])

    def test_announcement_and_permanent_vs_temporary(self):
        s = self.s
        self.assertEqual(s["comparison_status"], "complete")
        self.assertEqual(s["reference_errors"], {})
        self.assertEqual(s["candidate"]["tail"]["start"], 7)
        self.assertEqual(s["temporary"]["tail"]["start"], 4)
        self.assertEqual(s["announced"]["tail"]["start"], 3)
        self.assertEqual(s["permanent"]["tail"]["start"], 0)
        self.assertEqual(s["announced"]["long_run_growth"], s["permanent"]["long_run_growth"])
        self.assertGreater(s["permanent"]["long_run_growth"], s["baseline"]["long_run_growth"])
        self.assertEqual(s["candidate"]["long_run_growth"], s["baseline"]["long_run_growth"])
        self.assertNotEqual(
            s["candidate"]["path"][7]["knowledge"], s["baseline"]["path"][7]["knowledge"]
        )
        for name in ("candidate", "announced"):
            for t in range(3):
                row = s[name]["path"][t]
                self.assertEqual(row["rate"], 0)
                self.assertEqual(row["tax"], 0)
                self.assertGreater(row["consumption"], s["baseline"]["path"][t]["consumption"])
            self.assertLess(
                s[name]["path"][2]["gross_return"], s["baseline"]["path"][2]["gross_return"]
            )
        self.assertAlmostEqual(s["comparison"]["vs_baseline"]["equivalent_gain"], 0.05239965317)
        self.assertAlmostEqual(
            s["comparison"]["permanent_vs_baseline"]["equivalent_gain"], 0.26044487554
        )
        self.assertEqual(solve(policy={"delay": 0})["candidate"], s["temporary"])
        self.assertEqual(solve(policy={"timing": "announced"})["candidate"], s["announced"])

    def test_spillover_correction_and_feasible_two_date_deviation(self):
        s = self.s
        self.assertEqual(s["corrective_rate"], 0.55)
        best = s["corrective"]
        self.assertAlmostEqual(best["long_run_growth"], math.sqrt(0.96 * 1.27) - 1)
        for name in ("candidate", *growth.REFERENCES):
            self.assertLessEqual(s[name]["W"], best["W"])

        # Increase first-date investment by b, then reduce it by 0.92*b
        # next period. K2 and all later feasible allocations are unchanged.
        def change(path, b):
            c0, c1 = path[0]["consumption"], path[1]["consumption"]
            return (1 / c0 - 1 / (c0 - b)) + 0.96 * (1 / c1 - 1 / (c1 + 1.27 * b))

        for shift in (1e-4, -1e-4):
            self.assertLess(change(best["path"], shift), 0)
        self.assertGreater(change(s["baseline"]["path"], 1e-4), 0)
        self.assertEqual(solve(policy={"rate": 0.55, "timing": "permanent"})["candidate"], best)

    def test_anticipated_pause_and_secondary_market_price(self):
        s = solve(productivity=0.15, alpha=0.2, beta=0.95, depreciation=0.05, sigma=1.5)
        path = s["candidate"]["path"]
        for z in path[:3]:
            self.assertEqual(z["branch"], "idle")
            self.assertLess(z["asset_price"], 1)
            self.assertEqual(z["new_knowledge"], 0)
            self.assertEqual(z["innovation_compute"], 0)
            self.assertEqual(z["tax"], 0)
            self.assertAlmostEqual(z["knowledge_factor"], 0.95)
        self.assertTrue(all(row["branch"] == "active" for row in path[3:]))
        self.assertTrue(all(row["branch"] == "active" for row in s["baseline"]["path"]))
        self.assertAlmostEqual(path[3]["asset_price"], 0.75)
        self.assertAlmostEqual(
            path[2]["asset_price"] * (path[3]["consumption"] / path[2]["consumption"]) ** 1.5,
            0.95 * (0.2 * 0.15 + 0.95 * 0.75),
        )

    def test_idle_tail_and_exact_investment_threshold(self):
        s = solve(productivity=0.1, alpha=0.2, beta=0.8, depreciation=0.1, sigma=1)
        for name in ("candidate", "permanent", "baseline", "corrective"):
            z = s[name]
            self.assertEqual(z["tail"]["branch"], "idle")
            self.assertAlmostEqual(z["tail"]["asset_price"], 0.8 * 0.02 / (0.9 - 0.8 * 0.9))
            self.assertEqual(z["long_run_growth"], -0.1)
            self.assertTrue(all(t["tax"] == 0 for t in z["path"]))
            self.assertEqual(z["W"], s["baseline"]["W"])
        edge = solve(
            productivity=0.4, alpha=0.5, beta=0.8, depreciation=0.2, sigma=1, policy={"rate": 0}
        )
        self.assertEqual(edge["candidate"]["tail"]["branch"], "idle")
        self.assertEqual(edge["candidate"]["tail"]["asset_price"], 1)
        self.assertEqual(edge["checks"]["near_switch_periods"], list(range(8)))

    def test_log_limit_full_depreciation_and_stock_rescaling(self):
        params = {"productivity": 2, "alpha": 0.5, "beta": 0.9, "depreciation": 1}
        log = solve(sigma=1, **params)
        near = solve(sigma="1.000000000000000001", **params)
        for name in ("candidate", *growth.REFERENCES):
            z = log[name]
            self.assertAlmostEqual(z["W"], near[name]["W"], places=11)
            self.assertAlmostEqual(
                z["equivalent_consumption"], near[name]["equivalent_consumption"], places=11
            )
            self.assertTrue(all(row["branch"] == "active" for row in z["path"]))
        self.assertAlmostEqual(
            log["baseline"]["W"], math.log(1.1) / 0.1 + 0.9 * math.log(0.9) / 0.1**2
        )
        seven = solve(initial_knowledge=7)
        for name in ("candidate", "corrective", "baseline"):
            self.assertAlmostEqual(
                seven[name]["equivalent_consumption"], 7 * self.s[name]["equivalent_consumption"]
            )
            self.assertAlmostEqual(seven[name]["W"], self.s[name]["W"] / 7 + (1 - 1 / 7) / 0.04)
            self.assertEqual(seven[name]["long_run_growth"], self.s[name]["long_run_growth"])

    def test_zero_and_tiny_subsidy(self):
        zero = solve(policy={"rate": 0})
        for name in ("candidate", "temporary", "permanent", "announced"):
            self.assertEqual(zero[name], zero["baseline"])
        self.assertIsNone(zero["comparison"]["vs_baseline"]["welfare_gain"])
        m = growth.parse(model(policy={"rate": "1e-22"}))
        z = growth.solve(m)["candidate"]
        self.assertGreater(z["path"][3]["tax"], 0)
        for field in ("tax", "subsidy", "rate"):
            x = deepcopy(z)
            x["path"][3][field] = 0
            self.assertFalse(growth.verify(m, x)["valid"])

    def test_patent_unit_changes_and_zero_depreciation(self):
        # Double the number of patent units assigned to the same knowledge.
        # Output, consumption and physical compute must be invariant.
        scaled = solve(initial_knowledge=2, innovation_efficiency=2, productivity=0.175)
        for name in ("candidate", *growth.REFERENCES):
            for old, new in zip(self.s[name]["path"], scaled[name]["path"], strict=True):
                for key in (
                    "output",
                    "consumption",
                    "innovation_compute",
                    "tax",
                    "wage",
                    "gross_return",
                ):
                    self.assertAlmostEqual(old[key], new[key])
                for key in ("knowledge", "next_knowledge", "new_knowledge"):
                    self.assertAlmostEqual(old[key] * 2, new[key])
                for key in ("asset_price", "rental"):
                    self.assertAlmostEqual(old[key], new[key] * 2)
        no_loss = solve(depreciation=0)
        for row in no_loss["candidate"]["path"]:
            self.assertAlmostEqual(row["knowledge"] + row["new_knowledge"], row["next_knowledge"])

    def test_short_display_still_contains_each_comparison_switch(self):
        short = solve(policy={"timing": "permanent"}, periods=5)
        self.assertEqual(short["candidate"]["path"], self.s["permanent"]["path"][:5])
        self.assertEqual(short["temporary"]["tail"]["start"], 4)
        self.assertEqual(short["announced"]["tail"]["start"], 3)
        with self.assertRaises(SpecError):
            growth.parse(model(policy={"timing": "permanent"}, periods=4))

    def test_unavailable_permanent_paths_do_not_erase_a_valid_transition(self):
        s = solve(policy={"rate": 0.85})
        self.assertTrue(s["checks"]["valid"])
        self.assertEqual(s["comparison_status"], "partial")
        self.assertTrue(s["comparison"]["vs_baseline"]["welfare_gain"])
        for name in ("permanent", "announced"):
            self.assertIsNone(s[name])
            self.assertIsNone(s["reference_checks"][name])
            self.assertIsNone(s["comparison"][name + "_vs_baseline"])
            self.assertEqual(s["reference_errors"][name]["code"], "nonpositive_consumption")
        with self.assertRaises(SpecError) as ctx:
            solve(policy={"rate": 0.85, "timing": "permanent"})
        self.assertEqual(ctx.exception.code, "nonpositive_consumption")

    def test_divergent_welfare_and_invalid_reference_tail(self):
        settings = {"beta": 0.98, "depreciation": 0.6, "productivity": 0.9, "alpha": 0.1}
        with self.assertRaises(SpecError) as ctx:
            solve(**settings)
        self.assertEqual(ctx.exception.code, "divergent_welfare")
        rescue = solve(**settings, policy={"rate": 0.87, "timing": "permanent"})
        self.assertTrue(rescue["checks"]["finite_tail"])
        self.assertIsNone(rescue["baseline"])
        self.assertIsNone(rescue["comparison"]["vs_baseline"])
        self.assertEqual(rescue["reference_errors"]["baseline"]["code"], "divergent_welfare")
        no_best = solve(sigma=0.5, beta=0.9, alpha=0.25, depreciation=0.1, productivity=0.8)
        self.assertIsNone(no_best["corrective"])
        self.assertIsNone(no_best["comparison"]["vs_corrective"])

    def test_nearby_policy_cannot_mask_zero_consumption_boundary(self):
        settings = {"alpha": 0.5, "productivity": 2, "sigma": 1, "depreciation": 1, "beta": 0.8}
        nearby = solve(**settings, policy={"timing": "permanent", "rate": "0.599999999999"})
        inadmissible = growth.parse(
            model(**settings, policy={"timing": "permanent", "rate": "3/5"})
        )
        checks = growth.verify(inadmissible, nearby["candidate"])
        self.assertFalse(checks["valid"])
        self.assertEqual(checks["residuals"]["tail_resources_from_primitives"], 1)
        with self.assertRaises(SpecError) as ctx:
            growth.solve(inadmissible)
        self.assertEqual(ctx.exception.code, "nonpositive_consumption")

    def test_positive_investment_below_rounding_of_displayed_subsidy(self):
        # The three rates in each case have the same binary64 display. One
        # gives a zero investment and the other two differ by a factor of ten.
        for timing, alpha, rate, t, residual in (
            ("permanent", 0.5, "0.5", 0, "tail_investment_margin"),
            ("temporary", 0.5, "0.5", 0, "transition_investment[0]"),
            ("announced", 0.55, "0.75", 2, "transition_investment[2]"),
        ):
            with self.subTest(timing=timing):
                paths = []
                for suffix in ("", "0" * 20 + "1", "0" * 21 + "1"):
                    m = growth.parse(
                        model(
                            productivity=0.5,
                            alpha=alpha,
                            sigma=1,
                            beta=0.5,
                            depreciation=0.5,
                            policy={"timing": timing, "rate": rate + suffix, "duration": 1},
                        )
                    )
                    path = growth.solve(m)["candidate"]
                    self.assertTrue(growth.verify(m, path)["valid"])
                    paths.append((m, path))
                (_, zero), (main, true), (_, tiny) = paths
                self.assertEqual(zero["path"][t]["branch"], "idle")
                self.assertEqual(true["path"][t]["branch"], "active")
                self.assertEqual(true["path"][t]["rate"], tiny["path"][t]["rate"])
                self.assertAlmostEqual(
                    true["path"][t]["innovation_compute"] / tiny["path"][t]["innovation_compute"],
                    10,
                )
                self.assertFalse(growth.verify(main, zero)["valid"])
                wrong = growth.verify(main, tiny)
                self.assertFalse(wrong["valid"])
                self.assertAlmostEqual(wrong["residuals"][residual], 0.9)

    def test_growth_and_discount_distances_use_unrounded_parameters(self):
        # Positive consumption and finite welfare can still lie very close
        # to a boundary. A nearby path must fail even after the displayed
        # growth and discount summaries have been copied from the true one.
        for rate, neighbor, target in (
            ("0.87499999999", "0.874999999999", "tail_consumption_margin"),
            ("0.50000000001", "0.500000000001", "lifetime_utility"),
        ):
            with self.subTest(rate=rate):
                settings = {
                    "alpha": 0.25,
                    "beta": 0.5,
                    "sigma": 2,
                    "productivity": 1,
                    "depreciation": 1,
                }
                m = growth.parse(model(**settings, policy={"timing": "permanent", "rate": rate}))
                true = growth.solve(m)["candidate"]
                nearby = solve(
                    **settings,
                    policy={"timing": "permanent", "rate": neighbor},
                )["candidate"]
                for field in ("growth_factor", "discount_ratio"):
                    nearby["tail"][field] = true["tail"][field]
                nearby["long_run_growth"] = true["long_run_growth"]
                wrong = growth.verify(m, nearby)
                self.assertFalse(wrong["valid"])
                self.assertGreater(wrong["residuals"][target], 0.89)

    def test_displayed_fields_do_not_hide_a_wrong_net_price_or_consumption_share(self):
        for alpha, rate, field, wrong_value, residual in (
            ("1e-12", "0.99999999999", "rate", 0.999999999999, "tail_net_rate"),
            (0.5, "0.74999999999", "investment_share", 0.999999999996, "tail_consumption_share"),
        ):
            m = growth.parse(
                model(
                    alpha=alpha,
                    beta=0.5,
                    sigma=1,
                    productivity=1,
                    depreciation=1,
                    policy={"timing": "permanent", "rate": rate},
                )
            )
            candidate = growth.solve(m)["candidate"]
            candidate["tail"][field] = wrong_value
            if field == "rate":
                candidate["path"][2]["rate"] = wrong_value
            checks = growth.verify(m, candidate)
            self.assertFalse(checks["valid"])
            self.assertAlmostEqual(checks["residuals"][residual], 0.9)
            if field == "rate":
                self.assertAlmostEqual(checks["residuals"]["net_rate[2]"], 0.9)

    def test_exact_rational_resource_welfare_and_investment_boundaries(self):
        settings = {"alpha": "1/2", "beta": "4/5", "depreciation": 1}
        for A, sigma, rate, code in (
            ("1/3", 1, "3/5", "nonpositive_consumption"),
            (4, "1/2", "1/5", "nonpositive_consumption"),
            (1, 2, "3/8", "divergent_welfare"),
        ):
            with self.subTest(A=A, sigma=sigma), self.assertRaises(SpecError) as ctx:
                solve(
                    **settings,
                    productivity=A,
                    sigma=sigma,
                    policy={"rate": rate, "timing": "permanent"},
                )
            self.assertEqual(ctx.exception.code, code)

        edge = solve(
            productivity="1/6",
            sigma=1,
            alpha="1/2",
            beta="4/5",
            depreciation="2/3",
            policy={"rate": 0},
        )
        self.assertEqual(edge["candidate"]["tail"]["branch"], "idle")
        self.assertEqual(edge["checks"]["near_switch_periods"], list(range(8)))

    def test_unrepresentable_open_boundaries_are_numeric_errors(self):
        # These mathematical paths have a finite tail and positive consumption.
        # Binary64 would publish a discount ratio or an investment share of 1.
        for beta, depreciation, productivity, rate in (
            ("0." + "9" * 20, 0, "1e-22", 0),
            (0.5, 1, 1, "0.7499999999999999999999"),
        ):
            with self.subTest(beta=beta), self.assertRaises(SpecError) as ctx:
                solve(
                    alpha=0.5,
                    beta=beta,
                    sigma=1,
                    depreciation=depreciation,
                    productivity=productivity,
                    policy={"timing": "permanent", "rate": rate},
                )
            self.assertEqual(ctx.exception.code, "numeric_range")

    def test_patient_household_with_consumption_near_one(self):
        settings = {
            "beta": "0.99999999999",
            "alpha": 0.5,
            "productivity": 2,
            "depreciation": 1,
            "sigma": 1,
            "policy": {"rate": "1e-11", "timing": "permanent"},
        }
        m = growth.parse(model(**settings))
        forged = growth.solve(m)["candidate"]
        self.assertEqual(forged["W"], 0)
        # The pointwise resource discrepancy is only 1e-11. Discounted over
        # the infinite tail, it would add one full unit of utility.
        u = math.log1p(1e-11)
        forged["W"] = u / 1e-11
        forged["equivalent_consumption"] = forged["tail"]["consumption_ratio"] = 1 + 1e-11
        for row in forged["path"]:
            row.update(consumption=1 + 1e-11, utility=u, continuation=forged["W"])
        checks = growth.verify(m, forged)
        self.assertFalse(checks["valid"])
        self.assertGreater(checks["residuals"]["lifetime_utility"], 0.99)

        # True consumption can itself round to 1 while W is distinguishable
        # from zero. Recover it from the exact initial stock and the ratios.
        near = solve(**settings, initial_knowledge="1.000000000000000001")
        self.assertEqual(near["candidate"]["path"][0]["consumption"], 1.0)
        self.assertAlmostEqual(near["candidate"]["W"], 1e-7, places=18)
        self.assertTrue(near["checks"]["valid"])

    def test_verify_does_not_solve_or_trust_reported_residual(self):
        original = self.s["candidate"]
        with (
            patch.object(growth, "_path", side_effect=AssertionError),
            patch.object(growth, "_previous", side_effect=AssertionError),
            patch.object(growth, "_steady", side_effect=AssertionError),
        ):
            self.assertTrue(growth.verify(self.m, original)["valid"])
            for section in ("path", "tail", "summary"):
                fields = (
                    original["path"][3]
                    if section == "path"
                    else original["tail"]
                    if section == "tail"
                    else {
                        k: original[k] for k in ("W", "long_run_growth", "equivalent_consumption")
                    }
                )
                for k, val in fields.items():
                    with self.subTest(section=section, field=k):
                        edited = deepcopy(original)
                        edited["residual"] = 0
                        row = (
                            edited["path"][3]
                            if section == "path"
                            else edited["tail"]
                            if section == "tail"
                            else edited
                        )
                        if k in ("t", "start"):
                            row[k] = 1
                        elif k == "branch":
                            row[k] = "idle"
                        else:
                            row[k] = val * 1.02 if val else 0.01
                        self.assertFalse(growth.verify(self.m, edited)["valid"])

    def test_validation_and_extreme_values(self):
        for key, bad in (
            ("beta", 1),
            ("alpha", 0),
            ("sigma", -1),
            ("sigma", True),
            ("depreciation", 1.2),
            ("initial_knowledge", 0),
            ("innovation_efficiency", 0),
            ("productivity", "NaN"),
        ):
            with self.assertRaises(SpecError):
                growth.parse(model(**{key: bad}))
        for policy in (
            {"rate": 1},
            {"rate": ".10001e2"},
            {"delay": -1},
            {"delay": True},
            {"duration": 0},
            {"duration": 5},
            {"timing": "surprise"},
            {"tax": 0},
        ):
            with self.assertRaises(SpecError):
                growth.parse(model(policy=policy))
        for bad in (None, {}, {"path": []}):
            with self.assertRaises(SpecError):
                growth.verify(self.m, bad)
        edited = deepcopy(self.s["candidate"])
        edited["path"][2]["consumption"] = False
        with self.assertRaises(SpecError):
            growth.verify(self.m, edited)
        with self.assertRaises(SpecError):
            growth.parse(model(periods=growth.MAX_PERIODS + 1))
        with self.assertRaises(SpecError):
            solve(policy={"rate": "0." + "9" * 22})


if __name__ == "__main__":
    unittest.main()
