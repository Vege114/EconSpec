"""Public verification of the registered trial's request ledger, after unblinding.

export() reads an independently sealed, complete private snapshot. verify()
works entirely in memory. Neither entry point sends requests or runs submissions.
See docs/trial-meter.md for the distinct ledger and publication trust anchors.
"""

from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from . import protocol_v2 as protocol
    from . import trial_budget as budget
    from . import trial_review as review
    from . import trial_transport as wire
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import protocol_v2 as protocol
    import trial_budget as budget
    import trial_review as review
    import trial_transport as wire

SCHEMA = "econspec.trial.meter.v2"
TOP = {"schema", "registration_sha256", "ledger_tip", "events", "turns", "turns_sha256"}
MODELS = {s["model"] for s in wire.SYSTEMS.values()} | {"unexpected-tier", "unconfirmed"}
COST = ("input_tokens", "output_tokens", "usd")
TOKENS = ("input_tokens", "output_tokens", "reasoning_tokens")
COMMON = {"kind", "run", "ticket", "time_ns", "outcome", "delta"}
FIELDS = {
    "reserve": COMMON | {"model", "request_sha256", "max_output_tokens", "reserved_pico"},
    "settle": COMMON
    | {
        "model",
        "evidence_sha256",
        "usage",
        "basis",
        "charge_pico",
        "local_calls",
        "no_generation_sha256",
    },
    "stop": COMMON | {"evidence_sha256"},
}
METERS = {"input_tokens", "output_tokens", "cached_tokens"}
CACHE = {"cache_write_tokens", "ttl_30m_tokens", "ttl_12h_tokens"}


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _header(registration, plan):
    """Rebuild the registered budget header without reading local commitments."""
    _check(
        registration["schema"] == "econspec.study.registration.v2"
        and type(plan) is list
        and len(plan) == registration["sessions"] == 2160
        and review.digest(plan) == registration["schedule"]["schedule_sha256"]
        and wire.encode(registration["accounting"]) == wire.encode(wire.PRICING)
        and wire.encode(registration["budget"]) == wire.encode(protocol.BUDGET)
        and registration["preflight_cap_usd"] == "3"
        and registration["total_cap_usd"] == "60",
        "Wrong registered schedule, budget or pricing",
    )
    ids = {row["id"] for row in plan}
    _check(
        len(ids) == 360
        and all(re.fullmatch("H[0-9a-f]{16}", name) for name in ids)
        and all(set(row) == {"id", "run", "system", "arm"} for row in plan),
        "Unexpected allocation fields",
    )
    review.registry(plan, ids)
    orders = Counter()
    for i in range(0, len(plan), 3):
        block = plan[i : i + 3]
        _check(len({(r["id"], r["system"]) for r in block}) == 1, "Split question block")
        orders[block[0]["system"], "".join(r["arm"] for r in block)] += 1
    _check(len(orders) == 12 and set(orders.values()) == {60}, "Unbalanced allocation")
    header = {"schema": budget.SCHEMA, "allocation": plan, **budget._config(wire.PRICING)}
    _check(
        budget._hash(budget._json(header)) == registration["ledger_sha256"],
        "Wrong ledger header",
    )
    return header


def _check_usage(usage):
    """Only the frozen ledger's numeric counters and literal flags may leave."""
    if usage is None:
        return
    required = METERS.copy()
    nullable = {"cached_tokens"}
    if usage.get("incomplete") is True:
        required.update(("incomplete", "total_tokens"))
        nullable.update(("input_tokens", "output_tokens", "total_tokens"))
    _check(
        required <= usage.keys() <= required | CACHE | {"invalid_counters"}
        and usage.get("invalid_counters", True) is True
        and all(
            budget._natural(v) or (k in nullable and v is None)
            for k, v in usage.items()
            if k not in ("invalid_counters", "incomplete")
        ),
        "Unexpected usage fields or values",
    )


