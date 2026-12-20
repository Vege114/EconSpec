"""Offline tests of the lower concurrency entry point, using synthetic data."""

import contextlib
import http.client
import io
import json
import unittest
from unittest.mock import Mock, patch

from tests import test_trial_dispatch as fixtures
from tools import trial_dispatch as dispatch
from tools import trial_resume as resume


class ResumeTests(unittest.TestCase):
    def test_diagnostics_do_not_echo_errors_or_retry(self):
        for exc, label in (
            (ConnectionResetError("private"), "reset"),
            (http.client.RemoteDisconnected("private"), "disconnected"),
            (http.client.IncompleteRead(b"private"), "short_read"),
            (ValueError("private"), "validation"),
        ):
            send = Mock(side_effect=exc)
            with (
                contextlib.redirect_stdout(io.StringIO()) as log,
                self.assertRaises(type(exc)) as caught,
            ):
                resume.observe(send)(b"original", 20)
            self.assertIs(caught.exception, exc)
            send.assert_called_once_with(b"original", 20)
            self.assertEqual(json.loads(log.getvalue()), {"transport": label, "stage": "unknown"})

    def test_lower_concurrency_on_the_original_plan(self):
        fixture = fixtures.ScheduleTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        send = Mock(side_effect=fixtures.respond)
        opts = fixture.path, fixture.pin, fixture.checks, send
        start = dispatch.progress(fixture.ledger)
        with self.assertRaisesRegex(ValueError, "prior batch"):
            resume.resume(*opts, tip=start["tip"], parallel=3)
        dispatch.handle(fixture.path, fixture.plan[0], fixture.ledger, send, fixture.engine, {})
        self.assertEqual(send.call_count, 1)
        now = dispatch.progress(fixture.ledger)
        for concurrency in (0, True, 1.5, dispatch.MAX_BLOCKS, 20):
            with self.assertRaisesRegex(ValueError, "Lower concurrency"):
                resume.resume(*opts, tip=now["tip"], parallel=concurrency)
        with self.assertRaisesRegex(ValueError, "Wrong ledger"):
            resume.resume(*opts, tip=start["tip"], parallel=3)
        with self.assertRaisesRegex(ValueError, "published"):
            resume.resume(fixture.path, "0" * 64, fixture.checks, send, tip=now["tip"], parallel=3)
        with self.assertRaisesRegex(ValueError, "Configuration"):
            resume.resume(fixture.path, fixture.pin, {}, send, tip=now["tip"], parallel=3)
        self.assertEqual(send.call_count, 1)
        run_blocks = dispatch.run_blocks

        def subset(path, plan, ledger, worker, **kwargs):
            self.assertEqual(plan, fixture.plan)
            self.assertEqual(kwargs["parallel"], 3)
            return run_blocks(path, plan[:9], ledger, worker, **kwargs)

        with patch.object(dispatch, "run_blocks", subset):
            status = resume.resume(*opts, tip=now["tip"], parallel=3)
            self.assertEqual(status["closed"], 9)
            self.assertEqual(status["fingerprint"], start["fingerprint"])
            self.assertEqual(send.call_count, 9)
            self.assertEqual(resume.resume(*opts, tip=status["tip"], parallel=3), status)
            self.assertEqual(send.call_count, 9)
        fixture.ledger.reserve(fixture.plan[9]["run"], "a" * 64, 100)
        with self.assertRaisesRegex(ValueError, "prior batch"):
            resume.resume(*opts, tip=dispatch.progress(fixture.ledger)["tip"], parallel=3)
        self.assertEqual(send.call_count, 9)
