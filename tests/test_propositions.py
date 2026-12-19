"""Cross-model search, coverage, classification and saved witness checks."""

import json
import unittest
from fractions import Fraction
from pathlib import Path

from econspec import SpecError, call_tool, replay
from tests.test_interfaces import cli


def claim(name):
    return json.loads(
        (Path(__file__).resolve().parents[1] / "examples" / f"{name}_claim.json").read_text()
    )


class PropositionTests(unittest.TestCase):
    def test_privacy_counterexample(self):
        args = claim("privacy")
        result = call_tool("test_proposition", args)
        self.assertEqual(result["status"], "counterexample")
        for row, expected in zip(
            result["points"], [0.045222, 0.009205, -0.002809, -0.074001], strict=True
        ):
            self.assertAlmostEqual(row["gap"], expected, places=6)
        witness = result["witness"]
        self.assertEqual(witness["model"]["parameters"]["phi"], 0.004)
        for regime in ("planner", "market"):
            self.assertTrue(witness["checks"][regime]["valid"])
            self.assertEqual(
                call_tool(
                    "verify_data_compute",
                    {
                        "model": witness["model"],
                        "regime": regime,
                        "candidate": witness["solutions"][regime],
                    },
                ),
                witness["checks"][regime],
            )
        (root,) = result["boundaries"]
        self.assertAlmostEqual(root["estimate"], 0.003766107714, places=11)
        self.assertGreater(root["gaps"][0], 0)
        self.assertLess(root["gaps"][1], 0)
        self.assertLessEqual(root["width"], 1e-12)
        self.assertEqual(result["unsolved"], [])

    def test_transfer_and_quantifiers(self):
        args = claim("transfer")
        record = call_tool("export_proposition", args)
        result = record["result"]
        self.assertEqual(result["witness"]["gap"], "-2/75")
        self.assertAlmostEqual(result["boundaries"][0]["estimate"], 0.3, places=9)
        self.assertEqual(replay(record)["status"], "reproduced")
        record["result"]["witness"]["solutions"]["after"]["prices"]["x"] = "1"
        with self.assertRaises(SpecError) as ctx:
            replay(record)
        self.assertEqual(ctx.exception.path, "record.result.witness.solutions.after.prices.x")
        args["domain"]["values"] = ["1/2", "4/5"]
        self.assertEqual(call_tool("test_proposition", args)["status"], "no_counterexample_in_grid")
        args["comparison"].update(quantifier="exists", relation="lt")
        self.assertEqual(call_tool("test_proposition", args)["status"], "no_witness_in_grid")
        args["comparison"]["relation"] = "eq"
        args["domain"]["values"] = ["3/10", "1/2"]
        self.assertEqual(call_tool("test_proposition", args)["zero_samples"], ["3/10"])
        self.assertEqual(call_tool("test_proposition", args)["status"], "witness")

    def test_capacity_switch(self):
        result = call_tool("test_proposition", claim("capacity"))
        self.assertEqual(result["status"], "witness")
        (change,) = result["boundaries"]
        self.assertEqual(change["kind"], "branch_switch")
        self.assertEqual(change["branches"], ["binding", "slack"])
        self.assertLessEqual(abs(change["estimate"] - 1), 1e-7)
        self.assertEqual(result["points"][-1]["status"], "within_tolerance")
        self.assertIsNone(result["points"][-1]["holds"])

    def test_not_solved_or_too_close_never_counts_as_confirmed(self):
        args = claim("transfer")
        args["domain"].update(parameter="amount", values=[1, 5, 6])
        result = call_tool("test_proposition", args)
        self.assertEqual(result["status"], "undetermined")
        self.assertEqual(result["unsolved"][0]["error"]["code"], "infeasible_transfer")
        args = claim("privacy")
        args["comparison"]["tolerance"] = "0.1"
        self.assertEqual(call_tool("test_proposition", args)["status"], "undetermined")
        args = claim("transfer")
        args["domain"].update(values=["1/999999999999999989", "1/2"], precision="1e-17")
        result = call_tool("test_proposition", args)
        self.assertTrue(result["unresolved_intervals"])
        self.assertTrue(result["unsolved"])
        self.assertEqual(result["status"], "counterexample")

    def test_grid_contract(self):
        for key, value in (
            ("precision", 0),
            ("values", []),
            ("values", [0.1, 0.1]),
            ("values", [2, 1]),
            ("parameter", "unknown"),
        ):
            args = claim("privacy")
            args["domain"][key] = value
            with self.assertRaises(SpecError) as ctx:
                call_tool("test_proposition", args)
            self.assertEqual(ctx.exception.path, "domain." + key)
        args = claim("transfer")
        args["comparison"]["relation"] = "eq"
        args["comparison"]["left"] = "baseline"
        with self.assertRaises(SpecError):
            call_tool("test_proposition", args)

    def test_record_cli(self):
        for name in ("privacy", "transfer", "capacity"):
            result = cli("claim", f"examples/{name}_claim.json", "--record")
            self.assertEqual(result.returncode, 0, result.stderr)
            replayed = cli("replay", "-", data=result.stdout)
            self.assertEqual(replayed.returncode, 0, replayed.stderr)
            self.assertEqual(json.loads(replayed.stdout)["status"], "reproduced")
            saved = json.loads(result.stdout)
            self.assertGreater(Fraction(saved["result"]["precision"]), 0)
