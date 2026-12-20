"""Offline tests of the lower concurrency entry point, using synthetic data."""

import contextlib
import http.client
import io
import json
import ssl
import threading
import unittest
from unittest.mock import Mock, patch

from tests import test_trial_dispatch as fixtures
from tools import trial_dispatch as dispatch
from tools import trial_resume as resume


class ResumeTests(unittest.TestCase):
    def test_connection_setup_gets_no_body_and_at_most_one_http_send(self):
        client = resume.PreparedResponses("unit-secret")
        first, second, last = Mock(), Mock(), Mock()
        first.connect.side_effect = ssl.SSLEOFError("must not log")
        second.connect.side_effect = ConnectionResetError()
        last.getresponse.return_value.status = 200
        last.getresponse.return_value.read.return_value = b"ok"
        with (
            patch.object(http.client, "HTTPSConnection", side_effect=[first, second, last]) as new,
            patch.object(resume.time, "sleep"),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(client.send(b"exact", 90), (200, b"ok"))
        self.assertEqual(new.call_count, 3)
        for call in new.call_args_list:
            self.assertEqual(call.args, ("api.openai.com", 443))
            self.assertEqual(set(call.kwargs), {"context", "timeout"})
            self.assertTrue(call.kwargs["context"].check_hostname)
        for item in (first, second, last):
            item.connect.assert_called_once_with()
            item.close.assert_called_once_with()
        first.request.assert_not_called()
        second.request.assert_not_called()
        last.request.assert_called_once()
        self.assertEqual(last.request.call_args.args, ("POST", "/v1/responses"))
        self.assertEqual(last.request.call_args.kwargs["body"], b"exact")
        self.assertFalse(last.auto_open)
        self.assertNotIn("must not log", out.getvalue())
        self.assertNotIn("unit-secret", out.getvalue())

    def test_no_repeat_of_verification_failure_or_any_http_exchange(self):
        client = resume.PreparedResponses("unit-secret")
        for stage in ("connect", "request", "getresponse", "read", "redirect", "reflection"):
            conn = Mock()
            response = conn.getresponse.return_value
            response.status = 307
            response.read.return_value = b"unit-secret" if stage == "reflection" else b"body"
            if stage == "connect":
                conn.connect.side_effect = ssl.SSLCertVerificationError()
            if stage in {"request", "getresponse"}:
                getattr(conn, stage).side_effect = ssl.SSLEOFError()
            if stage == "read":
                response.read.side_effect = ConnectionResetError()
            with patch.object(http.client, "HTTPSConnection", return_value=conn) as new:
                if stage == "redirect":
                    self.assertEqual(client.send(b"raw", 90), (307, b"body"))
                else:
                    with self.assertRaises((OSError, ValueError)):
                        client.send(b"raw", 90)
            self.assertEqual(new.call_count, 1)
            conn.close.assert_called_once_with()
            self.assertEqual(conn.request.call_count, int(stage != "connect"))

    def test_preconnect_budget_and_batch_stop(self):
        client = resume.PreparedResponses("unit-secret")
        conn = Mock()
        conn.connect.side_effect = ssl.SSLEOFError()
        with (
            contextlib.redirect_stdout(io.StringIO()),
            patch.object(http.client, "HTTPSConnection", return_value=conn) as new,
            patch.object(resume.time, "sleep"),
        ):
            with self.assertRaises(TimeoutError):
                client.send(b"raw", 0)
            with self.assertRaises(ssl.SSLEOFError):
                client.send(b"raw", 60)
            self.assertEqual(new.call_count, 5)
            stop = threading.Event()
            token = dispatch._BATCH_STOP.set(stop)
            try:
                conn.connect.side_effect = stop.set
                with self.assertRaises(ConnectionAbortedError):
                    client.send(b"raw", 60)
                self.assertEqual(new.call_count, 6)
            finally:
                dispatch._BATCH_STOP.reset(token)
        conn.request.assert_not_called()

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
