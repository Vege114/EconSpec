"""Offline, single-ledger cost guard for the pre-registered Responses study.

Call Budget.create(path, allocation, config) exactly once. Reopen with Budget(path)
in every worker. Reserve *before every physical request*, including a retry or a
tool continuation. Disable transport retries. An unanswered ticket is always
fully encumbered and can never be submitted again. Reconcile it from the archived
response, or settle it as an error with usage=None and a failure-log digest.

The caller must pin a verified upper bound on ALL input tokens per request, the
maximum billable standard text rates and the requested output limit. No paid
hosted tools, other fees, other ledgers, or other clients may draw on this cap.
This file never reads a question, response text, credential or reference answer.
It does not authorize spending or contact a service.

Example configuration shape (supply independently checked rates and bounds):
{"cap_usd":"60","systems":{"S1":{"model":"snapshot-one","input_limit":400000,
"input_per_million":"0.05","output_per_million":"0.4"},"S2":{"model":"snapshot-two",
"input_limit":400000,"input_per_million":"0.25","output_per_million":"2"}}}
An optional cached_input_per_million discounts confirmed cached input only.
Alternatively, add long_context_threshold=272000 inside each applicable system.
This selects whole-request tiered pricing and requires explicit caching with
no breakpoints. See docs/trial-budget.md for the two standard Luna rate cards.

    python3 tools/trial_budget.py init budget.db allocation.json rates.json
    python3 tools/trial_budget.py status budget.db
    python3 tools/trial_budget.py audit budget.db > ledger.json
    python3 tools/trial_budget.py costs budget.db > cost_rows.json

For each run call reserve(run, request_sha256, max_output_tokens), archive the raw
response, then settle(hold["ticket"], response["usage"], outcome="submitted",
evidence_sha256=response_digest, model=response["model"]). For errors use the log
digest and never fill missing usage with zeros. Use outcome="tool" with local_calls
for an intermediate round, or outcome="retry" with no_generation_sha256 and a
provider-confirmed zero output. A retry must be byte-identical. Check the returned
outcome. Between tool rounds or before a retry, stop() closes an abandoned session.
The costs command emits only the six cost fields expected by trial_review, keyed by
run. Preserve raw timing fields and replace nulls with actual measured values only.
"""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from collections import Counter, defaultdict
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

if __package__:
    from . import protocol_v2 as protocol
    from .trial_review import registry
else:
    import protocol_v2 as protocol
    from trial_review import registry

PICO = 10**12
HARD_CAP = 60 * PICO
LUNA_CONTEXT = 1_050_000
MAX_OUTPUT = protocol.BUDGET["generated_tokens"]
MAX_TOOLS = protocol.BUDGET["local_calls"]
WINDOW_NS = protocol.BUDGET["wall_seconds"] * 10**9
TERMINAL = ("submitted", "invalid", "timeout", "error")
SCHEMA = "econspec.budget.v1"
_LUNA = {
    # Standard text, picoUSD per token. Validate the two published cards
    # independently of their system labels to catch accidental underpricing.
    "gpt-5.6-luna": (200_000, 1_200_000),
    "gpt-6-luna": (100_000, 500_000),
}


class LimitExceeded(ValueError):
    """Do not dispatch this request. Outstanding holds may consume the balance."""


class RequestExpired(LimitExceeded):
    """The wall clock expired between two turns, before a new reservation."""


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _natural(value):
    return type(value) is int and value >= 0


def _digest(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def _json(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    )


def _hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _units(price, scale):
    """Exact conversion. Reject float input and any sub-picoUSD/token rounding."""
    _check(type(price) in (int, str, Decimal), "Use a decimal string or integer price")
    raw = str(price)
    _check(re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,12})?", raw), "Invalid price")
    num, den = Decimal(raw).as_integer_ratio()
    amount, remainder = divmod(num * scale, den)
    _check(not remainder and amount > 0, "Use a positive price with sufficient precision")
    return amount


