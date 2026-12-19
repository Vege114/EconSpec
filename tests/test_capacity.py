"""Analytic equilibrium checks and the distinction between equalities and constraints."""

import json
from fractions import Fraction
from itertools import product
from math import sqrt
from pathlib import Path
from unittest import TestCase

from econspec import call_tool, replay
from econspec.data_compute import Parameters
from tests.test_interfaces import cli

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class EquilibriumTests(TestCase):
    def test_switch_precision_is_not_the_kkt_tolerance(self):
        claim = json.loads((EXAMPLES / "capacity_claim.json").read_text())
        claim["domain"].update(values=[0.9, 1.1], precision="1e-12")
        report = call_tool("test_proposition", claim)
        (change,) = report["boundaries"]
        self.assertLessEqual(Fraction(change["lower"]), 1)
        self.assertGreater(Fraction(change["upper"]), 1)
        self.assertLessEqual(change["width"], 1e-12)
        self.assertTrue(change["resolved"])
        claim["domain"]["precision"] = "1e-17"
        too_fine = call_tool("test_proposition", claim)
        self.assertFalse(too_fine["boundaries"])
        self.assertEqual(too_fine["unresolved_intervals"][0]["kind"], "branch_switch")

    def test_tiny_excess_capacity_does_not_erase_a_positive_shadow(self):
        model = json.loads((EXAMPLES / "capacity.json").read_text())
        model["parameters"].update(time=0.00300000003, productivity=1000, capacity=0.001)
        solution = call_tool("solve_equilibrium", {"model": model})
        q = solution["candidate"]
        self.assertEqual(q["labor"], 0.001)
        self.assertAlmostEqual(q["shadow"], 0.00023717082, places=10)
        self.assertTrue(solution["checks"]["valid"])
        for field, value in [("labor", 0.00100000001), ("shadow", 0), ("shadow", q["shadow"] / 2)]:
            altered = {**q, field: value}
            self.assertFalse(
                call_tool("verify_capacity", {"model": model, "candidate": altered})["valid"]
            )

    def test_supported_extremes(self):
        model = json.loads((EXAMPLES / "capacity.json").read_text())
        for t, share, a, k in product(
            (0.001, 1, 10, 1000), (0.001, 0.5, 0.999), (0.001, 1, 1000), (0.001, 1, 1000)
        ):
            with self.subTest(t=t, share=share, a=a, k=k):
                model["parameters"].update(
                    time=t, consumption_share=share, productivity=a, capacity=k
                )
                result = call_tool("solve_equilibrium", {"model": model})
                self.assertTrue(result["checks"]["valid"])
                self.assertLessEqual(result["candidate"]["labor"], k)
                self.assertTrue(result["checks"]["household"]["valid"])
                self.assertTrue(result["checks"]["firm"]["valid"])

    def test_decentralization(self):
        model = json.loads((EXAMPLES / "capacity.json").read_text())
        for share in (0.2, 0.5, 0.7):
            natural = 3 * share / (2 - share)
            for cap in (0.01, 0.25, natural, 1.5, 4):
                with self.subTest(share=share, capacity=cap):
                    model["parameters"].update(capacity=cap, consumption_share=share)
                    result = call_tool("solve_equilibrium", {"model": model})
                    self.assertTrue(result["converged"])
                    self.assertTrue(result["checks"]["valid"])
                    self.assertEqual(result["capacity_binding"], cap <= natural)
                    labor = min(cap, natural)
                    wage = (1 - share) / share * 2 * sqrt(labor) / (3 - labor)
                    values = result["candidate"]
                    self.assertAlmostEqual(values["labor"], labor)
                    self.assertAlmostEqual(values["wage"], wage)
                    self.assertAlmostEqual(values["shadow"], 1 / sqrt(labor) - wage)
                    self.assertAlmostEqual(values["shadow"] * (cap - labor), 0)
                    self.assertLess(result["checks"]["max_residual"], 1e-8)
                    values["shadow"] += 0.1
                    rejected = call_tool("verify_capacity", {"model": model, "candidate": values})
                    self.assertFalse(rejected["valid"])
                    self.assertFalse(rejected["firm"]["valid"])
                    self.assertTrue(rejected["household"]["valid"])

    def test_export_verify_and_cli(self):
        for name in ("capacity", "optimization_consumer", "optimization_firm"):
            args = {"model": json.loads((EXAMPLES / (name + ".json")).read_text())}
            self.assertTrue(call_tool("validate_model", args)["valid"])
            record = call_tool("export_experiment", args)
            action = "verify_capacity" if name == "capacity" else "verify_optimization"
            checked = call_tool(
                action, {**args, "candidate": record["result"]["solution"]["candidate"]}
            )
            self.assertTrue(checked["valid"])
            self.assertEqual(replay(record)["status"], "reproduced")
            run = cli("export", f"examples/{name}.json")
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(cli("replay", "-", data=run.stdout).returncode, 0)

    def test_paper_branches(self):
        def rows(name, p, **settings):
            inputs = {"scenario": {"kind": name, "model": p.to_dict(), "settings": settings}}
            report = call_tool("audit_branches", inputs)
            self.assertEqual(
                replay({"tool": "audit_branches", "arguments": inputs, "result": report})["status"],
                "reproduced",
            )
            return report["branches"]

        cases = rows("resale", Parameters())
        self.assertTrue(cases["production"]["tests"]["equalities"])
        self.assertEqual(cases["production"]["failed"], ["price"])
        self.assertEqual(cases["mixed"]["status"], "passed_checks")
        settings = {"beta": 0.5, "zeta1": 0.5, "zeta2": 0.5}
        base = rows("synthesis", Parameters(), **settings)
        self.assertEqual(base["compute"]["failed"], ["branch_condition"])
        changed = rows("synthesis", Parameters(chi_c=0.5, chi_s=0.5), **settings)
        self.assertTrue(changed["both"]["tests"]["equalities"])
        self.assertEqual(changed["both"]["failed"], ["price"])
        self.assertEqual(changed["compute"]["status"], "passed_checks")
