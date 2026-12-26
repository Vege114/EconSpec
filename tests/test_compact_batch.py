"""Synthetic transport and worker checks, without credentials, network or submitted execution."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from econspec.delivery import build_delivery
from tests.test_delivery import sample
from tests.test_trial_session import QUESTION, message, response
from tests.test_trial_submission import RUN, parse
from tools import compact_batch as batch
from tools import compact_session as protocol
from tools import trial_budget as budget
from tools import trial_transport as wire


def assignment():
    return {"phase": "holdout", "system": "S2", "arm": "A", "id": QUESTION["id"], "run": RUN}


class CompactBatchTests(unittest.TestCase):
    def setUp(self):
        self.stages = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.stage = self.stages / "holdout"
        self.stage.mkdir()
        self.run_path = self.stage / "sessions" / RUN
        self.rows = [assignment()]

    def test_tools_and_first_turn(self):
        a, empty = protocol.treatment("A")
        b, manual = protocol.treatment("B")
        c, checked = protocol.treatment("C")
        self.assertFalse(empty)
        self.assertNotIn("build_delivery", a)
        self.assertNotIn("lean_request", b)
        self.assertIn("lean_request", c)
        self.assertIn("independent", checked["checks/independent.md"])
        self.assertIn("modeling/index.md", manual)
        self.assertNotIn("checks/lean.md", manual)
        for guide in (a, b, c):
            self.assertIn("空", guide)
            self.assertIn("预览", guide)

    def test_format_preview_does_not_grade_or_supply_reference(self):
        data = build_delivery(**sample("plan"))
        task = sample("task") | {"id": "test"}
        worker = {"status": "ok", "stdout": json.dumps(data)}
        preview = json.loads(protocol.preview(worker, task, "B")["stdout"])
        self.assertEqual(preview["preflight"], "format_ok_only")
        self.assertEqual(preview["claims"], data["claims"])
        self.assertNotIn("record", preview)
        self.assertEqual(data, json.loads(worker["stdout"]))
        fail = json.loads(protocol.preview(worker, task, "C")["stdout"])
        self.assertIn("preflight_error", fail)
        data["values"]["base_labor"] = 11111.0
        corrupt = worker | {"stdout": json.dumps(data)}
        self.assertIn("preflight_error", protocol.preview(corrupt, task, "B")["stdout"])
        other = {"status": "ok", "stdout": "inspection"}
        self.assertIs(protocol.preview(other, task, "A"), other)

    def test_a_only_standard_dictionary_and_agreement(self):
        data = {"values": {"synthetic": 1}, "claims": [True, None]}
        correct = protocol.check_output(data, QUESTION, "A", parsed=parse())
        self.assertTrue(correct["receipt_checked"])
        for wrong in (
            {"claims": [None, None]},
            {"values": {"synthetic": True}},
            {"record": {}},
            {"values": {"wrong": 1}},
            {"values": {"synthetic": 2}},
        ):
            with self.assertRaises(ValueError):
                protocol.check_output(data | wrong, QUESTION, "A", parsed=parse())

    def test_independence_claim_is_separate_from_numeric_replay(self):
        d = build_delivery(**sample("plan"))
        d.update(lean_request=None, independent={"base": {"a": 1e-8}, "alt": {"b": -2e-9}})
        self.assertEqual(protocol.check_extra(d), 1e-8)
        for bad in (
            False,
            {},
            None,
            {"residual": 1e-2},
            {"wrong": False},
            {"residual": float("nan")},
        ):
            d["independent"]["alt"] = bad
            self.assertEqual(protocol.check_output(d, sample("task"), "C")["status"], "reproduced")
            with self.assertRaises(ValueError):
                protocol.check_extra(d)

    def test_reservations_count_unknown_and_reopen_conservatively(self):
        ledger = batch.Account(self.stages, self.rows)
        hold = ledger.reserve(RUN, "e" * 64, 50)
        p = self.run_path / "turn-01"
        p.mkdir(parents=True)
        wire.write(p / "hold.json", hold)
        self.assertEqual(batch.Account(self.stages, self.rows).balance, hold["reserved_pico"])
        entry = ledger.settle(
            hold["ticket"],
            None,
            outcome="error",
            model=hold["model"],
            evidence_sha256="a" * 64,
            local_calls=0,
        )
        self.assertEqual(entry["basis"], "unknown")
        wire.write(p / "settled.json", {"settlement": entry})
        self.assertEqual(batch.Account(self.stages, self.rows).balance, hold["reserved_pico"])
        with patch.object(batch, "CAP", ledger.balance), self.assertRaises(budget.LimitExceeded):
            ledger.reserve(RUN, "d" * 64, 100)

    def test_journal_three_replays_and_resume_without_resubmitting(self):
        mock = Mock(return_value=(200, wire.encode(response(message()))))
        worker = {
            "status": "ok",
            "returncode": 0,
            "stdout": json.dumps({"values": {"synthetic": 1}, "claims": [True, None]}),
        }
        args = (
            self.stages,
            "holdout",
            self.rows,
            {QUESTION["id"]: QUESTION},
            {"A": protocol.treatment("A")},
            {},
            mock,
        )
        with patch.object(batch.trial_sandbox, "run_python", return_value=worker) as run:
            used = batch.collect(*args)
            self.assertEqual(batch.collect(*args), used)
            self.assertEqual(run.call_count, 3)
            self.assertEqual(mock.call_count, 1)
        self.assertTrue(batch.read(self.run_path / "result.json")["replay"])
        self.assertEqual(used, budget.estimate_pico(wire.PRICING, "S2", 100, 50))

    def test_transport_break_is_terminal_and_visible(self):
        sender = Mock(side_effect=ConnectionError("closed after send"))
        total = batch.collect(
            self.stages,
            "holdout",
            self.rows,
            {QUESTION["id"]: QUESTION},
            {"A": protocol.treatment("A")},
            {},
            sender,
        )
        self.assertEqual(sender.call_count, 1)
        self.assertEqual(total, budget.quote_pico(wire.PRICING, "S2", 16384))
        self.assertFalse(batch.read(self.run_path / "result.json")["replay"])
        self.assertEqual(batch.read(self.run_path / "receipt.json")["receipt_status"], "error")
