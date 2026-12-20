"""Single-attempt Responses transport and durable, private first-delivery journal.

This module never looks for credentials. The authorized caller supplies a token
directly to the fixed-host client. No redirect, alternative base URL, host tool,
request retry or terminal output is supported.
"""

import hashlib
import http.client
import json
import os
import socket
import ssl
import threading
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path

if __package__:
    from . import trial_budget as budget
    from . import trial_submission as submission
else:
    import trial_budget as budget
    import trial_submission as submission

MAX_RESPONSE_BYTES = 8 * 1024 * 1024
HOST = "api.openai.com"
SYSTEMS = {
    "S1": {"model": "gpt-5.6-luna", "input_per_million": "0.20", "output_per_million": "1.20"},
    "S2": {"model": "gpt-6-luna", "input_per_million": "0.10", "output_per_million": "0.50"},
}
PRICING = {
    "cap_usd": "57",
    "systems": {
        k: dict(v, input_limit=budget.LUNA_CONTEXT, long_context_threshold=272_000)
        for k, v in SYSTEMS.items()
    },
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return json.dumps(
        data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def utc():
    return datetime.now(UTC).isoformat()


def observed_model(reply, expected):
    """Missing transport responses have unknown usage. A bad 200 must not free a hold."""
    if reply is None:
        return expected
    if reply.get("service_tier", "default") != "default":
        return "unexpected-tier"
    reported = reply.get("model")
    return reported if isinstance(reported, str) and reported else "unconfirmed"


def write(path, data):
    """Reserve each path exclusively. A torn write is evidence, never overwritten."""
    path = Path(path)
    raw = data if isinstance(data, bytes) else encode(data)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600), "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return digest(raw)


def validate_request(payload, model, arm):
    tools = payload.get("tools")
    allow = {"python"}
    if arm in ("B", "C"):
        allow.add("manual")
    if arm == "C":
        allow.add("lean")
    keys = {
        "model",
        "instructions",
        "reasoning",
        "include",
        "prompt_cache_options",
        "service_tier",
        "store",
        "tools",
        "text",
        "input",
        "max_output_tokens",
        "tool_choice",
    }
    if (
        set(payload) != keys
        or payload["model"] != model
        or payload["store"] is not False
        or payload["service_tier"] != "default"
        or payload["prompt_cache_options"] != {"mode": "explicit"}
        or payload["reasoning"] != {"effort": "low"}
        or payload["include"] != ["reasoning.encrypted_content"]
        or payload["text"] != {"format": submission.response_format()}
        or not isinstance(tools, list)
        or len(tools) != len(allow)
        or not all(type(t) is dict and t.get("type") == "function" for t in tools)
        or {t.get("name") for t in tools} != allow
        or type(payload["max_output_tokens"]) is not int
        or not 16 <= payload["max_output_tokens"] <= budget.MAX_OUTPUT
        or payload["tool_choice"] not in ("auto", "none")
        or _breakpoint(payload["input"])
    ):
        raise ValueError("Unregistered model, options or tools")


def _breakpoint(node):
    if isinstance(node, dict):
        return "prompt_cache_breakpoint" in node or any(_breakpoint(x) for x in node.values())
    return isinstance(node, list) and any(_breakpoint(x) for x in node)


class Responses:
    """Credential restricted to the official HTTPS origin and two API routes."""

    def __init__(self, secret):
        if (
            not isinstance(secret, str)
            or not secret
            or any(ord(c) < 33 or ord(c) > 126 for c in secret)
        ):
            raise ValueError("Missing or malformed credential")
        self._secret = secret
        self._context = ssl.create_default_context()

    def _send(self, body, timeout):
        if timeout <= 0:
            raise TimeoutError
        path = "/v1/models" if body is None else "/v1/responses"
        client = http.client.HTTPSConnection(
            HOST, 443, context=self._context, timeout=min(timeout, 600)
        )
        started = time.monotonic()
        timer = None
        try:
            client.request(
                "GET" if body is None else "POST",
                path,
                body=body,
                headers={
                    "Authorization": "Bearer " + self._secret,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "EconSpec/paired-study-v2",
                },
            )
            # Socket timeouts alone permit an endless trickle of response bytes.
            connection = client.sock

            def interrupt():
                if connection is not None:
                    with suppress(OSError):
                        connection.shutdown(socket.SHUT_RDWR)

            timer = threading.Timer(max(0.0, timeout - (time.monotonic() - started)), interrupt)
            timer.daemon = True
            timer.start()
            res = client.getresponse()
            raw = res.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ValueError("Exceeded the response size limit")
            # Do not retain a reflected secret, even on an HTTP error.
            if self._secret.encode() in raw:
                raise ValueError("Response contained a credential")
            return res.status, raw
        finally:
            if timer:
                timer.cancel()
            client.close()

    def available(self):
        code, raw = self._send(None, 30)
        if code != 200:
            raise ConnectionError(f"Model inventory failed with HTTP {code}")
        available = {item["id"] for item in json.loads(raw)["data"]}
        return {k: v["model"] in available for k, v in SYSTEMS.items()}

    def send(self, body, timeout):
        return self._send(body, timeout)


class Journal:
    """Authorize each outgoing request and journal application bytes before parsing."""

    def __init__(self, directory, row, ledger, send, deadline, *, stop=None):
        self.folder = Path(directory)
        self.row = dict(row)
        self.model = SYSTEMS[row["system"]]["model"]
        self.ledger = ledger
        self.send = send
        self.deadline = deadline
        self.stop = stop
        self.count = 0
        self.ticket = None
        self.last = None
        self.status = None
        self.halt = False
        self.tool_count = 0

    def request(self, payload):
        if self.ticket or self.halt or (self.stop is not None and self.stop.is_set()):
            raise budget.LimitExceeded("Previous exchange must be reconciled")
        validate_request(payload, self.model, self.row["arm"])
        body = encode(payload)
        if time.monotonic() >= self.deadline and self.count:
            raise budget.RequestExpired("Session deadline before the next request")
        try:
            ticket = self.ledger.reserve(
                self.row["run"], digest(body), payload["max_output_tokens"]
            )
        except budget.RequestExpired:
            raise
        except budget.LimitExceeded:
            self.halt = True
            if self.stop is not None:
                self.stop.set()
            raise
        self.ticket = ticket["ticket"]
        self.count += 1
        self.folder.mkdir(mode=0o700, exist_ok=True)
        folder = self.folder / f"turn-{self.count:02}"
        folder.mkdir(mode=0o700)
        write(folder / "request.json", body)
        self.last = None
        self.status = None
        self.exchange = folder
        write(folder / "hold.json", ticket)
        started = time.monotonic()
        error = None
        try:
            if self.stop is not None and self.stop.is_set():
                raise ConnectionAbortedError
            if self.deadline <= started:
                raise TimeoutError
            self.status, raw = self.send(body, self.deadline - started)
            if not isinstance(raw, bytes):
                raise TypeError
        except (OSError, http.client.HTTPException, TypeError, ValueError) as exc:
            error = "timeout" if isinstance(exc, TimeoutError) else "transport"
            raw = encode({"error": error})
        self.received = utc()
        self.original = write(folder / ("response.bin" if error is None else "failure.json"), raw)
        write(
            folder / "arrival.json",
            {
                "http_status": self.status,
                "received_at": self.received,
                "sha256": self.original,
                "duration_seconds": time.monotonic() - started,
                "error": error,
            },
        )
        if self.status != 200:
            self.halt = True
            if error == "timeout":
                raise TimeoutError
            raise ConnectionError("Call not completed")
        try:
            result = submission._decode(raw.decode("utf-8"))
            if not isinstance(result, dict):
                raise TypeError
        except (ValueError, TypeError, UnicodeError, RecursionError):
            self.halt = True
            raise ValueError("Invalid response body") from None
        self.last = result
        if result.get("service_tier", "default") != "default" or not result.get("usage"):
            self.halt = True
        return result

    def log_local(self, name, data, result):
        if name not in ("python", "lean") or self.ticket is None:
            raise ValueError("Local call outside a journaled exchange")
        self.tool_count += 1
        write(
            self.exchange / f"{name}-{self.tool_count:02}.json",
            {"input": data, "result": result, "finished_at": utc()},
        )
        return result

    def on_turn(self, turn):
        if not self.ticket:
            raise RuntimeError("Unreserved turn. No automatic continuation allowed.")
        # A model or tier mismatch never releases the reservation.
        result = self.last or {}
        model = observed_model(self.last, self.model)
        settled = self.ledger.settle(
            self.ticket,
            result.get("usage"),
            outcome=turn["outcome"],
            model=model,
            evidence_sha256=self.original,
            local_calls=turn["local_calls"],
        )
        self.ticket = None
        write(self.exchange / "settled.json", {"turn": turn, "settlement": settled})
        if settled["basis"] in ("breach", "unknown") or settled["outcome"] != turn["outcome"]:
            self.halt = True
        self.final = settled
        if self.halt and self.stop is not None:
            self.stop.set()
        if self.halt or (self.stop is not None and self.stop.is_set()):
            return "timeout" if settled["outcome"] == "timeout" else "error"
        return None

    def close(self, result):
        if self.ticket or not self.count:
            raise RuntimeError("Unresolved session")
        outcome = self.final["outcome"]
        if outcome == "tool":
            evidence = write(self.folder / "stop.json", result)
            self.ledger.stop(self.row["run"], outcome=result["outcome"], evidence_sha256=evidence)
            outcome = result["outcome"]
        if outcome in ("submitted", "invalid") and result["parsed"] is not None:
            parsed = submission.parse_submission(result["raw_submission"], self.row["id"])
            if parsed != result["parsed"] or parsed["receipt_status"] != outcome:
                raise ValueError("First receipt mismatch")
            receipt = submission.make_receipt(
                parsed, run=self.row["run"], source_sha256=self.original, received_at=self.received
            )
        else:
            receipt = {
                "run": self.row["run"],
                "receipt_status": outcome,
                "received_at": self.received,
                "source_sha256": self.original,
                "answer": None,
                "summary": None,
                "error": result["error"],
            }
        write(self.folder / "session.json", result)
        write(self.folder / "receipt.json", receipt)
        return receipt
