"""Advisories compare private and common variables, never a target answer."""

import unittest
from copy import deepcopy
from unittest.mock import patch

from econspec import system
from econspec.delivery import build_delivery, verify_delivery
from econspec.delivery_diagnostics import warnings
from tests.test_system import example


def saving():
    return {
        "kind": "economy.system",
        "variables": [
            {"id": "s", "domain": "real", "initial": 2},
            {"id": "c", "domain": "positive", "initial": 8},
            {"id": "d", "domain": "positive", "initial": 2},
        ],
        "agents": [
            {
                "id": "household",
                "controls": ["s"],
                "objective": "log(c) + log(d)",
                "constraints": [{"id": "floor", "expression": "s >= 0"}],
            }
        ],
        "equations": [
            {"id": "today", "expression": "c + s = 10"},
            {"id": "tomorrow", "expression": "d = s"},
        ],
    }


class PrivateDecisionWarnings(unittest.TestCase):
    def test_public_budgets_make_utility_constant_for_private_choice(self):
        models = {"base": saving()}
        before = deepcopy(models)
        with patch.object(system, "solve", side_effect=AssertionError):
            (note,) = warnings(models)
        for phrase in ("base/household", "s", "c、d", "equations", "controls", "constraints"):
            self.assertIn(phrase, note)
        self.assertEqual(models, before)
        demo = build_delivery(models, {"base_s": "base.solution.candidate.values.s"})
        # The model is reproducible; a warning has no power to reject it.
        self.assertEqual(verify_delivery(demo)["status"], "reproduced")
        self.assertEqual(demo["values"]["base_s"], 2)

    def test_substitution_and_private_budgets_are_both_valid_repairs(self):
        direct, private = saving(), saving()
        direct["agents"][0]["objective"] = "log(10-s) + log(s)"
        private["agents"][0]["controls"] = ["c", "d", "s"]
        private["agents"][0]["constraints"].extend(private["equations"])
        private["equations"] = []
        models = {"base": direct, "alt": private}
        self.assertEqual(warnings(models), [])
        sources = {n + "_s": n + ".solution.candidate.values.s" for n in models}
        for result in build_delivery(models, sources)["values"].values():
            self.assertAlmostEqual(result, 5)

    def test_traces_multiple_steps_and_ignores_check_only_equations(self):
        model = saving()
        model["agents"][0]["objective"] = "log(d)"
        model["equations"][1]["expression"] = "d = 3 + c"
        (note,) = warnings({"alt": model})
        self.assertIn("equations", note)
        model["equations"][1]["check_only"] = True
        model["equations"].append({"id": "given", "expression": "d = 4"})
        (note,) = warnings({"alt": model})
        self.assertNotIn("equations", note)
        self.assertIn("未通过私人", note)

    def test_no_warning_for_pinned_allocations_or_feasibility(self):
        fixed, bounds, feasible = saving(), saving(), saving()
        fixed["agents"][0]["constraints"] = [{"id": "quota", "expression": "s = 2"}]
        bounds["agents"][0]["constraints"].append({"id": "cap", "expression": "s <= 0"})
        feasible["agents"][0]["objective"] = "0"
        self.assertEqual(warnings({"x": fixed, "y": bounds, "z": feasible}), [])

    def test_no_warning_for_prices_taken_as_given_or_stationary_start(self):
        model = saving()
        model["agents"][0]["objective"] = "-(s-2)**2"
        self.assertEqual(warnings({"base": model, "production": example()}), [])

    def test_another_active_control_does_not_mask_an_unconnected_decision(self):
        model = saving()
        owner = model["agents"][0]
        owner["controls"] = ["s", "c"]
        owner["objective"] = "log(c) + log(d)"
        model["equations"] = [{"id": "future", "expression": "d = s"}]
        (note,) = warnings({"base": model})
        self.assertIn("household 的 s ", note)
        owner["constraints"].append({"id": "budget", "expression": "c + s = 10"})
        owner["objective"] = "log(c) + log(s)"
        self.assertEqual(warnings({"base": model}), [])

    def test_private_incentives_transmitted_across_several_constraints(self):
        model = saving()
        owner = model["agents"][0]
        owner["controls"] = ["s", "c", "d"]
        owner["objective"] = "log(d)"
        owner["constraints"].extend(model["equations"])
        model["equations"] = []
        self.assertEqual(warnings({"base": model}), [])

    def test_malformed_or_unrelated_models_are_left_to_existing_validation(self):
        broken = saving()
        broken["agents"][0]["objective"] = "log(unknown)"
        self.assertEqual(warnings({"broken": broken, "x": {"kind": "other"}}), [])
        self.assertEqual(warnings(None), [])
