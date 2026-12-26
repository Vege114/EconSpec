"""Coordinator for the registered, smaller follow-up. No credential handling.

The caller provides the frozen installation, public questions and authorized
transport. Reuse the original isolation, first-receipt protocol, rate card and
per-turn journal, but keep a separate ledger for the two different block sizes.
"""

import itertools
import json
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from statistics import median

from . import (
    compact_attachments,
    compact_proof,
    compact_session,
    trial_proof,
    trial_sandbox,
    trial_session,
)
from . import protocol_v2 as study
from . import trial_budget as budget
from . import trial_submission as submission
from . import trial_transport as wire

CAP = 10 * budget.PICO
WORKERS = 12
REPETITIONS = 3


def read(path):
    return json.loads(path.read_bytes())


def remaining(deadline, maximum):
    seconds = min(deadline - time.monotonic(), maximum)
    if seconds <= 0:
        raise TimeoutError
    return seconds


class Account:
    """One process, one caller-held directory lock, multiple concurrent workers.

    Journal writes the hold before sending and settles before the next request.
    Unsettled tickets retain the full quote even after an interrupted process.
    """

    def __init__(self, stages, schedule):
        self.systems = {row["run"]: row["system"] for row in schedule}
        self.lock = threading.Condition()
        self.active = {}
        self.balance = 0
        self.blocked = False
        self.stages = stages
        for path in stages.glob("*/sessions/*/turn-*/hold.json"):
            hold = read(path)
            if hold["run"] != path.parents[1].name:
                raise ValueError("Reservation identity mismatch")
            cost = budget.quote_pico(
                wire.PRICING, self.systems[hold["run"]], hold["max_output_tokens"]
            )
            if cost != hold["reserved_pico"]:
                raise ValueError("Incorrect reservation")
            paid = path.with_name("settled.json")
            if paid.exists():
                entry = read(paid)["settlement"]
                if entry["ticket"] != hold["ticket"]:
                    raise ValueError("Settlement identity mismatch")
                basis, amount = self._charge(hold, entry["usage"], entry["model"])
                if (basis, amount) != (entry["basis"], entry["charge"]):
                    raise ValueError("Settlement mismatch")
                self.blocked |= basis == "breach"
                cost = amount
            self.balance += cost
        if self.balance > CAP or self.blocked:
            raise budget.LimitExceeded("Check previous charges")

    def _charge(self, hold, usage, model):
        rates = budget._card(wire.PRICING, self.systems[hold["run"]])
        return budget._charge(hold, rates, usage, model)

    def reserve(self, run, request_sha256, max_output_tokens):
        system = self.systems[run]
        high = budget.quote_pico(wire.PRICING, system, max_output_tokens)
        with self.lock:
            while self.balance + high > CAP and self.active and not self.blocked:
                self.lock.wait()
            if self.blocked or self.balance + high > CAP:
                raise budget.LimitExceeded("No uncommitted funds")
            key = run + "." + request_sha256
            if key in self.active:
                raise ValueError("Concurrent requests for the same turn")
            ticket = {
                "run": run,
                "ticket": key,
                "model": wire.SYSTEMS[system]["model"],
                "max_output_tokens": max_output_tokens,
                "reserved_pico": high,
                "request_sha256": request_sha256,
                "time_ns": time.time_ns(),
            }
            self.balance += high
            self.active[key] = ticket
            return ticket

    def settle(self, ticket, usage, *, outcome, model, evidence_sha256, local_calls):
        with self.lock:
            hold = self.active.pop(ticket)
            usage = budget._tiered_usage(usage)
            basis, charge = self._charge(hold, usage, model)
            self.balance += charge - hold["reserved_pico"]
            self.blocked |= basis == "breach"
            if self.blocked or (basis != "metered" and outcome == "tool"):
                outcome = "error"
            self.lock.notify_all()
            return {
                "ticket": ticket,
                "outcome": outcome,
                "basis": basis,
                "charge": charge,
                "model": model,
                "usage": usage,
                "evidence_sha256": evidence_sha256,
                "local_calls": local_calls,
                "time_ns": time.time_ns(),
            }

    def stop(self, run, *, outcome, evidence_sha256):
        # Journal has already recorded stop.json. No further charge for ending a tool loop.
        if run not in self.systems or outcome == "tool" or not evidence_sha256:
            raise ValueError("Inconsistent stop record")


def send_once(send, body, timeout, path):
    """One retry for a failed connection setup; never repeat an HTTP request."""
    deadline = time.monotonic() + timeout
    try:
        return send(body, min(timeout, 150))
    except OSError as exc:
        if not any(
            t.name == "connect" and t.filename.endswith("/http/client.py")
            for t in traceback.extract_tb(exc.__traceback__)
        ):
            raise
        wire.write(path / "handshake.json", {"before_send": True, "error": type(exc).__name__})
        return send(body, remaining(deadline, 150))


def play(path, question, arm, parsed, engine):
    """Execute only via the isolated worker. Compare to the receipt, never to a key."""
    start = time.monotonic()
    worker = trial_sandbox.run_python(parsed["program"], arm=arm, timeout=30, **engine)
    wire.write(path / "worker.json", worker)
    result = {
        "reason": "worker_" + worker["status"],
        "replay": False,
        "extra": None,
        "proof": None,
        "kernel_seconds": None,
    }
    if worker["status"] == "ok" and worker["returncode"] == 0:
        try:
            raw = worker["stdout"]
            data = submission._decode(raw)
            verified = compact_session.check_output(data, question, arm, parsed=parsed)
            wire.write(path / "verified.json", verified)
            result.update(replay=True, reason="ok")
            if arm == "C":
                try:
                    result["residual"] = compact_session.check_extra(data, parsed)
                    result["extra"] = "ok"
                except (TypeError, ValueError, ArithmeticError) as exc:
                    result["extra"] = compact_session.error_code(exc)
                evidence = compact_proof.verify(data, raw=raw, **engine)
                wire.write(path / "proof.json", evidence)
                result.update(proof=evidence["status"], kernel_seconds=evidence["kernel_seconds"])
        except (TypeError, KeyError, ValueError, ArithmeticError, RecursionError) as exc:
            key = "extra" if result["replay"] else "reason"
            result[key] = compact_session.error_code(exc)
            result["path"] = str(getattr(exc, "path", ""))[:180]
    result["seconds"] = time.monotonic() - start
    wire.write(path / "result.json", result)
    return result


