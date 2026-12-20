"""Full schedules, public opaque IDs and fabricated replies. Never touch live files."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.test_trial_session import call, message, response
from tests.test_trial_submission import encoded
from tools import trial_dispatch as dispatch

wire = dispatch.wire


def respond(raw, timeout):
    payload = json.loads(raw)
    item = json.loads(payload["input"][0]["content"])
    return 200, wire.encode(response(message(encoded(id=item["id"])), model=payload["model"]))


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.path = self.root / "study"
        self.probes = self.root / "probes"
        self.engine = {"B": "/synthetic/one", "C": "/synthetic/two"}
        self.qualification = Mock(
            return_value={"eligible.json": "synthetic", "review.json": "synthetic"}
        )
        self.stubs = []
        for fn, func in (
            ("runtime", Mock(return_value={"host": "test"})),
            ("_prerequisites", self.qualification),
            ("dispatch_locks", lambda: {"synthetic": "test"}),
            ("question", lambda name, locks: {**dispatch.EXAMPLE, "id": name}),
        ):
            replace = patch.object(dispatch, fn, func)
            replace.start()
            self.addCleanup(replace.stop)
        for tag in dispatch.design.SYSTEMS:
            data = dispatch.probe(self.probes, tag, respond)
            self.assertTrue(data["ok"])
        self.checks = dispatch.qualified(self.probes)
        with patch.object(dispatch.os, "urandom", return_value=bytes(range(32))) as randomness:
            self.pin = dispatch.prepare(self.path, self.engine, "wheel", self.checks)
            randomness.assert_called_once_with(32)
        self.ledger = dispatch.budget.Budget(self.path / "ledger.sqlite")
        self.plan, self.locks = dispatch._schedule(self.path, False)

    def test_registration_recreates_exactly_once_and_hides_contents(self):
        self.assertEqual(len(self.plan), 2160)
        self.assertEqual((self.path / "seed.bin").read_bytes(), bytes(range(32)))
        self.assertEqual(self.pin, dispatch.hash_file(self.path / "registration.json"))
        public = (self.path / "registration.json").read_text()
        for key in ("run", "id"):
            self.assertNotIn(self.plan[0][key], public)
        self.assertNotIn(dispatch.EXAMPLE["prompt"], public)
        with self.assertRaises(FileExistsError):
            dispatch.prepare(self.path, self.engine, "wheel", self.checks)
        with patch.object(dispatch, "run_blocks", return_value={"closed": 0}) as run:
            self.assertEqual(
                dispatch.collect(self.path, self.pin, self.checks, respond), {"closed": 0}
            )
            run.assert_called_once()
        with self.assertRaises(ValueError):
            dispatch.collect(self.path, "0" * 64, self.checks, respond)
        self.qualification.return_value = {"eligible.json": "changed"}
        with self.assertRaises(ValueError):
            dispatch.collect(self.path, self.pin, self.checks, respond)

    def test_independent_conversations_across_parallel_blocks_and_restart(self):
        def worker(row):
            dispatch.handle(self.path, row, self.ledger, respond, self.engine, {})

        partial = self.plan[:9]
        status = dispatch.run_blocks(self.path, partial, self.ledger, worker, parallel=3)
        self.assertEqual(status["closed"], 9)
        self.assertNotIn("state_counts", status)
        none = Mock()
        dispatch.run_blocks(self.path, partial, self.ledger, none)
        none.assert_not_called()
        for row in partial:
            folder = self.path / "sessions" / row["run"]
            receipt = dispatch.design.read(folder / "receipt.json")
            self.assertEqual(receipt["answer"]["id"], row["id"])
            body = dispatch.design.read(folder / "turn-01/request.json")
            self.assertEqual(len(body["input"]), 1)
            self.assertEqual(len(body["tools"]), "ABC".index(row["arm"]) + 1)

    def test_does_not_replace_lost_or_uncertain_deliveries(self):
        def worker(row):
            dispatch.handle(self.path, row, self.ledger, respond, self.engine, {})

        self.ledger.reserve(self.plan[0]["run"], "9" * 64, 100)
        with self.assertRaisesRegex(ValueError, "Interrupted"):
            dispatch.run_blocks(self.path, self.plan[:3], self.ledger, worker)

    def test_sandboxed_tool_call_is_logged_separately(self):
        row = self.plan[0]

        def steps(raw, timeout):
            request = json.loads(raw)
            if len(request["input"]) == 1:
                return 200, wire.encode(response(call(), model=request["model"]))
            return respond(raw, timeout)

        with patch.object(
            dispatch.sandbox, "run_python", return_value={"status": "ok", "stdout": "fixture"}
        ) as sandbox:
            dispatch.handle(self.path, row, self.ledger, steps, self.engine, {})
        sandbox.assert_called_once()
        self.assertEqual(sandbox.call_args.kwargs["arm"], row["arm"])
        evidence = self.path / "sessions" / row["run"] / "turn-01/python-01.json"
        self.assertEqual(dispatch.design.read(evidence)["result"]["stdout"], "fixture")

    def test_preflight_slots_are_global_and_not_recycled(self):
        error = Mock(side_effect=TimeoutError)
        for _ in range(4):
            with self.assertRaises(TimeoutError):
                dispatch.probe(self.probes, "S1", error)
        with self.assertRaises(dispatch.budget.LimitExceeded):
            dispatch.probe(self.probes, "S2", error)
        self.assertEqual(error.call_count, 4)
        (self.probes / "probe-01/response.bin").write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            dispatch.qualified(self.probes)

    def test_private_distributor_checks_question_hash_and_schema(self):
        key = self.plan[0]["id"]
        doc = {**dispatch.EXAMPLE, "id": key}
        with patch.object(dispatch, "PRIVATE", self.root):
            folder = self.root / "private-dispatch-v2"
            folder.mkdir()
            file = folder / (key + ".json")
            sha = wire.write(file, doc)
            self.assertEqual(ORIGINAL(key, {key: sha}), doc)
            file.write_bytes(wire.encode({**doc, "answer": "forbidden"}))
            with self.assertRaises(ValueError):
                ORIGINAL(key, {key: sha})
            with self.assertRaises(ValueError):
                ORIGINAL(key, {key: dispatch.hash_file(file)})

    def test_failed_probe_cannot_be_promoted_with_edited_flag(self):
        failed = dispatch.probe(self.probes, "S1", lambda raw, timeout: (503, b"{}"))
        self.assertFalse(failed["ok"])
        (self.probes / "probe-03/result.json").write_bytes(wire.encode(dict(failed, ok=True)))
        with self.assertRaisesRegex(ValueError, "Preflight changed"):
            dispatch.qualified(self.probes)

    def test_probe_refusal_and_invalid_json_leave_inspectable_failures(self):
        refusal = message(content=[{"type": "refusal", "refusal": "synthetic"}])
        body = wire.encode(response(refusal, model=wire.SYSTEMS["S1"]["model"]))
        for i, reply in enumerate((body, b"{", b"[]"), 3):
            failed = dispatch.probe(self.probes, "S1", lambda *_args, reply=reply: (200, reply))
            self.assertFalse(failed["ok"])
            folder = self.probes / f"probe-{i:02}"
            self.assertEqual((folder / "response.bin").read_bytes(), reply)
            self.assertEqual(dispatch.design.read(folder / "result.json"), failed)
        self.assertEqual(dispatch.qualified(self.probes), self.checks)

    def test_no_restart_with_a_missing_response(self):
        row = self.plan[0]
        dispatch.handle(self.path, row, self.ledger, respond, self.engine, {})
        response_file = self.path / "sessions" / row["run"] / "turn-01/response.bin"
        response_file.rename(self.root / "moved.bin")
        worker = Mock()
        with self.assertRaisesRegex(ValueError, "Missing"):
            dispatch.run_blocks(self.path, self.plan[:3], self.ledger, worker)
        worker.assert_not_called()

    def test_no_continuation_after_lean_worker_outage(self):
        from tests.test_trial_session import SPEC
        from tools import trial_rerun

        def issue_tool(raw, timeout):
            tool = call(name="lean", request_json=json.dumps(SPEC))
            return 200, wire.encode(response(tool, model=json.loads(raw)["model"]))

        row = next(r for r in self.plan[:3] if r["arm"] == "C")
        for prior in self.plan[: self.plan.index(row)]:
            dispatch.handle(self.path, prior, self.ledger, respond, self.engine, {})
        failure = {
            "status": "error",
            "reason": "worker_unavailable",
            "engine_sha256": dispatch.TREE,
            "request_sha256": wire.digest(wire.encode(SPEC)),
        }
        send = Mock(side_effect=issue_tool)
        with (
            patch.object(dispatch.proof, "check_certificate", return_value=failure),
            self.assertRaisesRegex(RuntimeError, "Reconcile"),
        ):
            dispatch.handle(self.path, row, self.ledger, send, self.engine, {})
        send.assert_called_once()
        state = self.ledger.audit()["sessions"][self.plan.index(row)]
        self.assertEqual(state["state"], "error")
        folder = self.path / "sessions" / row["run"]
        self.assertTrue((folder / "stop.json").is_file())
        self.assertEqual(trial_rerun._delivery(folder, row, state)[0]["receipt_status"], "error")

    def test_parallel_halt_stops_tool_continuations_and_preserves_receipts(self):
        from tests.trial_rehearsal import fake_worker
        from tools import trial_rerun

        start = threading.Barrier(2, timeout=10)
        continued = []

        def worker(row):
            def post(raw, timeout):
                if len(json.loads(raw)["input"]) > 1:
                    continued.append(row["run"])
                    return respond(raw, timeout)
                start.wait()
                if row == self.plan[0]:
                    return 503, b"{}"
                if not dispatch._BATCH_STOP.get().wait(10):
                    raise AssertionError("No shared halt signal")
                return 200, wire.encode(response(call(), model=json.loads(raw)["model"]))

            dispatch.handle(self.path, row, self.ledger, post, self.engine, {})

        with (
            patch.object(dispatch.sandbox, "run_python", fake_worker),
            self.assertRaisesRegex(RuntimeError, "Reconcile"),
        ):
            dispatch.run_blocks(self.path, self.plan[:6], self.ledger, worker, parallel=2)
        self.assertEqual(continued, [])
        ledger = self.ledger.audit()["sessions"]
        for i in (0, 3):
            row = self.plan[i]
            self.assertEqual(ledger[i]["state"], "error")
            folder = self.path / "sessions" / row["run"]
            trial_rerun._delivery(folder, row, ledger[i])


ORIGINAL = dispatch.question
