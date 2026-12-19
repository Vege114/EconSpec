"""Small, independent controls for the high-precision policy audit."""

import json
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from econspec import choice, policy, regions
from econspec import data_compute as dc
from econspec.controls import policy_audit as audit

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def small_grid():
    spec = json.loads((EXAMPLES / "policy_regions.json").read_bytes())
    spec["axes"][0]["values"] = ["1/5", 0.65, 0.9]
    spec["axes"][1]["values"] = [0.1, 0.65, 0.8]
    return {**spec, "precision": 0.1, "budget": 0.1}


class IndependentPolicyAudit(unittest.TestCase):
    def test_welfare_and_fiscal_thresholds_and_large_subsidies(self):
        with (
            patch.object(policy, "solve", side_effect=AssertionError),
            patch.object(dc, "solve", side_effect=AssertionError),
        ):
            base = audit.reference({})
            self.assertGreater(audit.reference({}, "0.60088769")["W"], base["W"])
            self.assertLess(audit.reference({}, "0.60088770")["W"], base["W"])
            for p, left, right in (
                ({}, "0.26090110", "0.26090111"),
                ({"eta1": 0.78, "eta2": 0.55, "chi_c": 0.17}, "0.1534600259", "0.1534600260"),
            ):
                self.assertLess(audit.reference(p, left)["tax"], Decimal("0.2"))
                self.assertGreater(audit.reference(p, right)["tax"], Decimal("0.2"))
            self.assertGreater(audit.reference({}, "0.95")["tax"], 4)
            self.assertLess(audit.reference({}, "0.99")["tax"], 4)
        for rate in ("1/4", "0.95", "0.99", "0.9999"):
            control = audit.reference({}, rate)
            self.assertLessEqual(control["residual"], Decimal("1e-44"))
            actual = policy.solve(dc.Parameters(), rate)
            for key in ("W", "d", "c", "K_c2", "w", "subsidy"):
                self.assertAlmostEqual(actual[key], float(control[key]), delta=1e-10)

    def test_recount_grid_and_detect_displaced_points(self):
        spec = small_grid()
        raw = regions.run(spec)
        with (
            patch.object(policy, "solve", side_effect=AssertionError),
            patch.object(dc, "solve", side_effect=AssertionError),
        ):
            report = audit.audit_regions(spec, raw)
        self.assertEqual(report["status"], "matched")
        self.assertEqual(report["checked"], 9)
        self.assertLess(report["max_absolute_error"], 1e-12)
        self.assertEqual(
            report["joint_improvements"], {"closer_to_planner": 3, "higher_quantity": 2}
        )
        raw["points"][0]["coordinates"]["eta1"] = 0.25
        raw["points"][1]["joint"] = not raw["points"][1]["joint"]
        report = audit.audit_regions(spec, raw)
        self.assertEqual(report["status"], "mismatch")
        self.assertIn("points[0].coordinates.eta1", report["mismatches"])
        self.assertIn("points[1].joint", report["mismatches"])

    def test_incomplete_is_never_a_match(self):
        spec = small_grid()
        raw = regions.run(spec)
        raw["points"][0].update(status="unsolved", error={"code": "numeric_range"})
        with patch.object(audit, "reference", side_effect=ArithmeticError("simulated")):
            report = audit.audit_regions(spec, raw)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["checked"], 0)
        self.assertEqual(len(report["unsolved"]), 9)
        self.assertEqual(report["unsolved"][0]["source"], "reported")
        self.assertEqual(report["unsolved"][1]["source"], "decimal")

    def test_choice_cases_prices_and_feasible_side_of_budget(self):
        spec = json.loads((EXAMPLES / "budget_choice.json").read_bytes())
        raw = choice.run(spec)
        with (
            patch.object(policy, "solve", side_effect=AssertionError),
            patch.object(dc, "solve", side_effect=AssertionError),
        ):
            report = audit.audit_choice(spec, raw)
        self.assertEqual(report["status"], "matched")
        self.assertLess(report["max_absolute_error"], 1e-12)
        self.assertAlmostEqual(report["rates"]["nominal"], 0.26090110, delta=1e-7)
        self.assertAlmostEqual(report["rates"]["robust"], 0.153460026, delta=1e-7)
        raw["robust"]["candidate"]["cases"][2]["candidate"]["tax"] = 0
        raw["grid"][0]["cases"][0]["status"] = "infeasible"
        crossing = next(r for r in raw["nominal"]["refinements"] if r["kind"] == "budget")
        crossing["upper"] = crossing["lower"]
        report = audit.audit_choice(spec, raw)
        self.assertEqual(report["status"], "mismatch")
        self.assertIn("robust.candidate.cases[2].candidate.tax", report["mismatches"])
        self.assertIn("grid[0].cases[0].status", report["mismatches"])
        self.assertTrue(any(s.endswith(".crossing") for s in report["mismatches"]))