def replay(folder, row, question, engine):
    """All scheduled runs count; a failure cannot be replaced by a successful repetition."""
    result = read(folder / "session.json")
    parsed = result["parsed"]
    reason = result["error"] or result["outcome"]
    report = {
        "reason": reason,
        "replay": False,
        "proof": None,
        "extra": None,
        "median_seconds": None,
        "median_kernel_seconds": None,
    }
    if result["outcome"] == "submitted":
        if parsed != submission.parse_submission(result["raw_submission"], row["id"]):
            raise ValueError("Changed receipt")
        report["reason"] = parsed["answer"]["status"]
        if report["reason"] == "solved":
            # Attachments select immutable program bytes. Never infer a
            # missing value, claim or reference from any of the previews.
            try:
                source = compact_attachments.bound_source(folder, parsed, question, row["arm"])
            except (ValueError, KeyError, TypeError, ArithmeticError, RecursionError) as exc:
                report["reason"] = compact_session.error_code(exc)
                wire.write(folder / "result.json", report)
                return report
            report["source_sha256"] = wire.digest(source.encode())
            report["attachment"] = source != parsed["program"]
            parsed = {**parsed, "program": source}
            checks = []
            for i in range(REPETITIONS):
                path = folder / f"replay-{i + 1}"
                if not path.exists():
                    path.mkdir(mode=0o700)
                    check = play(path, question, row["arm"], parsed, engine)
                else:
                    check = read(path / "result.json")
                checks.append(check)
            report["median_seconds"] = median(x["seconds"] for x in checks)
            if all(x["kernel_seconds"] is not None for x in checks):
                report["median_kernel_seconds"] = median(x["kernel_seconds"] for x in checks)
            for name in ("reason", "extra", "proof"):
                values = {x[name] for x in checks}
                report[name] = values.pop() if len(values) == 1 else "inconsistent"
            report["replay"] = all(x["replay"] for x in checks)
    wire.write(folder / "result.json", report)
    return report


def run_one(stage, row, question, treatment, account, send, installation, stop):
    arm = row["arm"]
    engine = installation if arm != "A" else {}
    folder = stage / "sessions" / row["run"]
    guide, documents = treatment
    if folder.exists():
        if (folder / "result.json").exists():
            return
        if not (folder / "session.json").exists():
            raise RuntimeError("Interrupted session. Audit the journal before resuming.")
    else:
        folder.mkdir(mode=0o700)
        wire.write(folder / "start.json", {"row": row, "started": wire.utc()})
        deadline = time.monotonic() + study.BUDGET["wall_seconds"]

        def invoke(body, timeout):
            return send_once(send, body, timeout, journal.exchange)

        journal = wire.Journal(folder, row, account, invoke, deadline)

        def request(payload):
            payload["instructions"] = guide
            return journal.request(payload)

        def run(source):
            worker = trial_sandbox.run_python(
                source, arm=arm, timeout=remaining(deadline, 30), **engine
            )
            journal.log_local("python", source, worker)
            return compact_attachments.offer(worker, question, arm, journal.tool_count)

        def lean(spec):
            test = trial_proof.check_certificate(spec, timeout=remaining(deadline, 60), **engine)
            return journal.log_local("lean", spec, test)

        result = trial_session.run_session(
            model=journal.model,
            arm=arm,
            question=question,
            request=request,
            python=run,
            documents=documents,
            lean=lean if arm == "C" else None,
            deadline=deadline,
            on_turn=journal.on_turn,
        )
        journal.close(result)
        if account.blocked or journal.status in {400, 401, 403, 404, 429}:
            stop.set()
    report = replay(folder, row, question, engine)
    print(row["phase"], row["run"][:10], report["reason"], flush=True)


def collect(stages, phase, schedule, questions, treatments, installation, send, *, workers=WORKERS):
    """Launch blocks concurrently. Keep the assigned order inside each question/system."""
    if not 1 <= workers <= WORKERS or phase not in ("dev", "holdout"):
        raise ValueError("Bad concurrency or phase")
    stage = stages / phase
    (stage / "sessions").mkdir(mode=0o700, exist_ok=True)
    ledger = Account(stages, schedule)
    stop = threading.Event()
    rows = [r for r in schedule if r["phase"] == phase]
    blocks = [list(g) for _, g in itertools.groupby(rows, key=lambda r: (r["id"], r["system"]))]

    def block(group):
        for row in group:
            if stop.is_set():
                return
            try:
                run_one(
                    stage,
                    row,
                    questions[row["id"]],
                    treatments[row["arm"]],
                    ledger,
                    send,
                    installation,
                    stop,
                )
            except BaseException:
                stop.set()
                raise

    with ThreadPoolExecutor(max_workers=workers) as executor:
        list(executor.map(block, blocks))
    if stop.is_set() or ledger.active:
        raise RuntimeError("Reconcile the batch before continuing")
    return ledger.balance
