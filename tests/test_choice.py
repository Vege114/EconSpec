"""Budgeted policy choice, finite-scenario robustness and incomplete searches."""

import json
import math
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, choice, policy
from econspec import data_compute as dc
from econspec.jsonio import MAX_INPUT, decode_json, encode_json
from econspec.records import make_record


def example():
    path = Path(__file__).resolve().parents[1] / "examples" / "budget_choice.json"
    return json.loads(path.read_text(encoding="utf-8"))


class ChoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = example()
        cls.result = choice.run(cls.sample)

    def test_distinct_binding_budgets_and_worst_welfare(self):
        r = self.result
        self.assertEqual(self.sample, example())
        self.assertEqual(len(r["grid"]), 17)
        self.assertEqual(len(r["scenarios"]), 3)
        self.assertFalse(r["method"]["global_optimum_proved"])
        self.assertEqual(r["reference"]["nominal"]["status"], "feasible")
        self.assertEqual(r["reference"]["robust"]["status"], "infeasible")
        for name, expected in (("nominal", 0.2609011), ("robust", 0.1534600)):
            with self.subTest(name=name):
                outcome = r[name]
                self.assertEqual(outcome["status"], "candidate")
                self.assertFalse(outcome["unresolved_intervals"])
                grid = [p[name] for p in r["grid"] if p[name]["status"] == "feasible"]
                self.assertEqual(outcome["grid_best"], max(grid, key=lambda p: p["objective"]))
                selected = outcome["candidate"]
                self.assertEqual(selected["source"], "budget")
                self.assertAlmostEqual(selected["rate"], expected, delta=2e-7)
                self.assertGreater(selected["objective"], outcome["grid_best"]["objective"])
                self.assertLessEqual(selected["max_subsidy"], r["budget"])
                (bound,) = (item for item in outcome["refinements"] if item["kind"] == "budget")
                self.assertLessEqual(bound["width"], r["domain"]["precision"])
                self.assertGreaterEqual(bound["lower_margin"], 0)
                self.assertLess(bound["upper_margin"], 0)
                self.assertEqual(selected["rate"], bound["lower"])
        self.assertEqual(r["comparison"]["nominal"]["robust"]["status"], "infeasible")
        self.assertEqual(r["comparison"]["robust"]["robust"]["status"], "feasible")
        robust = r["robust"]["candidate"]
        self.assertEqual(robust["worst_scenario"], 1)
        self.assertEqual(robust["max_subsidy"], robust["cases"][2]["subsidy"])
        self.assertAlmostEqual(robust["objective"], 0.00889801, places=7)

    def test_candidate_rechecks_every_case_against_its_own_zero_policy(self):
        r = self.result
        best = r["robust"]["candidate"]
        self.assertEqual(len(best["cases"]), 3)
        gains = []
        for i, case in enumerate(best["cases"]):
            self.assertEqual(case["index"], i)
            model = case["model"]
            overrides = self.sample["perturbations"][i - 1] if i else {}
            p = dc.Parameters(**overrides)
            self.assertEqual(model["base"], p.to_dict())
            self.assertEqual(model["rate"], best["rate"])
            check = call_tool("verify_policy", {"model": model, "candidate": case["candidate"]})
            self.assertTrue(check["valid"])
            self.assertEqual(check, case["checks"])
            self.assertTrue(r["scenarios"][i]["market_checks"]["valid"])
            gains.append(policy.solve(p, best["rate"])["W"] - dc.solve(p, "market")["W"])
            self.assertAlmostEqual(gains[-1], case["delta_W"], places=12)
            self.assertGreaterEqual(case["budget_slack"], 0)
            tampered = {**case["candidate"], "tax": 0}
            self.assertFalse(
                call_tool("verify_policy", {"model": model, "candidate": tampered})["valid"]
            )
        self.assertAlmostEqual(best["objective"], min(gains), places=12)

    def test_slack_budget_refines_an_interior_peak_and_checks_endpoints(self):
        spec = example()
        spec.update(budget=2, perturbations=[])
        spec["domain"]["steps"] = 2
        r = choice.run(spec)
        self.assertEqual(r["nominal"], r["robust"])
        winner = r["nominal"]["candidate"]
        self.assertEqual(winner["source"], "welfare")
        self.assertAlmostEqual(winner["rate"], 0.377151, places=5)
        self.assertGreater(winner["objective"], r["nominal"]["grid_best"]["objective"])
        p = dc.Parameters()
        w = winner["cases"][0]["candidate"]["W"]
        for delta in (-0.0001, 0.0001):
            self.assertGreater(w, policy.solve(p, winner["rate"] + delta)["W"])
        for lower, upper, expected in ((0, 0.1, 0.1), (0.5, 0.6, 0.5)):
            spec["domain"] = {"lower": lower, "upper": upper}
            r = choice.run(spec)
            self.assertFalse(r["reference"]["in_domain"])
            self.assertEqual(r["nominal"]["candidate"]["rate"], expected)

    def test_sharing_rule_changes_the_feasible_region(self):
        spec = example()
        spec.update(require_sharing=True, perturbations=[], budget=20)
        spec["model"]["base"]["parameters"].update(eta1=0.9, eta2=0.1)
        nominal = choice.run(spec)["nominal"]
        best = nominal["candidate"]
        self.assertEqual(best["source"], "sharing")
        self.assertGreaterEqual(best["min_sharing_gain"], 0)
        self.assertAlmostEqual(best["rate"], 0.324581, places=5)
        spec["model"]["assumptions"]["sharing"] = "higher_quantity"
        self.assertEqual(choice.run(spec)["nominal"]["candidate"]["rate"], 0)
        # An otherwise successful nominal policy can worsen sharing in a variant.
        spec["model"]["assumptions"]["sharing"] = "closer_to_planner"
        spec["perturbations"] = [{"eta1": 0.65, "eta2": 0.65}]
        r = choice.run(spec)
        self.assertEqual(r["nominal"]["candidate"], best)
        self.assertEqual(r["robust"]["candidate"]["rate"], 0)

    def test_budget_is_a_hard_cap_even_one_ulp_below_grid_spending(self):
        cost = policy.solve(dc.Parameters(), 0.15)["subsidy"]
        spec = example()
        spec.update(perturbations=[], budget=cost)
        r = choice.run(spec)
        self.assertEqual(r["nominal"]["candidate"]["rate"], 0.15)
        self.assertEqual(r["nominal"]["candidate"]["budget_slack"], 0)
        spec["budget"] = math.nextafter(cost, 0)
        r = choice.run(spec)
        self.assertLess(r["nominal"]["candidate"]["rate"], 0.15)
        self.assertEqual(r["grid"][3]["nominal"]["status"], "infeasible")
        self.assertLessEqual(r["nominal"]["candidate"]["max_subsidy"], spec["budget"])

    def test_zero_budget_and_out_of_domain_reference(self):
        spec = example()
        spec.update(budget=0)
        for name in ("nominal", "robust"):
            winner = choice.run(spec)[name]["candidate"]
            self.assertEqual((winner["rate"], winner["objective"]), (0, 0))
        spec["domain"]["lower"] = 0.3
        spec["model"]["rate"] = 0
        r = choice.run(spec)
        self.assertFalse(r["reference"]["in_domain"])
        for name in ("nominal", "robust"):
            self.assertEqual(r[name]["status"], "no_feasible_sample")
            self.assertIsNone(r[name]["grid_best"])
            self.assertIsNone(r[name]["candidate"])
            self.assertIsNone(r["comparison"][name])

    def test_spending_can_cross_the_cap_in_both_directions(self):
        spec = example()
        spec.update(budget=4, domain={"lower": 0.9, "upper": 0.99, "steps": 9}, perturbations=[])
        result = choice.run(spec)
        nominal = result["nominal"]
        first, second = (b for b in nominal["refinements"] if b["kind"] == "budget")
        self.assertLess(first["upper_margin"], 0)
        self.assertLess(second["lower_margin"], 0)
        self.assertGreater(second["upper_margin"], 0)
        self.assertAlmostEqual(first["lower"], 0.9493943, places=6)
        self.assertAlmostEqual(second["lower"], 0.9839798, places=6)
        self.assertEqual(result["grid"][-1]["nominal"]["status"], "feasible")
        self.assertEqual(nominal["candidate"]["rate"], 0.9)

    def test_missing_scenario_is_never_dropped(self):
        spec = example()
        spec["perturbations"] = [{"eta2": 0.001, "chi_c": 40}]
        r = choice.run(spec)
        self.assertEqual(r["nominal"], self.result["nominal"])
        self.assertEqual(r["scenarios"][1]["status"], "undetermined")
        self.assertEqual(r["robust"]["status"], "undetermined")
        self.assertIsNone(r["robust"]["candidate"])
        self.assertTrue(all(p["robust"]["objective"] is None for p in r["grid"]))
        self.assertEqual(len(r["robust"]["unresolved_intervals"]), len(r["grid"]) - 1)

    def test_a_failed_bisection_stops_the_bracket(self):
        solve = policy.solve

        def fail_at_midpoint(p, rate):
            if p.eta1 == 0.78 and math.isclose(rate, 0.1625):
                raise SpecError("numeric_range", "model", "Simulated failure.")
            return solve(p, rate)

        with patch.object(policy, "solve", side_effect=fail_at_midpoint):
            r = choice.run(example())
        self.assertEqual(r["nominal"]["status"], "candidate")
        outcome = r["robust"]
        self.assertEqual(outcome["status"], "undetermined")
        self.assertTrue(outcome["unresolved_intervals"])
        self.assertEqual(outcome["unsolved"][0]["scenario"], 2)
        self.assertAlmostEqual(outcome["unsolved"][0]["rate"], 0.1625)
        self.assertFalse(any(x["kind"] == "budget" for x in outcome["refinements"]))
        self.assertEqual(outcome["candidate"]["status"], "feasible")

    def test_work_limit_leaves_explicit_uncertainty(self):
        with patch.object(choice, "MAX_EVALUATIONS", 20):
            result = choice.run(example())
        for name in ("nominal", "robust"):
            out = result[name]
            self.assertLessEqual(out["evaluations"], 20)
            self.assertEqual(out["status"], "undetermined")
            self.assertEqual(out["unresolved_intervals"][0]["reason"], "evaluation_limit")

    def test_maximum_grid_and_perturbations_fit_the_record_limit(self):
        spec = example()
        spec["domain"]["steps"] = choice.MAX_STEPS
        spec["perturbations"] = [{"phi": i / 100} for i in range(choice.MAX_PERTURBATIONS)]
        run = choice.run(spec)
        data = encode_json(make_record("choose_policy", spec, run), pretty=True).encode()
        self.assertLess(len(data), MAX_INPUT)
        self.assertEqual(choice.run(decode_json(data)["arguments"]), run)
        for name in ("nominal", "robust"):
            self.assertLessEqual(run[name]["evaluations"], choice.MAX_EVALUATIONS)

    def test_invalid_inputs_and_duplicate_effective_calibrations(self):
        sample = example()
        for change in (
            {"budget": -1},
            {"budget": True},
            {"require_sharing": 1},
            {"model": {**sample["model"], "kind": "unrecognized"}},
            {"domain": {"lower": 0, "upper": 1}},
            {"domain": {"lower": 0.7, "upper": 0.6}},
            {"domain": {"lower": 0.9999999999999998, "upper": 0.9999999999999999}},
            {"domain": {"lower": 0, "upper": 0.5, "steps": 81}},
            {"domain": {"lower": 0, "upper": 0.5, "precision": 0}},
            {"perturbations": [{}]},
            {"perturbations": [{"phi": "1/10"}]},
            {"perturbations": [{"chi_c": 0.1}, {"chi_c": "1/10"}]},
            {"perturbations": [{"eta1": 1}]},
            {"perturbations": [{"rate": 0.2}]},
            {"perturbations": [{"phi": 0.1 * i} for i in range(6)]},
            {"extra": False},
        ):
            with self.subTest(change=change), self.assertRaises(SpecError):
                choice.run({**deepcopy(sample), **change})
