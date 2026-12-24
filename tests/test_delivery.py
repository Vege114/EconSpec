"""Small offline checks on new deliveries. No archived submission is executed."""

import json
import unittest
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

from econspec import SpecError, call_tool, replay
from econspec.delivery import build_delivery, replay_records, review_delivery, verify_delivery
from econspec.jsonio import decode_json, encode_json
from tests.test_interfaces import cli

EXAMPLE = Path(__file__).resolve().parents[1] / "docs/delivery"


def sample(name):
    return decode_json((EXAMPLE / f"{name}.json").read_bytes())


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.d = build_delivery(**sample("plan"))
        self.receipt = sample("receipt")

    def test_solved_scenarios_and_named_or_ordered_records(self):
        expected = {"base": "run_model", "alt": "run_model"}
        self.assertEqual(replay(self.d)["records"], expected)
        self.d["record"] = list(self.d["record"].values())
        checked = verify_delivery(self.d, expected=self.receipt, task=sample("task"))
        self.assertTrue(checked["task_checked"] and checked["receipt_checked"])
        self.assertEqual(checked["records"], expected)
        self.assertAlmostEqual(checked["values"]["base_profit"], 8 * 3**0.5 - 6)
        self.assertEqual(checked["values"]["alt_profit"], 4)
        self.d["record"].reverse()
        with self.assertRaisesRegex(SpecError, "values.base_labor"):
            verify_delivery(self.d)

    def test_single_joint_record_and_decimal_transport(self):
        plan = sample("plan")
        model = plan["models"]["base"]
        model["variables"].append({"id": "extra", "start": 1, "lower": 0})
        model["objective"]["extra"] = {"sqrt": 8, "linear": -4}
        d = build_delivery(
            {"joint": model},
            {
                "base_labor": "joint.solution.candidate.values.labor",
                "alt_payroll": {
                    "op": "mul",
                    "args": [Decimal("4.0"), "joint.solution.candidate.values.extra"],
                },
            },
        )
        d["record"] = d["record"]["joint"]
        self.assertEqual(replay(d["record"])["status"], "reproduced")
        checked = verify_delivery(decode_json(encode_json(d).encode()))
        self.assertEqual(checked["values"], {"base_labor": 3, "alt_payroll": 4})
        self.assertFalse(checked["receipt_checked"])

    def test_legacy_stdout_has_records_but_no_automatic_source_credit(self):
        self.d.pop("sources")
        self.assertEqual(replay_records(self.d["record"])["status"], "records_replayed")
        with self.assertRaisesRegex(SpecError, "delivery.sources"):
            verify_delivery(self.d)
        with self.assertRaisesRegex(SpecError, "Use .* or a named object"):
            replay_records([self.d["record"]["alt"]])

    def test_second_record_and_every_reported_number_are_checked(self):
        alt = self.d["record"]["alt"]
        for path, replacement in (
            ("record.alt.tool", {"tool": "python"}),
            ("record.alt.result", {"result": {}}),
            ("record.alt.arguments.model", {"arguments": {"models": []}}),
        ):
            with self.subTest(path=path), self.assertRaises(SpecError) as err:
                verify_delivery(
                    {**self.d, "record": {**self.d["record"], "alt": {**alt, **replacement}}}
                )
            self.assertTrue(err.exception.path.startswith(path), err.exception.path)
        self.d["values"]["base_labor"] = 9
        with self.assertRaisesRegex(SpecError, "values.base_labor"):
            verify_delivery(self.d)

    def test_no_sign_flip_or_initial_guess_as_source(self):
        path = self.d["sources"]["base_labor"]
        self.d["sources"]["base_labor"] = {"op": "mul", "args": [path, 1e-12]}
        for value in (0, -3e-12, True):
            self.d["values"]["base_labor"] = value
            with self.assertRaisesRegex(SpecError, "values.base_labor"):
                verify_delivery(self.d)
        self.d["sources"]["base_labor"] = "base.solution.start.labor"
        with self.assertRaisesRegex(SpecError, "sources.base_labor"):
            verify_delivery(self.d)

    def test_receipt_task_and_reviewer_are_distinct_inputs(self):
        args = {"expected": self.receipt, "assessment": sample("review"), "task": sample("task")}
        self.assertEqual(review_delivery(self.d, **args)["status"], "accepted")
        args["assessment"]["source"] = "substituted"
        self.assertEqual(review_delivery(self.d, **args)["status"], "rejected")
        args["assessment"]["source"] = "unknown"
        self.assertEqual(review_delivery(self.d, **args)["status"], "needs_review")
        args["assessment"]["arm"] = "C"
        with self.assertRaisesRegex(SpecError, "certificate_required"):
            review_delivery(self.d, **args)
        with self.assertRaisesRegex(SpecError, "delivery.assessment"):
            verify_delivery({**self.d, "assessment": sample("review")})
        with self.assertRaisesRegex(SpecError, "claims"):
            verify_delivery({**self.d, "claims": []}, task=args["task"])
        with self.assertRaisesRegex(SpecError, "receipt.claims"):
            verify_delivery({**self.d, "claims": [False, True]}, expected=self.receipt)
        missing = deepcopy(self.d)
        for key in ("values", "sources"):
            del missing[key]["alt_payroll"]
        with self.assertRaisesRegex(SpecError, "alt_payroll"):
            verify_delivery(missing, task=args["task"])

    def test_cli_and_first_turn_tools(self):
        task = str(EXAMPLE / "task.json")
        guide = cli("delivery", "prompt", "--arm", "C", "--task", task)
        response = call_tool("delivery_instructions", {"arm": "C", "task": sample("task")})
        self.assertEqual(guide.stdout.strip(), response["instructions"])
        self.assertIn(sample("task")["prompt"], guide.stdout)
        built = cli("delivery", "build", str(EXAMPLE / "plan.json"))
        self.assertEqual(built.returncode, 0, built.stderr)
        result = cli(
            "delivery",
            "review",
            "-",
            "--task",
            task,
            "--receipt",
            str(EXAMPLE / "receipt.json"),
            "--assessment",
            str(EXAMPLE / "review.json"),
            data=built.stdout,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "accepted")
        bad = cli("delivery", "verify", "-", data='{"record": {}, "record": {}}')
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(json.loads(bad.stderr)["error"]["code"], "duplicate_key")