def _check_turn(turn, event):
    status, error = turn["http_status"], turn["error"]
    _check(
        set(turn) == {"ticket", "http_status", "error", "reasoning_tokens"}
        and turn["ticket"] == event["ticket"]
        and (
            (error is None and type(status) is int and 100 <= status <= 599)
            or (
                error in ("transport", "timeout")
                and status is None
                and event["evidence_sha256"] == review.digest({"error": error})
            )
        ),
        "Unbound or malformed arrival",
    )
    if status != 200:
        _check(event["usage"] is None and event["basis"] == "unknown", "Meter without response")
    reasoning = turn["reasoning_tokens"]
    output = (event["usage"] or {}).get("output_tokens")
    _check(
        reasoning is None
        or (budget._natural(reasoning) and output is not None and reasoning <= output),
        "Invalid reasoning count",
    )


def _replay(data, header, tip):
    """Reprice every physical request in chain order, including overlapping holds."""
    plan = header["allocation"]
    index = {r["run"]: i for i, r in enumerate(plan)}
    jobs = defaultdict(list)
    tickets, turns = set(), {}
    previous = budget._hash(budget._json(header))
    balance, peak, locked = 0, 0, False
    for e in data["events"]:
        run, kind, ticket = e["run"], e["kind"], e["ticket"]
        _check(
            run in index
            and kind in FIELDS
            and set(e) == FIELDS[kind]
            and re.fullmatch("[0-9a-f]{32}", ticket)
            and type(e["delta"]) is int
            and budget._natural(e["time_ns"])
            and 0 < e["time_ns"] < 2**63,
            "Invalid event identity or fields",
        )
        i, history = index[run], jobs[run]
        rate = header["rates"][plan[i]["system"]]
        state = budget._state(history)
        if kind == "reserve":
            limit = e["max_output_tokens"]
            budget._validate_next(history, e["request_sha256"], limit, e["time_ns"])
            generated = sum(t["usage"]["output_tokens"] for t in history[1::2])
            _check(
                not locked
                and ticket not in tickets
                and e["outcome"] == "held"
                and (not i % 3 or budget._state(jobs[plan[i - 1]["run"]]) in budget.TERMINAL)
                and e["model"] == rate["model"]
                and budget._digest(e["request_sha256"])
                and 16 <= limit == budget.MAX_OUTPUT - generated
                and budget._natural(e["reserved_pico"])
                and e["delta"] == e["reserved_pico"] == budget._quote(rate, limit)
                and balance + e["delta"] <= header["cap"],
                "Invalid reservation or insufficient budget",
            )
            tickets.add(ticket)
        elif kind == "settle":
            calls = sum(t["local_calls"] for t in history[1::2])
            _check(
                state == "held"
                and history[-1]["ticket"] == ticket
                and e["model"] in MODELS
                and e["outcome"] in (*budget.TERMINAL, "tool")
                and budget._digest(e["evidence_sha256"])
                and e["no_generation_sha256"] is None
                and budget._natural(e["local_calls"])
                and calls + e["local_calls"] <= budget.MAX_TOOLS,
                "Invalid settlement or tool count",
            )
            _check_usage(e["usage"])
            hold = history[-1]
            basis, charge = budget._charge(hold, rate, e["usage"], e["model"])
            expired = not 0 <= e["time_ns"] - history[0]["time_ns"] < budget.WINDOW_NS
            _check(
                e["basis"] == basis
                and budget._natural(e["charge_pico"])
                and e["charge_pico"] == charge
                and e["delta"] == (0 if basis == "breach" else charge - hold["reserved_pico"])
                and (basis != "breach" or e["outcome"] == "error")
                and (basis == "breach" or not expired or e["outcome"] == "timeout")
                and (
                    basis == "metered"
                    or (not e["local_calls"] and e["outcome"] in ("timeout", "error"))
                )
                and (
                    e["outcome"] != "tool"
                    or (
                        e["local_calls"]
                        and hold["max_output_tokens"] >= e["usage"]["output_tokens"] + 16
                    )
                ),
                "Wrong price, usage or outcome",
            )
            locked |= basis == "breach"
            _check(len(turns) < len(data["turns"]), "Missing turn")
            turn = data["turns"][len(turns)]
            _check_turn(turn, e)
            turns[ticket] = turn
        else:
            _check(
                state == "tool"
                and ticket not in tickets
                and e["delta"] == 0
                and e["outcome"] in ("error", "timeout")
                and budget._digest(e["evidence_sha256"]),
                "Bad stop between requests",
            )
            tickets.add(ticket)
        balance += e["delta"]
        peak = max(peak, balance)
        history.append(e)
        previous = budget._hash(previous + budget._json(e))
    _check(previous == tip, "Ledger endpoint mismatch")
    _check(len(turns) == len(data["turns"]), "Extra turn")
    _check(all(budget._state(jobs[r]) in budget.TERMINAL for r in index), "Incomplete collection")
    return jobs, turns, peak, balance, locked


