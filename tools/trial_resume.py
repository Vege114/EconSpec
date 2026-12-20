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
import time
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
    client = dispatch.wire.Responses(os.environ.pop("OPENAI_API_KEY", ""))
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
