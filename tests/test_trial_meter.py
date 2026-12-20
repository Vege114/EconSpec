"""Offline public accounting, fabricated commitments, inert replies and local tools."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, nullcontext
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from tests import test_trial_rerun as fixtures
from tests.test_trial_dispatch import respond
from tests.test_trial_session import call, response
from tests.trial_rehearsal import fake_worker, no_access
from tools import trial_meter as meter

dispatch, wire, budget = fixtures.dispatch, meter.wire, meter.budget


def _reply(raw, *, incoming=100, outgoing=50, reasoning=True):
    body = json.loads(respond(raw, 1)[1])
    body["id"] = "resp_PRIVATE_SENTINEL"
    body["usage"] = {
        "input_tokens": incoming,
        "output_tokens": outgoing,
        "total_tokens": incoming + outgoing,
        "private": "PRIVATE_SENTINEL",
    }
    if reasoning:
        body["usage"]["output_tokens_details"] = {"reasoning_tokens": outgoing // 2}
    return 200, wire.encode(body)


def _tool(raw, timeout):
    return 200, wire.encode(response(call("private-call-id"), model=json.loads(raw)["model"]))


def _timeout(raw, timeout):
    if len(json.loads(raw)["input"]) == 1:
        return _tool(raw, timeout)
    raise TimeoutError


def _stop(journal, turn, settle=wire.Journal.on_turn):
    settle(journal, turn)
    return "error"


class MeterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        public, frozen = root / "synthetic.json", root / "freeze.json"
        protocol = meter.protocol
        commitments = wire.write(
            public,
            {
                "schema": "econspec.holdout.commitments.v2",
                "algorithm": "sha256",
                "counts": protocol.COUNTS,
                "families": protocol.FAMILIES,
                "items": [
                    {
                        "id": f"H{i:016x}",
                        "question": f"{2 * i:064x}",
                        "reference": f"{2 * i + 1:064x}",
                    }
                    for i in range(360)
                ],
            },
        )
        wire.write(
            frozen,
            {
                "tag": "v2.6.0",
                "git": "a" * 40,
                "wheel_sha256": "c" * 64,
                "python": "synthetic",
            },
        )
        for module, name, value in (
            (protocol, "PUBLIC", public),
            (dispatch, "FREEZE", frozen),
            (dispatch, "COMMITMENTS", commitments),
            (wire, "Responses", no_access),
            (dispatch.proof, "check_certificate", no_access),
        ):
            cls.enterClassContext(patch.object(module, name, value))
        study = cls.study = fixtures.RerunTests()
        cls.addClassCleanup(study.doCleanups)
        study.setUp()
        cls.path = study.study / "ledger.sqlite"
        cls.options = {
            "study": study.study,
            "registration_sha256": study.expected,
            "eligibility": study.flags,
        }
        with cls().assertRaisesRegex(ValueError, "Incomplete"):
            meter.export(**cls.options, ledger_tip=study.ledger.fingerprint)

        # Speed up construction only. The complete export below uses the original
        # read-only ledger verifier, reconstruction and first receipt checks.
        with (
            closing(sqlite3.connect(cls.path)) as db,
            patch.object(study.ledger, "_transaction", lambda: nullcontext(db)),
            patch.object(wire.os, "fsync", lambda _: None),
            patch.object(dispatch.sandbox, "run_python", fake_worker),
        ):
            with cls().assertRaises(RuntimeError):
                study.deliver(0, _timeout)
            study.deliver(1, lambda raw, _: _reply(raw, incoming=272000))
            with cls().assertRaises(RuntimeError):
                study.deliver(2, lambda *_: (429, b"PRIVATE_SENTINEL"))
            study.deliver(3, lambda raw, _: _reply(raw, incoming=272001, outgoing=0))
            with cls().assertRaises(RuntimeError):
                study.deliver(
                    4,
                    lambda raw, _: (
                        200,
                        wire.encode(
                            {
                                "model": json.loads(raw)["model"],
                                "usage": {"output_tokens": 5},
                            }
                        ),
                    ),
                )
            with patch.object(wire.Journal, "on_turn", _stop):
                study.deliver(5, _tool)

            def overlap(raw, timeout):
                study.deliver(9)
                return _reply(raw, reasoning=False)

            study.deliver(6, overlap)
            for i in range(7, 2160):
                if i != 9:
                    study.deliver(i)
            db.commit()

        audit = study.ledger.audit()
        cls.options["ledger_tip"] = audit["summary"]["tip"]
        before = cls.path.read_bytes()
        cls.data = meter.export(**cls.options)
        cls.inputs = {
            "registration": fixtures.batch._object(study.study / "registration.json"),
            "plan": study.plan,
            "ledger_tip": cls.options["ledger_tip"],
            "audits": budget.review_costs(audit),
            "receipts": [
                fixtures.batch._object(study.sessions / r["run"] / "receipt.json")
                for r in study.plan
            ],
        }
        cls.ledger = audit["summary"]
        cls().assertEqual(cls.path.read_bytes(), before)
        study.worker.assert_not_called()
        study.blocked.assert_not_called()

    def test_complete_export_and_public_verification_without_local_files(self):
        raw = wire.encode(self.data)
        for forbidden in (
            b"PRIVATE_SENTINEL",
            b"private-call-id",
            b"program",
            b"environment",
            b"instructions",
            b"received_at",
            b"encrypted_content",
            str(self.study.root).encode(),
            dispatch.EXAMPLE["prompt"].encode(),
        ):
            self.assertNotIn(forbidden, raw)
        with (
            patch.object(sqlite3, "connect", no_access),
            patch.object(Path, "read_bytes", no_access),
        ):
            result = meter.verify(json.loads(raw), **self.inputs)
        all_rows = result["overall"]
        self.assertEqual(result["committed_usd"], self.ledger["committed_usd"])
        self.assertEqual(result["available_usd"], self.ledger["available_usd"])
        self.assertEqual(all_rows["metered_usd"], self.ledger["metered_usd"])
        self.assertEqual(all_rows["unknown_reserved_usd"], self.ledger["unknown_usd"])
        self.assertEqual((all_rows["sessions"], all_rows["requests"]), (2160, 2161))
        self.assertEqual((all_rows["unknown_requests"], all_rows["unknown_sessions"]), (3, 3))
        self.assertEqual(all_rows["local_calls"], 2)
        self.assertEqual(all_rows["missing_reasoning_tokens"], 4)
        self.assertEqual(all_rows["observed_reasoning_tokens"], 25 * (2161 - 4 - 1))
        for key in ("usd", "input_tokens", "output_tokens", "reasoning_tokens"):
            self.assertIsNone(all_rows[key])
        for arm in "ABC":
            self.assertEqual(result["by_arm"][arm]["sessions"], 720)
            for system in ("S1", "S2"):
                self.assertEqual(result["by_system"][system]["sessions"], 1080)
                self.assertEqual(result["by_system_arm"][system][arm]["sessions"], 360)
        self.assertEqual(self.data["turns"][1]["error"], "timeout")
        self.assertIsNone(self.data["turns"][1]["http_status"])
        self.assertEqual(self.data["turns"][3]["http_status"], 429)
        self.assertEqual(self.data["turns"][4]["reasoning_tokens"], 0)
        self.assertIsNone(self.inputs["audits"][0]["cost"]["usd"])
        self.assertIsNotNone(self.inputs["audits"][5]["cost"]["usd"])

    def test_collection_balances_and_published_prefixes(self):
        costs = meter.verify(self.data, **self.inputs)
        reg = dict(self.inputs["registration"], probes={"example": {"charge_pico": 0}})
        tip = reg["ledger_sha256"]
        # The first conversation finishes a tool call before the timeout.
        for event in self.data["events"][:4]:
            tip = budget._hash(tip + budget._json(event))
        checkpoint = {
            "last_tip": tip,
            "closed": 1,
            "measured_usd": budget._usd(self.data["events"][1]["charge_pico"]),
            "unverified_usd": budget._usd(self.data["events"][2]["reserved_pico"]),
            "held_usd": "0",
        }
        record = {
            "schema": "econspec.study.collection.v2",
            "registration_sha256": self.data["registration_sha256"],
            "ledger_tip": self.data["ledger_tip"],
            "scheduled": 2160,
            "closed": 2160,
            "pending": 0,
            "held_usd": "0",
            "breach_usd": "0",
            "cap_usd": costs["cap_usd"],
            "metered_usd": self.ledger["metered_usd"],
            "unverified_max_usd": self.ledger["unknown_usd"],
            "uncommitted_usd": self.ledger["available_usd"],
            "preflight_cap_usd": "3",
            "preflight_estimate_usd": "0",
            "stops": [checkpoint],
            "unconfirmed": [{"http": x, "n": 1} for x in ("no_http", 429, 200)],
        }
        meter.check_collection(self.data, reg, costs, record)
        for change in (
            {"stops": [checkpoint, checkpoint]},
            {"stops": [dict(checkpoint, measured_usd="1")]},
            {"stops": [dict(checkpoint, closed=2)]},
            {"stops": [dict(checkpoint, last_tip="0" * 64)]},
            {"preflight_estimate_usd": "0.1"},
            {"unverified_max_usd": "0"},
            {"unconfirmed": [{"http": "no_http", "n": 3}]},
        ):
            with self.assertRaises(ValueError):
                meter.check_collection(self.data, reg, costs, record | change)

    def test_incomplete_or_tampered_private_archive_fails_closed(self):
        with self.assertRaises(ValueError):
            meter.export(**dict(self.options, ledger_tip="0" * 64))
        with self.assertRaises(ValueError):
            meter.export(**dict(self.options, registration_sha256="0" * 64))
        folder = self.study.sessions / self.study.plan[0]["run"]
        path = folder / "turn-01" / "response.bin"
        raw = path.read_bytes()
        try:
            path.write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                meter.export(**self.options)
        finally:
            path.write_bytes(raw)

    def test_public_chain_turn_indices_and_independent_tip(self):
        for key, value in (
            ("events", self.data["events"][:-2]),
            ("turns", self.data["turns"][::-1]),
            ("registration_sha256", "a" * 64),
            ("ledger_tip", "a" * 64),
            ("unsafe", "payload"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                meter.verify({**self.data, key: value}, **self.inputs)
        for field, value in (
            ("reasoning_tokens", 51),
            ("reasoning_tokens", True),
            ("ticket", "f" * 32),
            ("error", "private"),
            ("http_status", "200"),
            ("raw", "payload"),
        ):
            turns = self.data["turns"].copy()
            turns[0] = dict(turns[0], **{field: value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                changed = dict(self.data, turns=turns, turns_sha256=meter.review.digest(turns))
                meter.verify(changed, **self.inputs)
        events = self.data["events"].copy()
        events[0] = dict(events[0], time_ns=events[0]["time_ns"] + 1)
        with self.assertRaisesRegex(ValueError, "endpoint"):
            meter.verify(dict(self.data, events=events), **self.inputs)

    def test_semantic_checks_reject_malformed_events_before_chain_endpoint(self):
        usage = self.data["events"][1]["usage"]
        for i, changes in (
            (0, {"request_sha256": "untrusted"}),
            (0, {"reserved_pico": 1}),
            (0, {"model": "unregistered"}),
            (0, {"max_output_tokens": 15}),
            (1, {"model": "private"}),
            (1, {"charge_pico": 0}),
            (1, {"basis": "unknown"}),
            (1, {"local_calls": True}),
            (1, {"local_calls": 33}),
            (1, {"error": "unsafe"}),
            (1, {"usage": dict(usage, private="unsafe")}),
            (1, {"usage": dict(usage, input_tokens=True)}),
            (1, {"usage": dict(usage, cached_tokens=1)}),
            (2, {"max_output_tokens": 16384}),
            (3, {"delta": -1}),
        ):
            events = self.data["events"].copy()
            events[i] = dict(events[i], **changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError) as caught:
                meter.verify(dict(self.data, events=events), **self.inputs)
            self.assertNotIn("endpoint", str(caught.exception))

    def test_reject_wrong_plan_audit_cost_and_receipt(self):
        for key in ("plan", "audits", "receipts"):
            rows = self.inputs[key].copy()
            rows[0] = rows[-1]
            with self.subTest(key=key), self.assertRaises(ValueError):
                meter.verify(self.data, **{**self.inputs, key: rows})
        changes = ((0, "usd", 0), (1, "input_tokens", 0), (3, "output_tokens", False))
        for index, key, value in changes:
            rows = self.inputs["audits"].copy()
            rows[index] = deepcopy(rows[index])
            rows[index]["cost"][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "cost"):
                meter.verify(self.data, **dict(self.inputs, audits=rows))
        receipts = self.inputs["receipts"].copy()
        receipts[5] = dict(receipts[5], source_sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "Receipt"):
            meter.verify(self.data, **dict(self.inputs, receipts=receipts))

    def test_breach_locks_budget_without_reporting_a_billed_amount(self):
        events = self.data["events"].copy()
        hold, settle = events[-2:]
        events[-1] = dict(
            settle,
            usage=dict(settle["usage"], cached_tokens=1),
            outcome="error",
            basis="breach",
            charge_pico=hold["reserved_pico"],
            delta=0,
        )
        digest = self.ledger["fingerprint"]
        for e in events:
            digest = budget._hash(digest + budget._json(e))
        projected = dict(self.data, events=events, ledger_tip=digest)
        audits = self.inputs["audits"].copy()
        audits[-1] = deepcopy(audits[-1])
        audits[-1]["cost"]["usd"] = None
        result = meter.verify(
            projected, **dict(self.inputs, ledger_tip=digest, audits=audits, receipts=None)
        )
        self.assertTrue(result["locked"])
        self.assertEqual(result["available_usd"], "0")
        self.assertEqual(result["overall"]["breach_requests"], 1)
        self.assertEqual(
            result["overall"]["breach_reserved_usd"], budget._usd(hold["reserved_pico"])
        )
        self.assertIsNone(result["overall"]["usd"])

    def test_many_expensive_settlements_exhaust_the_cap_before_next_request(self):
        events = deepcopy(self.data["events"])
        holds = {}
        for e in events:
            if e["kind"] == "reserve":
                holds[e["ticket"]] = e
            if e.get("basis") == "metered":
                hold = holds[e["ticket"]]
                usage = e["usage"]
                usage["input_tokens"] = budget.LUNA_CONTEXT - usage["output_tokens"]
                system = next(k for k, m in wire.SYSTEMS.items() if m["model"] == e["model"])
                cost = budget.estimate_pico(
                    wire.PRICING, system, usage["input_tokens"], usage["output_tokens"]
                )
                e.update(charge_pico=cost, delta=cost - hold["reserved_pico"])
        with self.assertRaisesRegex(ValueError, "insufficient budget"):
            meter.verify(dict(self.data, events=events), **self.inputs)

    def test_ledger_links_override_tied_and_reversing_clocks(self):
        original = [
            {"time_ns": 100, "value": 1},
            {"time_ns": 100, "value": 2},
            {"time_ns": 95, "value": 3},
        ]
        head = prev = "e" * 64
        history = {head}
        for event in original:
            prev = budget._hash(prev + budget._json(event))
            history.add(prev)
        ledger = {
            "summary": {"fingerprint": head},
            "sessions": [{"events": [e]} for e in reversed(original)],
        }
        self.assertEqual(list(meter._chronology(ledger, history)), original)
        history.remove(prev)
        with self.assertRaisesRegex(ValueError, "ledger order"):
            list(meter._chronology(ledger, history))