def _session(events, turns):
    """Keep metered turns even if another turn makes the session cost unknown."""
    result = Counter(sessions=1)
    for i in range(1, len(events), 2):
        hold, e = events[i - 1], events[i]
        turn = turns[e["ticket"]]
        basis = e["basis"]
        result["requests"] += 1
        result["local_calls"] += e["local_calls"]
        result[basis + "_requests"] += 1
        result[basis] += e["charge_pico"]
        if basis != "metered":
            result[basis + "_reserved"] += hold["reserved_pico"]
            result[basis + "_sessions"] = 1
        usage = e["usage"] or {}
        for key in TOKENS:
            value = (
                turn[key]
                if key == "reasoning_tokens"
                else (None if usage.get("incomplete") else usage.get(key))
            )
            if value is not None:
                result[key] += value
            else:
                result["missing_" + key] += 1
    return result


def _summary(counts):
    result = {
        k: counts[k]
        for k in (
            "sessions",
            "requests",
            "local_calls",
            "metered_requests",
            "unknown_requests",
            "unknown_sessions",
            "breach_requests",
            "breach_sessions",
        )
    }
    for key in TOKENS:
        missing = counts["missing_" + key]
        result["missing_" + key] = missing
        result["observed_" + key] = counts[key] if missing < counts["requests"] else None
        result[key] = None if missing else counts[key]
    committed = counts["metered"] + counts["unknown_reserved"] + counts["breach"]
    result.update(
        metered_usd=budget._usd(counts["metered"]) if counts["metered_requests"] else None,
        unknown_reserved_usd=budget._usd(counts["unknown_reserved"]),
        breach_reserved_usd=budget._usd(counts["breach_reserved"]),
        breach_usd=budget._usd(counts["breach"]),
        committed_usd=budget._usd(committed),
        usd=budget._usd(committed) if counts["requests"] == counts["metered_requests"] else None,
    )
    return result


