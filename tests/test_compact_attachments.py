"""A first receipt selects one exact self-test, or an inline program. No grading or repair."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests.test_trial_session import QUESTION, call, message, response
from tests.test_trial_submission import RUN, encoded, parse
from tools import compact_attachments as attach
from tools import compact_batch as batch
from tools import compact_session
from tools import trial_transport as wire

ROW = {"phase": "holdout", "system": "S2", "arm": "A", "id": QUESTION["id"], "run": RUN}
SOURCE = "print('placeholder')"
WORKER = {
    "source_sha256": wire.digest(SOURCE.encode()),
    "status": "ok",
    "arm": "A",
    "returncode": 0,
    "stdout": json.dumps({"values": {"synthetic": 1}, "claims": [True, None]}),
    "stderr": "",
}


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.stage = self.root / "holdout"
        self.stage.mkdir()
        self.folder = self.stage / "sessions" / RUN

    def exercise(self, label="@python:01", values=None):
        overrides = {} if values is None else {"values": values}
        callback = Mock(
            side_effect=[
                (200, wire.encode(response(call(source=SOURCE)))),
                (200, wire.encode(response(message(encoded(program=label, **overrides))))),
            ]
        )
        with patch.object(batch.trial_sandbox, "run_python", return_value=WORKER) as run:
            batch.collect(
                self.root,
                "holdout",
                [ROW],
                {QUESTION["id"]: QUESTION},
                {"A": compact_session.treatment("A")},
                {},
                callback,
            )
        self.assertEqual(callback.call_count, 2)
        self.assertEqual(batch.read(self.folder / "session.json")["parsed"]["program"], label)
        return run, batch.read(self.folder / "result.json")

    def test_same_bytes_all_three_replays_and_unchanged_receipt(self):
        run, report = self.exercise()
        self.assertTrue(report["attachment"])
        self.assertTrue(report["replay"])
        self.assertEqual(run.call_count, 4)
        self.assertTrue(all(c.args[0] == SOURCE for c in run.call_args_list))
        self.assertEqual(report["source_sha256"], WORKER["source_sha256"])

    def test_unissued_ticket_never_falls_back(self):
        run, report = self.exercise("@python:02")
        self.assertFalse(report["replay"])
        self.assertEqual(report["reason"], "unavailable_attachment")
        self.assertEqual(run.call_count, 1)
        for ticket in ("@python:00", "@python:33", "@python:../02", " @python:01"):
            with self.assertRaisesRegex(ValueError, "malformed_attachment"):
                attach.bound_source(self.folder, parse(program=ticket), QUESTION, "A")

    def test_binding_and_answer_are_separate(self):
        run, report = self.exercise(values=[{"name": "synthetic", "value": 2}])
        self.assertEqual(report["reason"], "value_mismatch")
        self.assertFalse(report["replay"])
        self.assertEqual(run.call_count, 4)
        parsed = parse(program="@python:01")
        with self.assertRaises(ValueError):
            attach.bound_source(self.folder, parsed, QUESTION | {"id": "other"}, "A")
        with self.assertRaises(ValueError):
            attach.bound_source(self.folder, parsed, QUESTION, "B")
        path = self.folder / "turn-01/python-01.json"
        old = batch.read(path)
        path.write_bytes(wire.encode(old | {"input": "changed"}))
        with self.assertRaisesRegex(ValueError, "unverified_attachment"):
            attach.bound_source(self.folder, parsed, QUESTION, "A")

    def test_preflight_and_model_visible_history_are_required(self):
        self.exercise()
        path = self.folder / "turn-02/request.json"
        record = batch.read(path)
        record["input"] = record["input"][:1]
        path.write_bytes(wire.encode(record))
        with self.assertRaisesRegex(ValueError, "attachment_not_in_history"):
            attach.bound_source(self.folder, parse(program="@python:01"), QUESTION, "A")
        for value in ("not-json", json.dumps({"claims": [], "values": {}})):
            out = attach.offer(WORKER | {"stdout": value}, QUESTION, "A", 1)
            self.assertNotIn("@python:", out["stdout"])
