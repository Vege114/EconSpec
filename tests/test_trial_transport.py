"""Transport tests use only synthetic bytes. They never connect to the Internet."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.test_trial_session import QUESTION, WORKER, call, message, response
from tests.test_trial_submission import encoded
from tools import protocol_v2 as protocol
from tools import trial_budget as budget
from tools import trial_manual
from tools import trial_session as session
from tools import trial_transport as transport


class TrialTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = protocol.schedule(protocol.item_ids(protocol.read(protocol.PUBLIC)), bytes(32))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.ledger = budget.Budget.create(
            self.directory / "ledger.db", self.plan, transport.PRICING
        )
        self.row = self.plan[0]
        self.model = transport.SYSTEMS[self.row["system"]]["model"]
        self.send = Mock()
        self.journal = transport.Journal(
            self.directory, self.row, self.ledger, self.send, time.monotonic() + 1200
        )

    def ask(self):
        arm = self.row["arm"]
        result = session.run_session(
            model=self.model,
            arm=arm,
            question={**QUESTION, "id": self.row["id"]},
            request=self.journal.request,
            python=lambda source: self.journal.log_local("python", source, WORKER),
            documents=trial_manual.build_manual(arm)[0],
            lean=Mock() if arm == "C" else None,
            on_turn=self.journal.on_turn,
        )
        return self.journal.close(result)

    def test_in_order_exchange_and_bytes(self):
        responses = [
            transport.encode(response(call(), model=self.model)),
            b" "
            + transport.encode(response(message(encoded(id=self.row["id"])), model=self.model))
            + b"\n",
        ]

        def deliver(body, timeout):
            self.assertGreater(timeout, 0)
            self.assertGreater(float(self.ledger.audit()["summary"]["held_usd"]), 0)
            index = self.send.call_count
            folder = self.directory / f"turn-{index:02}"
            self.assertEqual((folder / "request.json").read_bytes(), body)
            self.assertFalse((folder / "response.bin").exists())
            return 200, responses[index - 1]

        self.send.side_effect = deliver
        receipt = self.ask()
        self.assertEqual(receipt["receipt_status"], "submitted")
        self.assertEqual(receipt["source_sha256"], transport.digest(responses[1]))
        self.assertEqual((self.directory / "turn-02/response.bin").read_bytes(), responses[1])
        self.assertEqual(json.loads((self.directory / "receipt.json").read_bytes()), receipt)
        audit = self.ledger.audit()
        self.assertEqual(audit["sessions"][0]["output_tokens"], 100)
        self.assertEqual(audit["summary"]["held_usd"], "0")
        self.assertFalse(self.journal.halt)
        with self.assertRaises(FileExistsError):
            transport.write(self.directory / "receipt.json", b"overwrite")

    def test_no_network_on_modified_conditions(self):
        arm = self.row["arm"]
        base = session._configure(
            self.model,
            arm,
            QUESTION,
            trial_manual.build_manual(arm)[0],
            Mock() if arm == "C" else None,
        )
        payload = dict(base, input=[], max_output_tokens=100, tool_choice="auto")
        transport.validate_request(payload, self.model, arm)
        for field, value in [
            ("store", True),
            ("service_tier", "priority"),
            ("tools", [{"type": "web_search"}]),
            ("input", [{"prompt_cache_breakpoint": {}}]),
            ("max_output_tokens", 20000),
            ("model", "unknown"),
        ]:
            with self.assertRaises(ValueError):
                self.journal.request({**payload, field: value})
        self.send.assert_not_called()

    def test_timeout_blocks_redispatch_and_keeps_hold(self):
        self.send.side_effect = TimeoutError("private service detail")
        self.assertEqual(self.ask()["receipt_status"], "timeout")
        self.send.assert_called_once()
        self.assertTrue(self.journal.halt)
        self.assertGreater(float(self.ledger.audit()["summary"]["unknown_usd"]), 0)
        self.assertNotIn(
            b"private service detail", (self.directory / "turn-01/failure.json").read_bytes()
        )
        with self.assertRaises(budget.LimitExceeded):
            self.journal.request({})

    def test_first_malformed_delivery_is_retained(self):
        self.send.return_value = (200, transport.encode(response(message("{"), model=self.model)))
        receipt = self.ask()
        self.assertIsNone(receipt["answer"])
        self.assertEqual(receipt["receipt_status"], "invalid")
        self.assertFalse(self.journal.halt)
        self.send.assert_called_once()

    def test_non_200_does_not_follow_or_retry(self):
        self.send.return_value = (307, b"{}")
        self.assertEqual(self.ask()["receipt_status"], "error")
        self.assertTrue(self.journal.halt)
        self.send.assert_called_once()

    def test_null_response_model_cannot_release_hold(self):
        self.send.return_value = (200, transport.encode(response(call(), model=None)))
        self.assertEqual(self.ask()["receipt_status"], "error")
        self.assertTrue(self.journal.halt)
        audit = self.ledger.audit()
        self.assertTrue(audit["summary"]["locked"])
        hold, settle = audit["sessions"][0]["events"]
        self.assertEqual(settle["basis"], "breach")
        self.assertEqual(settle["charge_pico"], hold["reserved_pico"])
        self.assertEqual(settle["local_calls"], 0)
        self.send.assert_called_once()

    def test_hidden_cache_writes_stop_before_tool_execution(self):
        reply = response(call(), model=self.model)
        reply["usage"]["input_tokens_details"] = {
            "cache_write_tokens_details": {"ttl_12h_tokens": 5}
        }
        self.send.return_value = (200, transport.encode(reply))
        self.assertEqual(self.ask()["receipt_status"], "error")
        audit = self.ledger.audit()
        self.assertTrue(audit["summary"]["locked"])
        self.assertEqual(audit["sessions"][0]["events"][1]["local_calls"], 0)
        self.assertEqual(self.journal.tool_count, 0)
        self.send.assert_called_once()

    def test_late_tool_settlement_writes_receipt(self):
        self.send.return_value = (200, transport.encode(response(call(), model=self.model)))
        with patch.object(budget.time, "time_ns", side_effect=[0, budget.WINDOW_NS]):
            receipt = self.ask()
        self.assertEqual(receipt["receipt_status"], "timeout")
        self.assertEqual(self.ledger.audit()["sessions"][0]["state"], "timeout")
        self.assertTrue((self.directory / "session.json").is_file())
        self.send.assert_called_once()

    def test_deadline_stops_before_unreserved_followup(self):
        def expire(_body, _timeout):
            self.journal.deadline = time.monotonic() - 1
            return 200, transport.encode(response(call(), model=self.model))

        self.send.side_effect = expire
        self.assertEqual(self.ask()["receipt_status"], "timeout")
        self.assertTrue((self.directory / "stop.json").is_file())
        self.assertFalse((self.directory / "turn-02").exists())
        self.assertEqual(self.ledger.audit()["sessions"][0]["state"], "timeout")
        self.send.assert_called_once()

    def test_fixed_https_origin_and_no_secret_in_exceptions(self):
        sentinel = "dummy.local.value"
        with patch("http.client.HTTPSConnection") as connection:
            c = connection.return_value
            r = c.getresponse.return_value
            r.status = 200
            r.read.return_value = b'{"data":[{"id":"gpt-6-luna"}]}'
            client = transport.Responses(sentinel)
            self.assertEqual(client.available(), {"S1": False, "S2": True})
            self.assertEqual(connection.call_args.args, ("api.openai.com", 443))
            self.assertEqual(c.request.call_args.args[:2], ("GET", "/v1/models"))
            r.read.return_value = sentinel.encode()
            with self.assertRaisesRegex(ValueError, "credential") as ctx:
                client.send(b"{}", 30)
            self.assertNotIn(sentinel, str(ctx.exception))
            self.assertEqual(c.request.call_args.args[:2], ("POST", "/v1/responses"))
            self.assertEqual(c.close.call_count, 2)