def verify(data, *, registration, plan, audits, ledger_tip, receipts=None) -> dict:
    """Given authenticated registration, allocation, audit rows and tip, return exact totals."""
    try:
        _check(
            set(data) == TOP
            and data["schema"] == SCHEMA
            and data["registration_sha256"] == review.digest(registration)
            and budget._digest(ledger_tip)
            and data["ledger_tip"] == ledger_tip
            and type(data["events"]) is list
            and type(data["turns"]) is list
            and data["turns_sha256"] == review.digest(data["turns"]),
            "Wrong meter schema, registration, ledger or turn digest",
        )
        header = _header(registration, plan)
        runs = {r["run"] for r in plan}
        audit = review.index(audits, runs, "audit")
        originals = review.index(receipts, runs, "receipt") if receipts is not None else None
        jobs, turns, peak, balance, locked = _replay(data, header, ledger_tip)
        groups = defaultdict(Counter)
        for row in plan:
            run, system, arm = row["run"], row["system"], row["arm"]
            events = jobs[run]
            if originals is not None:
                last = events[-2] if events[-1]["kind"] == "stop" else events[-1]
                _check(
                    originals[run]["source_sha256"] == last["evidence_sha256"]
                    and originals[run]["receipt_status"] == events[-1]["outcome"],
                    "Receipt does not match last response or session outcome",
                )
            counts = _session(events, turns)
            summary = _summary(counts)
            expected = budget.review_costs({"sessions": [dict(summary, run=run)]})[0]["cost"]
            cost = audit[run]["cost"]
            _check(
                all(wire.encode(cost[k]) == wire.encode(expected[k]) for k in COST),
                "Audit cost does not match session ledger",
            )
            for group in (None, arm, system, (system, arm)):
                groups[group].update(counts)
        overall = _summary(groups[None])
        _check(locked or overall["committed_usd"] == budget._usd(balance), "Balance mismatch")
        return {
            "schema": SCHEMA,
            "ledger_tip": ledger_tip,
            "locked": locked,
            "cap_usd": budget._usd(header["cap"]),
            "peak_reserved_and_charged_usd": budget._usd(peak),
            "committed_usd": overall["committed_usd"],
            "available_usd": "0" if locked else budget._usd(header["cap"] - balance),
            "overall": overall,
            "by_arm": {arm: _summary(groups[arm]) for arm in protocol.ARMS},
            "by_system": {s: _summary(groups[s]) for s in protocol.SYSTEMS},
            "by_system_arm": {
                s: {a: _summary(groups[s, a]) for a in protocol.ARMS} for s in protocol.SYSTEMS
            },
        }
    except (AttributeError, IndexError, KeyError, TypeError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed trial meter or linked records") from exc


def check_collection(data, registration, summary, record):
    """Check independently published checkpoints against an already verified projection."""
    totals = summary["overall"]
    _check(
        record["schema"] == "econspec.study.collection.v2"
        and record["registration_sha256"] == data["registration_sha256"]
        and record["ledger_tip"] == summary["ledger_tip"] == data["ledger_tip"]
        and record["closed"] == record["scheduled"] == totals["sessions"]
        and record["pending"] == 0
        and record["held_usd"] == record["breach_usd"] == totals["breach_usd"] == "0"
        and record["metered_usd"] == totals["metered_usd"]
        and record["unverified_max_usd"] == totals["unknown_reserved_usd"]
        and record["cap_usd"] == summary["cap_usd"]
        and record["uncommitted_usd"] == summary["available_usd"]
        and record["preflight_cap_usd"] == registration["preflight_cap_usd"]
        and record["preflight_estimate_usd"]
        == budget._usd(sum(probe["charge_pico"] for probe in registration["probes"].values())),
        "Collection totals differ from the published record",
    )
    statuses = {t["ticket"]: t["http_status"] for t in data["turns"]}
    unknown = Counter()
    previous = registration["ledger_sha256"]
    checkpoints = iter(record["stops"])
    stop = next(checkpoints, None)
    closed = balance = measured = reserved = 0
    for event in data["events"]:
        previous = budget._hash(previous + budget._json(event))
        closed += event["outcome"] in budget.TERMINAL
        balance += event["delta"]
        if event["kind"] == "settle":
            if event["basis"] == "metered":
                measured += event["charge_pico"]
            else:
                reserved += event["charge_pico"]
                unknown[statuses[event["ticket"]] or "no_http"] += 1
        if stop and previous == stop["last_tip"]:
            _check(
                stop["closed"] == closed
                and stop["held_usd"] == budget._usd(balance - measured - reserved) == "0"
                and stop["measured_usd"] == budget._usd(measured)
                and stop["unverified_usd"] == budget._usd(reserved),
                "Collection checkpoint balance mismatch",
            )
            stop = next(checkpoints, None)
    _check(stop is None and previous == record["ledger_tip"], "Missing or unordered checkpoint")
    declared = Counter()
    for row in record["unconfirmed"]:
        declared[row["http"]] += row["n"]
    _check(unknown == declared, "Unconfirmed HTTP counts changed")


def _chronology(audit, history):
    """Recover exact chain order from verified hashes without querying a database.

    Timestamps are only a search hint. Ties and clock adjustments cannot decide
    order. The registered reader already verified every link and sequence number.
    """
    pending = sorted(
        (e for s in audit["sessions"] for e in s["events"]),
        key=lambda e: e["time_ns"],
        reverse=True,
    )
    previous = audit["summary"]["fingerprint"]
    while pending:
        for i in reversed(range(len(pending))):
            candidate = budget._hash(previous + budget._json(pending[i]))
            if candidate in history:
                previous = candidate
                yield pending.pop(i)
                break
        else:
            raise ValueError("Cannot recover verified ledger order")


def _turn(rerun, folder, event):
    arrival = rerun._object(folder / "arrival.json")
    status, error = arrival["http_status"], arrival["error"]
    reasoning = None
    if status == 200 and error is None:
        raw = rerun._bytes(folder / "response.bin", wire.MAX_RESPONSE_BYTES)
        _check(wire.digest(raw) == event["evidence_sha256"], "Response changed after replay")
        try:
            reply = rerun.submission._decode(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            reply = {}
        usage = reply.get("usage")
        details = usage.get("output_tokens_details") if isinstance(usage, dict) else None
        if isinstance(details, dict):
            value, output = details.get("reasoning_tokens"), usage.get("output_tokens")
            if budget._natural(value) and budget._natural(output) and value <= output:
                reasoning = value
    return {
        "ticket": event["ticket"],
        "http_status": status,
        "error": error,
        "reasoning_tokens": reasoning,
    }


def export(study: Path, *, registration_sha256: str, ledger_tip: str, eligibility: Path) -> dict:
    """Return only whitelisted events and turn counters from a complete, sealed snapshot."""
    if __package__:
        from . import trial_rerun as rerun
    else:
        import trial_rerun as rerun

    _check(budget._digest(ledger_tip), "Supply the independently sealed final ledger digest")
    root = rerun._folder(Path(study))
    plan, _, _, audit, history = rerun._registered(
        root, registration_sha256, Path(eligibility), ledger_tip
    )
    sessions = rerun._folder(root / "sessions")
    _check(
        len(plan) == len(audit["sessions"]) == 2160
        and all(s["state"] in budget.TERMINAL for s in audit["sessions"])
        and {p.name for p in sessions.iterdir()} == {r["run"] for r in plan},
        "Incomplete or unscheduled collection",
    )
    details, receipts = {}, []
    for row, state in zip(plan, audit["sessions"], strict=True):
        folder = rerun._folder(sessions / row["run"])
        binding, _ = rerun._delivery(folder, row, state)
        receipts.append(
            {
                "run": row["run"],
                "source_sha256": binding["source_sha256"],
                "receipt_status": binding["receipt_status"],
            }
        )
        for i, event in enumerate(state["events"][1::2], 1):
            details[event["ticket"]] = _turn(rerun, folder / f"turn-{i:02}", event)
    events = list(_chronology(audit, history))
    turns = [details[e["ticket"]] for e in events if e["kind"] == "settle"]
    data = {
        "schema": SCHEMA,
        "registration_sha256": registration_sha256,
        "ledger_tip": ledger_tip,
        "events": events,
        "turns": turns,
        "turns_sha256": review.digest(turns),
    }
    summary = verify(
        data,
        registration=rerun._object(root / "registration.json"),
        plan=plan,
        audits=budget.review_costs(audit),
        ledger_tip=ledger_tip,
        receipts=receipts,
    )
    fields = ("committed_usd", "available_usd", "locked")
    _check(
        all(summary[k] == audit["summary"][k] for k in fields),
        "Ledger and reconstructed totals differ",
    )
    return data