def _usd(pico):
    whole, part = divmod(pico, PICO)
    return f"{whole}.{part:012d}".rstrip("0").rstrip(".")


def _config(config):
    _check(set(config) == {"cap_usd", "systems"}, "Supply only cap_usd and systems")
    cap = _units(config["cap_usd"], PICO)
    _check(cap <= HARD_CAP, "The study has a hard ceiling of USD 60")
    _check(set(config["systems"]) == set(protocol.SYSTEMS), "Pin both study systems")
    rates = {}
    for system, model in config["systems"].items():
        fields = {"model", "input_limit", "input_per_million", "output_per_million"}
        _check(
            set(model)
            in (fields, fields | {"cached_input_per_million"}, fields | {"long_context_threshold"}),
            "Invalid pricing fields",
        )
        _check(re.fullmatch(r"[a-zA-Z0-9._-]{1,100}", model["model"]), "Pin a model snapshot")
        if model["model"] in _LUNA:
            _check("long_context_threshold" in model, "Include the Luna long-context threshold")
        limit = model["input_limit"]
        _check(_natural(limit) and limit > 0, "Require a hard upper bound on all input tokens")
        prices = {
            k: _units(v, PICO // 10**6) for k, v in model.items() if k.endswith("_per_million")
        }
        _check(
            prices.get("cached_input_per_million", 0) <= prices["input_per_million"],
            "Cached inputs cannot exceed the reserved ordinary rate",
        )
        rates[system] = {
            "model": model["model"],
            "input_limit": limit,
            "in": prices["input_per_million"],
            "out": prices["output_per_million"],
            "cached": prices.get("cached_input_per_million"),
        }
        if "long_context_threshold" in model:
            threshold = model["long_context_threshold"]
            _check(_natural(threshold) and 0 < threshold < limit, "Invalid long-context threshold")
            rate = rates[system]
            long_out, remainder = divmod(3 * rate["out"], 2)
            _check(not remainder, "Long output price must be an integer number of picoUSD")
            if rate["model"] in _LUNA:
                _check(
                    (threshold, limit) == (272_000, LUNA_CONTEXT)
                    and (rate["in"], rate["out"]) == _LUNA[rate["model"]],
                    "Inconsistent Luna standard prices or limits",
                )
            rate.update(long_context_threshold=threshold, long_in=2 * rate["in"], long_out=long_out)
    _check(len({r["model"] for r in rates.values()}) == 2, "Pin two distinct systems")
    return {"cap": cap, "rates": rates}


def _allocation(rows):
    registry(rows, protocol.item_ids(protocol.read(protocol.PUBLIC)))
    orders = Counter()
    for i in range(0, len(rows), 3):
        block = rows[i : i + 3]
        _check(len({(a["id"], a["system"]) for a in block}) == 1, "Broken trial block")
        orders[block[0]["system"], "".join(a["arm"] for a in block)] += 1
    _check(len(orders) == 12 and set(orders.values()) == {60}, "Unbalanced arm orders")
    return [{k: row[k] for k in ("id", "run", "system", "arm")} for row in rows]


def _usage(usage):
    """Responses output_tokens already includes reasoning tokens."""
    if not isinstance(usage, dict):
        return None
    incoming, outgoing = usage.get("input_tokens"), usage.get("output_tokens")
    if not _natural(incoming) or not _natural(outgoing):
        return None
    if "total_tokens" in usage and (
        not _natural(usage["total_tokens"]) or usage["total_tokens"] != incoming + outgoing
    ):
        return None
    details = usage.get("input_tokens_details")
    cached = details.get("cached_tokens") if isinstance(details, dict) else None
    if cached is not None and (not _natural(cached) or cached > incoming):
        return None
    generated = usage.get("output_tokens_details")
    if isinstance(generated, dict) and "reasoning_tokens" in generated:
        reasoning = generated["reasoning_tokens"]
        if not _natural(reasoning) or reasoning > outgoing:
            return None
    return {"input_tokens": incoming, "output_tokens": outgoing, "cached_tokens": cached}


def _tiered_usage(raw):
    """Retain evidence of a contradiction even when the ordinary usage row is invalid.

    Only numerical counters and flags enter the ledger, never raw client data.
    Some clients omit optional cache counters or return null for absent fields.
    """
    if not isinstance(raw, dict):
        return None
    measured = _usage(raw)
    if measured is None:
        measured = {"incomplete": True, "cached_tokens": None}
        for key in ("input_tokens", "output_tokens", "total_tokens"):
            value = raw.get(key)
            measured[key] = value if _natural(value) else None
            if type(value) is int and value < 0:
                measured["invalid_counters"] = True
    details = raw.get("input_tokens_details")
    if details is not None and not isinstance(details, dict):
        measured["invalid_counters"] = True
    details = details if isinstance(details, dict) else {}
    writes = details.get("cache_write_tokens_details")
    if writes is not None and not isinstance(writes, dict):
        measured["invalid_counters"] = True
    writes = writes if isinstance(writes, dict) else {}
    if any(
        key not in ("ttl_30m_tokens", "ttl_12h_tokens") and count not in (0, None)
        for key, count in writes.items()
    ):
        measured["invalid_counters"] = True
    for counters, keys in (
        (details, ("cached_tokens", "cache_write_tokens")),
        (writes, ("ttl_30m_tokens", "ttl_12h_tokens")),
        (raw, ("cached_tokens", "cache_write_tokens")),
    ):
        for key in keys:
            value = counters.get(key)
            if value is not None:
                if _natural(value):
                    measured[key] = max(value, measured.get(key) or 0)
                else:
                    measured["invalid_counters"] = True
    return measured


def _text_cost(rates, incoming, outgoing):
    if "long_context_threshold" in rates and incoming > rates["long_context_threshold"]:
        return incoming * rates["long_in"] + outgoing * rates["long_out"]
    return incoming * rates["in"] + outgoing * rates["out"]


def _quote(rates, output_limit):
    _check(_natural(output_limit) and 0 < output_limit <= MAX_OUTPUT, "Bad output limit")
    # The input bound and requested output are reserved independently.
    return _text_cost(rates, rates["input_limit"], output_limit)


def _card(config, system):
    rates = _config(config)["rates"]
    _check(system in rates, "Unknown system")
    return rates[system]


def quote_pico(config, system, max_output_tokens):
    """Compute a ceiling in integer picoUSD, without reserving or authorizing a request."""
    return _quote(_card(config, system), max_output_tokens)


def estimate_pico(config, system, input_tokens, output_tokens):
    """Offline estimate for an assumed uncached request. Never grants a ticket."""
    rate = _card(config, system)
    _check(_natural(input_tokens) and input_tokens <= rate["input_limit"], "Bad input count")
    _check(_natural(output_tokens) and output_tokens <= MAX_OUTPUT, "Bad output count")
    if "long_context_threshold" in rate:
        _check(input_tokens + output_tokens <= rate["input_limit"], "Context window exceeded")
    return _text_cost(rate, input_tokens, output_tokens)


def _tiered_violation(usage, window, maximum):
    """The conversation and billing journal must recognize the same violations."""
    if usage.get("invalid_counters") or any(
        usage.get(k)
        for k in ("cached_tokens", "cache_write_tokens", "ttl_30m_tokens", "ttl_12h_tokens")
    ):
        return "cache_mismatch"
    outgoing = usage["output_tokens"] or 0
    if (
        (usage["input_tokens"] or 0) + outgoing > window
        or (usage.get("total_tokens") or 0) > window
        or outgoing > maximum
    ):
        return "usage_overrun"
    return None


def _charge(hold, rates, usage, model):
    """Unknown amounts never release any money. An impossible bill locks dispatch."""
    limit = hold["reserved_pico"]
    if model != rates["model"]:
        return "breach", limit
    if usage is None:
        return "unknown", limit
    if "long_context_threshold" in rates:
        incoming = usage["input_tokens"] or 0
        outgoing = usage["output_tokens"] or 0
        amount = _text_cost(rates, incoming, outgoing)
        if _tiered_violation(usage, rates["input_limit"], hold["max_output_tokens"]):
            return "breach", max(limit, amount)
        if usage.get("incomplete"):
            return "unknown", limit
        return "metered", amount
    incoming = usage["input_tokens"]
    outgoing = usage["output_tokens"]
    cached = usage["cached_tokens"]
    amount = _text_cost(rates, incoming, outgoing)
    if incoming > rates["input_limit"] or outgoing > hold["max_output_tokens"]:
        return "breach", max(limit, amount)
    if rates["cached"] is not None and cached is not None:
        amount -= cached * (rates["in"] - rates["cached"])
    elif cached or (cached is None and rates["cached"] is not None):
        return "ceiling", amount
    return "metered", amount


def _state(events):
    if not events:
        return "unstarted"
    return events[-1]["outcome"]


def _validate_next(events, request, output, now):
    _check(_state(events) in ("unstarted", "tool", "retry"), "Held or already finalized session")
    if not events:
        return
    if now < events[0]["time_ns"] or now >= events[0]["time_ns"] + WINDOW_NS:
        raise RequestExpired("Session wall-clock budget exhausted")
    if events[-1]["outcome"] == "retry":
        prior = events[-2]
        _check(
            request == prior["request_sha256"] and output == prior["max_output_tokens"],
            "A verified retry must repeat the identical request",
        )
    else:
        _check(
            all(e.get("request_sha256") != request for e in events),
            "A tool continuation must include the new tool results",
        )
    generated = sum(e["usage"]["output_tokens"] for e in events if e.get("usage"))
    if generated + output > MAX_OUTPUT:
        raise LimitExceeded("Session generation budget exhausted")


def review_costs(audit):
    """Map a checked audit to the review schema. No ceilings become observed bills."""
    rows = []
    for session in audit["sessions"]:
        cost = dict.fromkeys(protocol.COSTS)
        cost.update(input_tokens=session["input_tokens"], output_tokens=session["output_tokens"])
        if session["usd"] is not None:
            # The review schema expects native JSON numbers. Convert at the output
            # boundary only and require exact decimal round-trip through JSON.
            value = float(session["usd"])
            _check(Decimal(_json(value)) == Decimal(session["usd"]), "Inexact review cost")
            cost["usd"] = value
        rows.append({"run": session["run"], "cost": cost})
    return rows


class Budget:
    """Serialize reservations and append-only settlements across processes and threads."""

    @classmethod
    def create(cls, path, allocation, config):
        header = _json({"schema": SCHEMA, "allocation": _allocation(allocation), **_config(config)})
        path = Path(path)
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        db = sqlite3.connect(path)
        try:
            db.executescript("""
                CREATE TABLE header (body TEXT NOT NULL, digest TEXT NOT NULL);
                CREATE TABLE events (
                    seq INTEGER PRIMARY KEY, run TEXT NOT NULL, ticket TEXT NOT NULL,
                    kind TEXT NOT NULL, delta INTEGER NOT NULL, breach INTEGER NOT NULL,
                    body TEXT NOT NULL, digest TEXT NOT NULL, UNIQUE(ticket,kind)
                );
                CREATE INDEX account ON events(delta,breach);
                CREATE INDEX history ON events(run,seq);
            """)
            db.execute("INSERT INTO header VALUES(?,?)", (header, _hash(header)))
            for table in ("header", "events"):
                for operation in ("UPDATE", "DELETE"):
                    db.execute(
                        f"CREATE TRIGGER protect_{table}_{operation} BEFORE {operation} ON {table} "
                        "BEGIN SELECT RAISE(ABORT,'append only'); END"
                    )
            db.commit()
        finally:
            db.close()
        return cls(path)

    def __init__(self, path):
        self.uri = Path(path).resolve().as_uri() + "?mode=rw"
        with self._transaction(write=False) as db:
            (row,) = db.execute("SELECT body,digest FROM header")
            data, self.fingerprint = row
            _check(_hash(data) == self.fingerprint, "Ledger header changed")
            header = json.loads(data)
            _check(header["schema"] == SCHEMA and 0 < header["cap"] <= HARD_CAP, "Invalid ledger")
            self._cap = header["cap"]
            self._rates = header["rates"]
            self._rows = _allocation(header["allocation"])
            self._index = {row["run"]: i for i, row in enumerate(self._rows)}
            self._read(db)

    @property
    def cap(self):
        return self._cap

    @contextmanager
    def _transaction(self, *, write=True):
        db = sqlite3.connect(self.uri, uri=True, timeout=30, isolation_level=None)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if hasattr(self, "fingerprint"):
                (row,) = db.execute("SELECT digest FROM header")
                _check(row[0] == self.fingerprint, "Wrong ledger")
            yield db
            db.commit()
        finally:
            db.close()

    def _rate(self, run):
        _check(run in self._index, "Unknown assignment")
        return self._rates[self._rows[self._index[run]]["system"]]

    def _read(self, db):
        """Recompute the chronological balance and verify the event chain."""
        jobs = defaultdict(list)
        previous = self.fingerprint
        total = 0
        locked = False
        for run, ticket, kind, delta, breach, body, signature in db.execute(
            "SELECT run,ticket,kind,delta,breach,body,digest FROM events ORDER BY seq"
        ):
            e = json.loads(body)
            _check(
                (run, ticket, kind, delta, breach)
                == (e["run"], e["ticket"], e["kind"], e["delta"], e.get("basis") == "breach")
                and signature == _hash(previous + body),
                "Corrupt budget event",
            )
            rates = self._rate(run)
            history = jobs[run]
            if kind == "reserve":
                idx = self._index[run]
                if idx % 3:
                    prior = self._rows[idx - 1]["run"]
                    _check(_state(jobs[prior]) in TERMINAL, "Allocation order changed")
                _check(not locked and total + delta <= self.cap, "Unauthorized reservation")
                _validate_next(history, e["request_sha256"], e["max_output_tokens"], e["time_ns"])
                _check(
                    delta == e["reserved_pico"] == _quote(rates, e["max_output_tokens"]), "Bad hold"
                )
            elif kind == "settle":
                _check(
                    _state(history) == "held" and history[-1]["ticket"] == ticket, "Bad settlement"
                )
                hold = history[-1]
                basis, cost = _charge(hold, rates, e["usage"], e["model"])
                _check(
                    basis == e["basis"]
                    and cost == e["charge_pico"]
                    and delta == (0 if breach else cost - hold["reserved_pico"]),
                    "Incorrect settlement",
                )
            else:
                _check(
                    kind == "stop"
                    and _state(history) in ("tool", "retry")
                    and e["outcome"] in ("timeout", "error")
                    and delta == 0,
                    "Bad session close",
                )
            history.append(e)
            total += delta
            locked |= bool(breach)
            previous = signature
        return jobs, previous

    def _append(self, db, event):
        tail = db.execute("SELECT digest FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        body = _json(event)
        signature = _hash((tail[0] if tail else self.fingerprint) + body)
        db.execute(
            "INSERT INTO events(run,ticket,kind,delta,breach,body,digest) VALUES(?,?,?,?,?,?,?)",
            (
                event["run"],
                event["ticket"],
                event["kind"],
                event["delta"],
                event.get("basis") == "breach",
                body,
                signature,
            ),
        )

    @staticmethod
    def _events(db, run):
        return [
            json.loads(x[0])
            for x in db.execute("SELECT body FROM events WHERE run=? ORDER BY seq", (run,))
        ]

    def reserve(self, run, request_sha256, max_output_tokens):
        """Return a durable ticket. A failed reservation never permits an API call."""
        rates = self._rate(run)
        _check(_digest(request_sha256), "Record the exact outbound request digest")
        amount = _quote(rates, max_output_tokens)
        with self._transaction() as db:
            index = self._index[run]
            if index % 3:
                prior = self._rows[index - 1]["run"]
                _check(_state(self._events(db, prior)) in TERMINAL, "Follow the within-block order")
            now = time.time_ns()
            events = self._events(db, run)
            _validate_next(events, request_sha256, max_output_tokens, now)
            used, locked = db.execute(
                "SELECT COALESCE(SUM(delta),0),MAX(breach) FROM events"
            ).fetchone()
            if locked or used + amount > self.cap:
                raise LimitExceeded("Locked ledger or insufficient uncommitted funds")
            hold = {
                "kind": "reserve",
                "run": run,
                "ticket": uuid.uuid4().hex,
                "outcome": "held",
                "request_sha256": request_sha256,
                "time_ns": now,
                "model": rates["model"],
                "max_output_tokens": max_output_tokens,
                "reserved_pico": amount,
                "delta": amount,
            }
            self._append(db, hold)
        return hold

    def settle(
        self,
        ticket,
        usage,
        *,
        outcome,
        evidence_sha256,
        model=None,
        local_calls=0,
        no_generation_sha256=None,
    ):
        """Archive a terminal response, a tool round, or one proven non-generation."""
        _check(outcome in (*TERMINAL, "tool", "retry"), "Unknown outcome")
        _check(_digest(evidence_sha256), "Record the response or failure log digest")
        _check(
            no_generation_sha256 is None or _digest(no_generation_sha256),
            "Record only the server evidence digest",
        )
        _check(_natural(local_calls) and local_calls <= MAX_TOOLS, "Invalid local call count")
        with self._transaction() as db:
            row = db.execute(
                "SELECT run FROM events WHERE ticket=? AND kind='reserve'", (ticket,)
            ).fetchone()
            _check(row is not None, "Unknown reservation")
            run = row[0]
            history = self._events(db, run)
            hold = history[-1]
            _check(hold["ticket"] == ticket and hold["outcome"] == "held", "Ticket already settled")
            rates = self._rate(run)
            measured = _tiered_usage(usage) if "long_context_threshold" in rates else _usage(usage)
            model = rates["model"] if model is None else model
            basis, charge = _charge(hold, rates, measured, model)
            if basis == "breach":
                # A provider contradiction takes priority over retry/continuation checks.
                outcome = "error"
            _check(
                sum(e.get("local_calls", 0) for e in history) + local_calls <= MAX_TOOLS,
                "Tool limit",
            )
            if outcome == "retry":
                _check(
                    _digest(no_generation_sha256)
                    and measured
                    and not measured.get("incomplete")
                    and measured["output_tokens"] == 0
                    and not local_calls
                    and not any(e["outcome"] == "retry" for e in history),
                    "A single retry requires server evidence of no generation",
                )
            if outcome == "tool":
                _check(local_calls > 0, "A continuation needs an actual local tool call")
            now = time.time_ns()
            if basis == "breach" or (basis == "unknown" and outcome in ("tool", "retry")):
                outcome = "error"
            elif now < history[0]["time_ns"] or now >= history[0]["time_ns"] + WINDOW_NS:
                outcome = "timeout"
            result = {
                "kind": "settle",
                "run": run,
                "ticket": ticket,
                "outcome": outcome,
                "time_ns": now,
                "evidence_sha256": evidence_sha256,
                "model": model,
                "usage": measured,
                "basis": basis,
                "charge_pico": charge,
                # Keep the full reservation on any provider contradiction. Include the
                # uncapped observed amount in the audit even for implausibly large bills.
                "delta": 0 if basis == "breach" else charge - hold["reserved_pico"],
                "local_calls": local_calls,
                "no_generation_sha256": no_generation_sha256,
            }
            self._append(db, result)
        return result

    def stop(self, run, *, outcome, evidence_sha256):
        """Terminate between rounds without releasing a held request or sending another."""
        _check(outcome in ("error", "timeout") and _digest(evidence_sha256), "Supply a failure log")
        with self._transaction() as db:
            _check(_state(self._events(db, run)) in ("tool", "retry"), "Not between rounds")
            self._append(
                db,
                {
                    "kind": "stop",
                    "run": run,
                    "ticket": uuid.uuid4().hex,
                    "delta": 0,
                    "time_ns": time.time_ns(),
                    "outcome": outcome,
                    "evidence_sha256": evidence_sha256,
                },
            )

    def audit(self):
        with self._transaction(write=False) as db:
            jobs, tip = self._read(db)
        accounts = Counter()
        states = Counter()
        sessions = []
        ready = []
        for i, row in enumerate(self._rows):
            events = jobs[row["run"]]
            state = _state(events)
            states[state] += 1
            if (
                state not in TERMINAL
                and state != "held"
                and (not i % 3 or _state(jobs[self._rows[i - 1]["run"]]) in TERMINAL)
            ):
                ready.append(row["run"])
            settled = events[1::2]
            for e in settled:
                accounts[e["basis"]] += e["charge_pico"]
            if state == "held":
                accounts["held"] += events[-1]["reserved_pico"]
            exact_tokens = state in TERMINAL and all(
                e["usage"] is not None and not e["usage"].get("incomplete") for e in settled
            )
            exact_cost = exact_tokens and all(e["basis"] == "metered" for e in settled)
            sessions.append(
                {
                    "run": row["run"],
                    "state": state,
                    "input_tokens": sum(e["usage"]["input_tokens"] for e in settled)
                    if exact_tokens
                    else None,
                    "output_tokens": sum(e["usage"]["output_tokens"] for e in settled)
                    if exact_tokens
                    else None,
                    "usd": _usd(sum(e["charge_pico"] for e in settled)) if exact_cost else None,
                    "events": events,
                }
            )
        committed = sum(accounts.values())
        summary = {
            "schema": SCHEMA,
            "fingerprint": self.fingerprint,
            "tip": tip,
            "cap_usd": _usd(self.cap),
            "committed_usd": _usd(committed),
            "available_usd": "0" if accounts["breach"] else _usd(self.cap - committed),
            "locked": bool(accounts["breach"]),
            "state_counts": dict(states),
            **{
                key + "_usd": _usd(accounts[key])
                for key in ("metered", "held", "unknown", "ceiling", "breach")
            },
        }
        return {
            "summary": summary,
            "rates_pico_per_token": {s: rates.copy() for s, rates in self._rates.items()},
            "ready": ready if not summary["locked"] else [],
            "sessions": sessions,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    create = actions.add_parser("init")
    create.add_argument("ledger", type=Path)
    create.add_argument("allocation", type=Path)
    create.add_argument("config", type=Path)
    for action in ("status", "audit", "costs"):
        actions.add_parser(action).add_argument("ledger", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "init":
            config = json.loads(
                args.config.read_bytes(), parse_float=Decimal, object_pairs_hook=protocol._unique
            )
            book = Budget.create(args.ledger, protocol.read(args.allocation), config)
        else:
            book = Budget(args.ledger)
        result = book.audit()
        if args.action == "costs":
            result = review_costs(result)
        elif args.action != "audit":
            result = result["summary"]
        print(json.dumps(result, indent=2))
    except (OSError, KeyError, TypeError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
