"""Resume an already registered trial with fewer concurrent blocks.

The fixed dispatcher, single-attempt HTTPS client, replay checks, stop signal
and original ledger are shared with trial_dispatch. No preparation, new
allocation, quota increase or retry operation is provided here.
"""

import argparse
import http.client
import json
import os
import socket
import ssl
import sys
import threading
import time
from contextlib import suppress
from pathlib import Path

if __package__:
    from . import trial_dispatch as dispatch
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_dispatch as dispatch


def failure_kind(exc):
    """Use fixed labels, never the exception text, locals, HTTP body or host data."""
    for kind, label in (
        (socket.gaierror, "dns"),
        (ssl.SSLCertVerificationError, "certificate"),
        (ssl.SSLEOFError, "tls_eof"),
        (ssl.SSLError, "tls"),
        (TimeoutError, "timeout"),
        (http.client.RemoteDisconnected, "disconnected"),
        (http.client.IncompleteRead, "short_read"),
        (http.client.HTTPException, "http"),
        (ConnectionResetError, "reset"),
        (ConnectionRefusedError, "refused"),
        (BrokenPipeError, "pipe"),
        (ConnectionError, "connection"),
        (OSError, "os"),
        (ValueError, "validation"),
    ):
        if isinstance(exc, kind):
            return label
    return "unexpected"


def observe(send):
    """One in, one out. On failure log a classification and re-raise unchanged."""

    def once(body, timeout):
        try:
            return send(body, timeout)
        except (OSError, http.client.HTTPException, ValueError, TypeError) as exc:
            tb = exc.__traceback__
            stage = "unknown"
            stages = {
                "create_connection": "connect",
                "do_handshake": "handshake",
                "send": "send",
                "getresponse": "headers",
                "read": "read",
            }
            while tb:
                stage = stages.get(tb.tb_frame.f_code.co_name, stage)
                tb = tb.tb_next
            print(json.dumps({"transport": failure_kind(exc), "stage": stage}), flush=True)
            raise

    return once


def _remaining(deadline):
    stop = dispatch._BATCH_STOP.get()
    if stop is not None and stop.is_set():
        raise ConnectionAbortedError
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return min(600, remaining)


def _connect(context, deadline):
    """No HTTP headers, body or credential are in scope during connection setup."""
    if not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED:
        raise ValueError("A verified TLS connection is required")
    for attempt in range(1, 6):
        client = http.client.HTTPSConnection(
            dispatch.wire.HOST, 443, context=context, timeout=min(15, _remaining(deadline))
        )
        try:
            client.connect()
            return client
        except (ssl.SSLEOFError, ConnectionResetError, TimeoutError) as exc:
            client.close()
            print(
                json.dumps({"connect_failure": failure_kind(exc), "attempt": attempt}), flush=True
            )
            if attempt == 5:
                raise
            time.sleep(min(0.25 * 2 ** (attempt - 1), _remaining(deadline)))
        except BaseException:
            client.close()
            raise
    raise AssertionError("Unreachable")


class PreparedResponses(dispatch.wire.Responses):
    """Complete the handshake before a single POST. Never replay an HTTP request."""

    def send(self, body, timeout):
        deadline = time.monotonic() + timeout
        client = _connect(self._context, deadline)
        timer = None
        try:
            connection = client.sock
            if connection is None:
                raise ConnectionError
            client.auto_open = 0
            connection.settimeout(_remaining(deadline))

            def interrupt():
                with suppress(OSError):
                    connection.shutdown(socket.SHUT_RDWR)

            timer = threading.Timer(_remaining(deadline), interrupt)
            timer.daemon = True
            timer.start()
            _remaining(deadline)
            client.request(
                "POST",
                "/v1/responses",
                body=body,
                headers={
                    "Authorization": "Bearer " + self._secret,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "EconSpec/paired-study-v2",
                },
            )
            response = client.getresponse()
            raw = response.read(dispatch.wire.MAX_RESPONSE_BYTES + 1)
            if len(raw) > dispatch.wire.MAX_RESPONSE_BYTES:
                raise ValueError("Exceeded the response size limit")
            if self._secret.encode() in raw:
                raise ValueError("Response contained a credential")
            return response.status, raw
        finally:
            if timer:
                timer.cancel()
            client.close()


def resume(directory, expected, probes, send, *, tip, parallel):
    """Use the registered run_blocks(parallel=...) with an extra endpoint check."""
    check = dispatch.require
    check(type(parallel) is int and 1 <= parallel < dispatch.MAX_BLOCKS, "Lower concurrency only")
    check(
        dispatch.hash_file(directory / "registration.json") == expected,
        "Mismatch with the published registration hash",
    )
    options = dispatch.design.read(directory / "runtime.json")
    installs = options["installs"]
    environment = dispatch.runtime(installs, options["wheel"])
    plan, locks = dispatch._schedule(directory, False)
    ledger = dispatch.budget.Budget(directory / "ledger.sqlite")
    data = dispatch.registration(
        plan, locks, environment, ledger, probes, dispatch._prerequisites()
    )
    check(
        dispatch.wire.digest(dispatch.wire.encode(data)) == expected,
        "Configuration changed after registration",
    )
    state = dispatch.progress(ledger)
    check(state["tip"] == tip and not state["locked"], "Wrong ledger endpoint or locked")
    check(state["closed"] > 0 and state["held_usd"] == "0", "Need a reconciled prior batch")
    index = dispatch.dispatch_locks()
    last = time.monotonic()
    single_attempt = observe(send)

    def report():
        nonlocal last
        if time.monotonic() - last >= 60:
            print(json.dumps(dispatch.progress(ledger)), flush=True)
            last = time.monotonic()

    def worker(row):
        dispatch.handle(directory, row, ledger, single_attempt, installs, index)

    return dispatch.run_blocks(directory, plan, ledger, worker, parallel=parallel, report=report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registration-sha256", required=True)
    parser.add_argument("--ledger-tip", required=True)
    parser.add_argument("--parallel", type=int, required=True)
    args = parser.parse_args()
    dispatch.require(
        sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode,
        "Run the authorized client with python3 -I -B -S",
    )
    client = PreparedResponses(os.environ.pop("OPENAI_API_KEY", ""))
    result = resume(
        dispatch.RUNS,
        args.registration_sha256,
        dispatch.qualified(dispatch.PROBES),
        client.send,
        tip=args.ledger_tip,
        parallel=args.parallel,
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
