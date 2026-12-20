"""Only public schedule IDs, artificial conversations and inert worker stubs."""

import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing, nullcontext
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests.test_trial_dispatch import respond
from tests.test_trial_session import call, message, response
from tests.test_trial_submission import parse
from tools import trial_rerun as batch

dispatch, wire = batch.dispatch, batch.wire
INSTALLS = {
    "B": "/opt/econspec-trial/synthB001",
    "C": "/opt/econspec-trial/synthC001",
}
INDEPENDENT = batch._independent
RUNTIME = batch._runtime


class RerunTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.study = self.root / "study"
        self.sessions = self.study / "sessions"
        self.sessions.mkdir(parents=True)
        self.output = self.root / "reports"
        self.flags = self.root / "eligible.json"
        with patch.object(dispatch.os, "urandom", return_value=bytes(range(32))):
            self.plan, locks = dispatch._schedule(self.study, True)
        self.ledger = batch.budget.Budget.create(
            self.study / "ledger.sqlite", self.plan, wire.PRICING
        )
        flags = {r["id"]: False for r in self.plan}
        flags[self.plan[0]["id"]] = True
        sha = wire.write(self.flags, flags)
        freeze = dispatch.design.read(dispatch.FREEZE)
        env = {
            "engine": freeze["git"],
            "python": freeze["python"],
            "wheel_sha256": freeze["wheel_sha256"],
            "engine_tree_sha256": dispatch.TREE,
            "lean": "4.24.0",
            "lean_binary_sha256": "a" * 64,
            "kernel": "synthetic",
            "architecture": "synthetic",
            "macos_build": batch.sandbox.BUILD.decode(),
        }
        data = dispatch.registration(
            self.plan,
            locks,
            env,
            self.ledger,
            {s: {"synthetic": True} for s in dispatch.design.SYSTEMS},
            {"eligible.json": sha, "review.json": "b" * 64},
        )
        self.expected = wire.write(self.study / "registration.json", data)
        self.enterContext(
            patch.object(dispatch, "question", lambda name, locks: {**dispatch.EXAMPLE, "id": name})
        )
        self.blocked = self.enterContext(
            patch.object(batch.sandbox, "run_python", side_effect=AssertionError("no programs"))
        )
        self.runtime = self.enterContext(
            patch.object(batch, "_runtime", return_value=(INSTALLS, Path("/synthetic"), "a" * 64))
        )
        self.worker = self.enterContext(
            patch.object(
                batch, "_independent", return_value={"status": "automatic_pass", "runs": []}
            )
        )

    def deliver(self, i=0, send=respond):
        dispatch.handle(self.study, self.plan[i], self.ledger, send, INSTALLS, {})
        return self.sessions / self.plan[i]["run"]

    def rerun(self, **kwargs):
        return batch.rerun(
            self.study,
            **{
                "registration_sha256": self.expected,
                "eligibility": self.flags,
                "output": self.output,
                **kwargs,
            },
        )

    def read_report(self, i):
        return batch._object(self.output / self.plan[i]["run"] / "report.json")

    def test_check_partial_single_resume_and_extend_on_same_chain(self):
        for i in range(3):
            self.deliver(i)
        before = (self.study / "ledger.sqlite").read_bytes()
        progress = self.rerun(output=None)
        self.assertEqual(
            (progress["scheduled"], progress["closed"], progress["pending"]), (2160, 3, 2157)
        )
        self.assertFalse(self.output.exists())
        self.worker.assert_not_called()
        self.runtime.assert_not_called()
        self.assertEqual(self.rerun(run=self.plan[3]["run"])["written"], 0)
        result = self.rerun(run=self.plan[1]["run"], ledger_tip=progress["ledger_tip"], timeout=10)
        self.assertEqual(result["written"], 1)
        self.assertTrue(self.read_report(1)["manual_review_required"])
        self.assertEqual(self.worker.call_args.args[1:3], (self.plan[1]["arm"], True))
        self.assertEqual(self.rerun()["written"], 2)
        self.assertEqual(self.rerun()["archived"], 3)
        self.assertEqual(self.worker.call_count, 3)
        self.assertEqual((self.study / "ledger.sqlite").read_bytes(), before)
        self.deliver(3)
        with self.assertRaisesRegex(ValueError, "endpoint"):
            self.rerun(ledger_tip=progress["ledger_tip"])
        self.assertEqual(self.rerun()["written"], 1)
        self.assertIs(self.worker.call_args.args[2], False)
        self.blocked.assert_not_called()

    def test_registration_flags_program_version_and_schedule_are_pinned(self):
        with self.assertRaisesRegex(ValueError, "Registration"):
            self.rerun(registration_sha256="0" * 64)
        original = self.flags.read_bytes()
        self.flags.write_bytes(original + b" ")
        with self.assertRaisesRegex(ValueError, "Eligibility"):
            self.rerun()
        self.flags.write_bytes(original)
        with (
            patch.object(dispatch, "_software", return_value={}),
            self.assertRaisesRegex(ValueError, "registration drift"),
        ):
            self.rerun()
        (self.study / "allocation.json").write_bytes(wire.encode(self.plan[::-1]))
        with self.assertRaisesRegex(ValueError, "schedule"):
            self.rerun()
        self.worker.assert_not_called()

    def test_detect_broken_ledger_chain_and_unselected_archive_before_work(self):
        self.deliver()
        folder = self.deliver(1)
        for name, change in (
            ("turn-01/response.bin", lambda raw: raw + b" "),
            ("turn-01/request.json", lambda raw: raw + b" "),
            (
                "session.json",
                lambda raw: wire.encode(dict(json.loads(raw), raw_submission="different")),
            ),
            ("receipt.json", lambda raw: wire.encode(dict(json.loads(raw), answer=None))),
        ):
            path = folder / name
            initial = path.read_bytes()
            path.write_bytes(change(initial))
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.rerun(run=self.plan[0]["run"])
            path.write_bytes(initial)
        with closing(sqlite3.connect(self.study / "ledger.sqlite")) as db:
            db.execute("DROP TRIGGER protect_events_UPDATE")
            db.execute("UPDATE events SET digest='broken' WHERE seq=1")
            db.commit()
        with self.assertRaisesRegex(ValueError, "Corrupt budget"):
            self.rerun()
        self.worker.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_tool_log_recreates_history_without_invoking_tool(self):
        def steps(raw, timeout):
            payload = json.loads(raw)
            if len(payload["input"]) == 1:
                return 200, wire.encode(response(call(), model=payload["model"]))
            return respond(raw, timeout)

        with patch.object(
            batch.sandbox,
            "run_python",
            return_value={
                "status": "ok",
                "stdout": "fixture",
                "arm": self.plan[0]["arm"],
                "engine_sha256": None if self.plan[0]["arm"] == "A" else dispatch.TREE,
                "source_sha256": wire.digest(b"inert"),
            },
        ):
            folder = self.deliver(send=steps)
        self.assertEqual(self.rerun(output=None)["closed"], 1)
        self.blocked.assert_not_called()
        path = folder / "turn-01/python-01.json"
        local = batch._object(path)
        local["result"]["stdout"] = "changed"
        path.write_bytes(wire.encode(local))
        with self.assertRaisesRegex(ValueError, "conversation"):
            self.rerun()
        local["input"] = "different"
        path.write_bytes(wire.encode(local))
        with self.assertRaisesRegex(ValueError, "source"):
            self.rerun()
        self.worker.assert_not_called()

    def test_hard_interrupt_and_sealed_worker_failure_are_never_retried(self):
        for i in range(3):
            self.deliver(i)
        self.worker.side_effect = [
            KeyboardInterrupt(),
            RuntimeError("untrusted details"),
            {"status": "failed", "runs": [{"stage": "output", "error": "mismatch"}]},
        ]
        with self.assertRaises(KeyboardInterrupt):
            self.rerun()
        progress = self.rerun()
        self.assertTrue(progress["halted"])
        self.assertEqual(progress["interrupted"], 1)
        self.assertEqual(self.read_report(1)["reason"], "RuntimeError")
        self.assertEqual(self.rerun()["written"], 1)
        self.assertEqual(self.read_report(2)["reason"], "mismatch")
        self.assertEqual(self.rerun()["archived"], 2)
        self.assertEqual(self.worker.call_count, 3)
        path = self.output / self.plan[2]["run"] / "report.json"
        path.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "modified"):
            self.rerun()
        self.assertEqual(self.worker.call_count, 3)

    def test_invalid_raw_and_transport_failure_keep_original_reasons(self):
        def invalid(raw, timeout):
            return 200, wire.encode(response(message("bad JSON"), model=json.loads(raw)["model"]))

        self.deliver(send=invalid)
        with self.assertRaises(RuntimeError):
            self.deliver(1, Mock(side_effect=TimeoutError()))
        self.worker.side_effect = INDEPENDENT
        self.assertEqual(self.rerun()["written"], 2)
        self.assertEqual(self.read_report(0)["status"], "invalid")
        self.assertEqual(self.read_report(0)["reason"], "invalid_json")
        self.assertEqual(self.read_report(1)["status"], "no_submission")
        self.assertEqual(self.read_report(1)["reason"], "request_timeout")
        self.runtime.assert_not_called()
        self.blocked.assert_not_called()

    def test_deadline_before_or_after_parse_tool_and_stop_are_failures(self):
        real_session = dispatch.session.run_session

        def tool(raw, timeout):
            return 200, wire.encode(response(call(), model=json.loads(raw)["model"]))

        def fake_worker(source, **kwargs):
            return {
                "status": "ok",
                "arm": kwargs["arm"],
                "source_sha256": wire.digest(source.encode()),
                "engine_sha256": kwargs.get("engine_sha256"),
                "stdout": "synthetic",
            }

        for i, limit in enumerate(range(2, 7)):

            def timeout(limit=limit, **kwargs):
                ticks = iter(range(limit))
                start = time.monotonic()
                return real_session(
                    **kwargs,
                    clock=lambda: (
                        time.monotonic()
                        if next(ticks, None) is not None
                        else start + dispatch.design.BUDGET["wall_seconds"]
                    ),
                )

            with (
                patch.object(dispatch.session, "run_session", timeout),
                patch.object(batch.sandbox, "run_python", fake_worker),
            ):
                folder = self.deliver(i, respond if limit <= 3 else tool)
        self.assertTrue((folder / "stop.json").is_file())
        self.assertEqual(self.rerun()["written"], 5)
        for i in range(5):
            self.assertEqual(self.read_report(i)["reason"], "deadline")
            self.assertIsNone(self.read_report(i)["reproduction"])
        self.worker.assert_not_called()
        self.blocked.assert_not_called()

    def test_no_positive_receipt_can_claim_impossible_times(self):
        folder = self.deliver()
        arrival = folder / "turn-01/arrival.json"
        raw = arrival.read_bytes()
        arrival.write_bytes(wire.encode(dict(json.loads(raw), duration_seconds=1310)))
        with self.assertRaisesRegex(ValueError, "session times"):
            self.rerun(output=None)
        arrival.write_bytes(raw)
        settled = folder / "turn-01/settled.json"
        session = folder / "session.json"
        record = batch._object(settled)
        saved = batch._object(session)
        record["turn"]["elapsed_seconds"] = 1200
        saved["elapsed_seconds"] = saved["turns"][0]["elapsed_seconds"] = 1200
        settled.write_bytes(wire.encode(record))
        session.write_bytes(wire.encode(saved))
        with self.assertRaisesRegex(ValueError, "session times"):
            self.rerun(output=None)

    def test_solved_workers_never_share_imports_or_parent_environment(self):
        parsed = parse()

        def fake(argv, **kwargs):
            self.assertEqual(argv[1:4], ["-I", "-S", "-B"])
            self.assertEqual(argv[-1], "--review-worker")
            self.assertEqual(set(kwargs["env"]), {"PATH", "LANG", "TMPDIR"})
            self.assertEqual(list(Path(kwargs["cwd"]).iterdir()), [])
            self.assertNotIn(parsed["program"], argv)
            body = json.loads(kwargs["input"])
            options = body["options"]
            arm = options["arm"]
            self.assertEqual(body["lean_sha256"], "a" * 64 if arm == "C" else None)
            self.assertEqual(kwargs["env"]["PATH"], "/synthetic" if arm == "C" else kwargs["cwd"])
            self.assertEqual(options.get("engine_root"), INSTALLS.get(arm))
            result = {
                "schema": batch.reproduction.SCHEMA,
                "arm": arm,
                "eligible": True,
                "engine_sha256": None if arm == "A" else dispatch.TREE,
                "submission_sha256": parsed["submission_sha256"],
                "program_sha256": batch.reproduction._sha(parsed["program"]),
                "answer_sha256": batch.reproduction.review.digest(parsed["answer"]),
            }
            return SimpleNamespace(stdout=wire.encode(result))

        with patch.object(batch.subprocess, "run", side_effect=fake) as worker:
            for arm in "BCAB":
                result = INDEPENDENT(parsed, arm, True, self.runtime(), 10.0)
                self.assertEqual(result["arm"], arm)
            self.assertEqual(worker.call_count, 4)
        self.blocked.assert_not_called()

    def test_runtime_resolves_only_pinned_installations_and_eligible_lean(self):
        env = batch._object(self.study / "registration.json")["environment"]
        wire.write(self.study / "runtime.json", {"installs": INSTALLS})
        with (
            patch.object(batch.sandbox, "_check_host"),
            patch.object(batch.platform, "python_version", return_value=env["python"]),
            patch.object(batch.platform, "release", return_value=env["kernel"]),
            patch.object(batch.platform, "machine", return_value=env["architecture"]),
            patch.object(batch.sandbox, "engine_digest", return_value=dispatch.TREE) as digest,
            patch.object(batch.shutil, "which", return_value="/synthetic/lean") as lean,
            patch.object(dispatch, "hash_file", return_value=env["lean_binary_sha256"]) as binary,
        ):
            self.assertEqual(
                RUNTIME(self.study, None, env, arms={"A"}, need_lean=False), ({}, None, None)
            )
            digest.assert_not_called()
            lean.assert_not_called()
            actual = RUNTIME(self.study, None, env, arms={"B"}, need_lean=False)
            self.assertEqual(actual[0], {k: Path(v) for k, v in INSTALLS.items()})
            lean.assert_not_called()
            actual = RUNTIME(self.study, INSTALLS, env, arms={"C"}, need_lean=True)
            self.assertEqual(actual[1:], (Path("/synthetic"), "a" * 64))
            with self.assertRaisesRegex(ValueError, "distinct"):
                RUNTIME(
                    self.study, dict.fromkeys("BC", INSTALLS["B"]), env, arms={"B"}, need_lean=False
                )
            binary.return_value = "c" * 64
            with self.assertRaisesRegex(ValueError, "Lean"):
                RUNTIME(self.study, INSTALLS, env, arms={"C"}, need_lean=True)
            digest.return_value = "wrong"
            with self.assertRaisesRegex(ValueError, "engine"):
                RUNTIME(self.study, INSTALLS, env, arms={"C"}, need_lean=False)

    def test_worker_rejects_mixed_imports_and_changed_kernel_without_executing_code(self):
        data = wire.encode(
            {
                "parsed": parse(),
                "options": {
                    "arm": "C",
                    "eligible": True,
                    "engine_root": INSTALLS["C"],
                    "engine_sha256": dispatch.TREE,
                },
                "lean_sha256": "a" * 64,
            }
        )
        fake = SimpleNamespace(
            flags=SimpleNamespace(isolated=True, no_site=True, dont_write_bytecode=True),
            modules={"econspec.already_loaded": object()},
            meta_path=[],
            stdin=SimpleNamespace(buffer=BytesIO(data)),
            stdout=SimpleNamespace(buffer=BytesIO()),
        )
        frozen = nullcontext(SimpleNamespace(__version__="2.6.0"))
        with (
            patch.object(batch, "sys", fake),
            patch.object(batch.shutil, "which", return_value="/synthetic/lean"),
            patch.object(dispatch, "hash_file", side_effect=["a" * 64, "b" * 64]),
            patch.object(batch.reproduction, "_frozen_engine", return_value=frozen) as engine,
            patch.object(batch.reproduction, "reproduce", return_value={}) as simulate,
        ):
            with self.assertRaisesRegex(ValueError, "clean"):
                batch._worker()
            engine.assert_not_called()
            fake.modules.clear()
            with self.assertRaisesRegex(ValueError, "Lean executable changed"):
                batch._worker()
            engine.assert_called_once_with(Path(INSTALLS["C"]), dispatch.TREE, formal=True)
            simulate.assert_called_once()
            self.assertIsNone(fake.meta_path[0].find_spec("irrelevant_sibling"))
            self.assertEqual(fake.stdout.buffer.getvalue(), b"")
        self.blocked.assert_not_called()
