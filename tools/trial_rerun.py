"""Read-only validation and resumable independent first-delivery reproduction.

There is no provider, dispatch or reference-answer path here. Archived local tool
results are inert when reconstructing the conversation. Only trial_reproduction
can run an original program, through its registered offline sandbox.
"""

from __future__ import annotations

import argparse
import importlib.machinery
import json
import platform
import shutil
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import trial_dispatch as dispatch
    from . import trial_reproduction as reproduction
    from . import trial_submission as submission
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_dispatch as dispatch
    import trial_reproduction as reproduction
    import trial_submission as submission

budget = dispatch.budget
wire = dispatch.wire
sandbox = dispatch.sandbox
session = dispatch.session
SCHEMA = "econspec.trial.rerun.v2"


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _bytes(path, limit=32 * 1024 * 1024):
    _require(
        not path.is_symlink() and path.is_file() and path.stat().st_size <= limit,
        "Missing, linked or oversized archive file",
    )
    return path.read_bytes()


def _folder(path):
    _require(path.is_dir() and not path.is_symlink(), "Missing or linked archive directory")
    return path


def _object(path):
    return submission._decode(_bytes(path).decode("utf-8"))


def _same(left, right, reason):
    # JSON type matters even where Python would compare False and 0 as equal.
    _require(wire.encode(left) == wire.encode(right), reason)


class _ReadOnlyLedger(budget.Budget):
    """Use the registered chain and accounting verifier without write access."""

    @contextmanager
    def _transaction(self, *, write=True):
        _require(not write, "Cannot modify the original ledger")
        db = sqlite3.connect(self.uri.replace("?mode=rw", "?mode=ro"), uri=True, timeout=30)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if hasattr(self, "fingerprint"):
                (row,) = db.execute("SELECT digest FROM header")
                _require(row[0] == self.fingerprint, "Different ledger header")
            yield db
        finally:
            db.close()

    def _read(self, db):
        jobs, tip = super()._read(db)
        self.history = {self.fingerprint}
        for index, (seq, digest) in enumerate(
            db.execute("SELECT seq,digest FROM events ORDER BY seq"), 1
        ):
            _require(seq == index, "Gap in ledger sequence")
            self.history.add(digest)
        return jobs, tip


def _registered(root, expected, eligibility, ledger_tip):
    _require(reproduction._digest(expected), "Expected a registered digest")
    raw = _bytes(root / "registration.json")
    _require(wire.digest(raw) == expected, "Registration digest mismatch")
    registered = submission._decode(raw.decode("utf-8"))
    for name in ("seed.bin", "allocation.json"):
        _bytes(root / name)
    plan, locks = dispatch._schedule(root, False)
    _require(len(plan) == 2160, "Incomplete schedule")
    env = registered["environment"]
    freeze = dispatch.design.read(dispatch.FREEZE)
    _require(
        freeze["tag"] == "v2.6.0"
        and env["engine"] == freeze["git"]
        and env["wheel_sha256"] == freeze["wheel_sha256"]
        and env["engine_tree_sha256"] == dispatch.TREE
        and env["python"] == freeze["python"]
        and env["lean"] == "4.24.0"
        and reproduction._digest(env["lean_binary_sha256"]),
        "Unexpected engine registration",
    )
    raw_flags = _bytes(eligibility)
    _require(
        set(registered["eligibility"]) == {"eligible.json", "review.json"}
        and reproduction._digest(registered["eligibility"]["review.json"])
        and wire.digest(raw_flags) == registered["eligibility"]["eligible.json"],
        "Eligibility digest mismatch",
    )
    flags = submission._decode(raw_flags.decode("utf-8"))
    _require(
        set(flags) == {r["id"] for r in plan} and all(type(v) is bool for v in flags.values()),
        "Incomplete item eligibility",
    )
    ledger_path = root / "ledger.sqlite"
    _require(ledger_path.is_file() and not ledger_path.is_symlink(), "Missing or linked ledger")
    ledger = _ReadOnlyLedger(ledger_path)
    rebuilt = dispatch.registration(
        plan, locks, env, ledger, registered["probes"], registered["eligibility"]
    )
    _require(wire.encode(rebuilt) == raw, "Schedule, software or registration drift")
    header = {
        "schema": budget.SCHEMA,
        "allocation": plan,
        **budget._config(registered["accounting"]),
    }
    _require(budget._hash(budget._json(header)) == ledger.fingerprint, "Wrong ledger allocation")
    audit = ledger.audit()
    tip = audit["summary"]["tip"]
    _require(ledger_tip is None or tip == ledger_tip, "Ledger endpoint mismatch")
    _require(
        [s["run"] for s in audit["sessions"]] == [r["run"] for r in plan],
        "Wrong session order",
    )
    return plan, flags, env, audit, ledger.history


@lru_cache(maxsize=3)
def _manual(arm):
    return dispatch.manual.build_manual(arm)[0]


def _stamp(text):
    return isinstance(text, str) and datetime.fromisoformat(text).utcoffset() is not None


def _seconds(value):
    return dispatch.design._number(value) and value >= 0


def _turn(folder, row, pair, index, local_count):
    """Bind the raw ingress and outbound bytes to the ledger and its ticket."""
    hold, settlement = pair
    _require(
        hold["kind"] == "reserve"
        and settlement["kind"] == "settle"
        and hold["run"] == settlement["run"] == row["run"]
        and hold["ticket"] == settlement["ticket"]
        and settlement["outcome"] in (*budget.TERMINAL, "tool"),
        "Invalid turn pair",
    )
    _same(_object(folder / "hold.json"), hold, "Reservation mismatch")
    closed = _object(folder / "settled.json")
    _same(closed["settlement"], settlement, "Settlement mismatch")
    turn = closed["turn"]
    _require(
        turn["index"] == index
        and turn["local_calls"] == settlement["local_calls"]
        and _seconds(turn["elapsed_seconds"]),
        "Turn mismatch",
    )
    raw_request = _bytes(folder / "request.json")
    _require(wire.digest(raw_request) == hold["request_sha256"], "Request digest mismatch")
    payload = submission._decode(raw_request.decode())
    model = wire.SYSTEMS[row["system"]]["model"]
    wire.validate_request(payload, model, row["arm"])
    _require(
        hold["model"] == model and hold["max_output_tokens"] == payload["max_output_tokens"],
        "Request reservation mismatch",
    )
    arrival = _object(folder / "arrival.json")
    _require(
        _stamp(arrival["received_at"])
        and _seconds(arrival["duration_seconds"])
        and arrival["error"] in (None, "transport", "timeout"),
        "Invalid arrival log",
    )
    filename = "failure.json" if arrival["error"] else "response.bin"
    raw = _bytes(folder / filename, wire.MAX_RESPONSE_BYTES)
    _require(
        wire.digest(raw) == arrival["sha256"] == settlement["evidence_sha256"],
        "Response digest mismatch",
    )
    reply = None
    if arrival["error"]:
        _require(raw == wire.encode({"error": arrival["error"]}), "Wrong transport failure")
    elif arrival["http_status"] == 200:
        try:
            reply = submission._decode(raw.decode("utf-8"))
            if not isinstance(reply, dict):
                reply = None
                raise TypeError
        except (TypeError, ValueError, RecursionError):
            _require(turn["outcome"] in ("error", "timeout"), "Unreadable successful response")
    _same(
        budget._tiered_usage((reply or {}).get("usage")),
        settlement["usage"],
        "Response meter mismatch",
    )
    _require(
        wire.observed_model(reply, model) == settlement["model"],
        "Response model mismatch",
    )
    measured = budget._usage((reply or {}).get("usage")) or {}
    for k in ("input_tokens", "output_tokens"):
        _same(turn[k], measured.get(k), "Session token mismatch")
    paths = {"hold.json", "settled.json", "request.json", "arrival.json", filename}
    logs = []
    while True:
        number = local_count + len(logs) + 1
        matches = [(name, f"{name}-{number:02}.json") for name in ("python", "lean")]
        available = [(n, p) for n, p in matches if (folder / p).exists()]
        if not available:
            break
        _require(len(available) == 1 and number <= budget.MAX_TOOLS, "Ambiguous tool log")
        name, path = available[0]
        log = _object(folder / path)
        _require(_stamp(log["finished_at"]), "Invalid tool timestamp")
        result = log["result"]
        engine = None if row["arm"] == "A" else dispatch.TREE
        _require(
            "engine_sha256" in result and result["engine_sha256"] == engine, "Local engine mismatch"
        )
        if name == "python":
            digest = reproduction._sha(log["input"])
            _require(
                result.get("source_sha256") == digest and result.get("arm") == row["arm"],
                "Local source mismatch",
            )
        else:
            _require(
                result.get("request_sha256") == wire.digest(wire.encode(log["input"])),
                "Certificate input mismatch",
            )
        paths.add(path)
        logs.append((name, log["input"], log["result"]))
    _require({p.name for p in folder.iterdir()} == paths, "Unexpected turn artifact")
    return {
        "turn": turn,
        "arrival": arrival,
        "reply": reply,
        "payload": payload,
        "logs": logs,
        "request_sha256": hold["request_sha256"],
    }


def _reconstruct(row, turns, saved):
    """Recreate the original transcript using inert callbacks, never the saved program."""
    first = turns[0]["payload"]["input"]
    _require(len(first) == 1 and first[0]["role"] == "user", "Wrong initial request")
    question = submission._decode(first[0]["content"])
    _require(question["id"] == row["id"], "Question ID mismatch")
    requests, local = [], []

    def request(payload):
        index = len(requests)
        requests.append(wire.digest(wire.encode(payload)))
        turn = turns[index]
        if turn["arrival"]["error"] == "timeout":
            raise TimeoutError
        if turn["reply"] is None:
            raise ConnectionError
        return turn["reply"]

    def tool(name, data):
        index = len(requests) - 1
        offset = sum(i == index for i, _, _ in local)
        local.append((index, name, data))
        if offset == len(turns[index]["logs"]) and saved["error"] in (
            "worker_timeout",
            "proof_timeout",
        ):
            raise TimeoutError
        return turns[index]["logs"][offset][2]

    # Elapsed times were measured in the original session, not in this reconstruction.
    def strip_times(data):
        return {
            **data,
            "elapsed_seconds": None,
            "turns": [dict(turn, elapsed_seconds=None) for turn in data["turns"]],
        }

    arm = row["arm"]
    timed_out = saved["outcome"] == "timeout" and saved["error"] == "deadline"
    # The archive records elapsed time per turn, not the individual monotonic
    # checks. For a deadline find a possible stopping check that reproduces the
    # whole failure. There is an initial check, three ticks for each preceding
    # turn, a pre-request tick, and two per processed tool. The last check may
    # interrupt the reply, the end of the turn or the next request.
    first_stop = 2 + 3 * (len(turns) - 1) + 2 * sum(t["turn"]["local_calls"] for t in turns)
    stops = range(first_stop, first_stop + 3) if timed_out else (None,)
    for stop in stops:
        requests.clear()
        local.clear()
        ticks = iter(range(stop or 0))

        def clock(ticks=ticks):
            if timed_out and next(ticks, None) is None:
                return dispatch.design.BUDGET["wall_seconds"]
            return 0

        result = session.run_session(
            model=wire.SYSTEMS[row["system"]]["model"],
            arm=arm,
            question=question,
            documents=_manual(arm),
            request=request,
            python=lambda source: tool("python", source),
            lean=(lambda data: tool("lean", data)) if arm == "C" else None,
            clock=clock,
            on_turn=lambda turn: (
                "error"
                if saved["error"] == "dispatch_halted" and turn["index"] == len(turns)
                else None
            ),
        )
        if not timed_out or wire.encode(strip_times(saved)) == wire.encode(strip_times(result)):
            break
    _require(requests == [turn["request_sha256"] for turn in turns], "Unbound conversation history")
    recorded = [(i, name, data) for i, turn in enumerate(turns) for name, data, _ in turn["logs"]]
    _same(local[: len(recorded)], recorded, "Local tool input mismatch")
    if not timed_out and saved["error"] not in (
        "worker_failed",
        "worker_timeout",
        "proof_failed",
        "proof_timeout",
    ):
        _require(len(local) == len(recorded), "Missing local tool result")
    _same(strip_times(saved), strip_times(result), "First submission or session changed")
    return result["parsed"]


def _delivery(folder, row, ledger):
    events = ledger["events"]
    stopped = events[-1]["kind"] == "stop"
    count = len(events) // 2
    _require(count and len(events) == 2 * count + int(stopped), "Unpaired exchange")
    names = {"session.json", "receipt.json", *(f"turn-{i:02}" for i in range(1, count + 1))}
    if stopped:
        names.add("stop.json")
        raw = _bytes(folder / "stop.json")
        _require(
            wire.digest(raw) == events[-1]["evidence_sha256"]
            and raw == _bytes(folder / "session.json"),
            "Wrong stop log",
        )
    _require({p.name for p in folder.iterdir()} == names, "Unexpected session artifact")
    turns, local_count = [], 0
    for i in range(count):
        path = _folder(folder / f"turn-{i + 1:02}")
        entry = _turn(path, row, events[2 * i : 2 * i + 2], i + 1, local_count)
        local_count += len(entry["logs"])
        turns.append(entry)
    saved = _object(folder / "session.json")
    _same(saved["turns"], [turn["turn"] for turn in turns], "Session turn mismatch")
    elapsed = [t["turn"]["elapsed_seconds"] for t in turns]
    _require(
        elapsed == sorted(elapsed)
        and _seconds(saved["elapsed_seconds"])
        and all(
            t["arrival"]["duration_seconds"] <= elapsed[i] - (elapsed[i - 1] if i else 0) + 1e-6
            for i, t in enumerate(turns)
        )
        and (
            ledger["state"] in ("timeout", "error")
            or saved["elapsed_seconds"] < dispatch.design.BUDGET["wall_seconds"]
        )
        and (
            saved["elapsed_seconds"] >= elapsed[-1]
            if stopped
            else saved["elapsed_seconds"] == elapsed[-1]
        ),
        "Inconsistent session times",
    )
    parsed = _reconstruct(row, turns, saved)
    final = turns[-1]["arrival"]
    status = ledger["state"]
    params = {
        "run": row["run"],
        "source_sha256": final["sha256"],
        "received_at": final["received_at"],
    }
    if status in ("submitted", "invalid") and parsed is not None:
        _require(parsed["receipt_status"] == status, "Receipt outcome mismatch")
        receipt = submission.make_receipt(parsed, **params)
    else:
        _require(status != "submitted", "Submitted receipt has no original answer")
        receipt = {
            **params,
            "receipt_status": status,
            "answer": None,
            "summary": None,
            "error": saved["error"],
        }
        parsed = None
    _same(_object(folder / "receipt.json"), receipt, "First receipt changed")
    hashes = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            hashes[path.relative_to(folder).as_posix()] = wire.digest(_bytes(path))
    binding = {
        "archive_sha256": wire.digest(wire.encode(hashes)),
        "receipt_sha256": hashes["receipt.json"],
        "session_sha256": hashes["session.json"],
        "events_sha256": wire.digest(wire.encode(events)),
        "source_sha256": receipt["source_sha256"],
        "submission_sha256": receipt.get("submission_sha256"),
        "receipt_status": status,
        "delivery_error": saved["error"],
        "answer_status": parsed["answer"]["status"] if parsed and parsed["answer"] else None,
    }
    return binding, parsed


def _runtime(root, installs, env, *, arms, need_lean):
    """Check the independent installations. Never load the wheel from the archive."""
    sandbox._check_host()
    _require(
        env["python"] == platform.python_version()
        and env["architecture"] == platform.machine()
        and env["kernel"] == platform.release()
        and env["macos_build"] == sandbox.BUILD.decode(),
        "Different review runtime",
    )
    paths = {}
    if arms - {"A"}:
        if installs is None:
            installs = _object(root / "runtime.json")["installs"]
        _require(set(installs) == {"B", "C"}, "Supply two registered installations")
        paths = {arm: sandbox._safe_root(path) for arm, path in installs.items()}
        _require(paths["B"] != paths["C"], "Use distinct B and C installations")
        for path in paths.values():
            _require(sandbox.engine_digest(path) == dispatch.TREE, "Unregistered engine tree")
    if need_lean:
        lean = shutil.which("lean")
        _require(
            lean
            and Path(lean).is_absolute()
            and dispatch.hash_file(lean) == env["lean_binary_sha256"],
            "Unregistered Lean executable",
        )
        return paths, Path(lean).parent, env["lean_binary_sha256"]
    return paths, None, None


class _Installed:
    """Only the pinned package may resolve from the installation directory."""

    def __init__(self, root):
        self.root = str(root)

    def find_spec(self, fullname, path=None, target=None):
        if fullname == "econspec":
            return importlib.machinery.PathFinder.find_spec(fullname, [self.root])
        return None


def _worker():
    """A fresh interpreter per solved run, never switch packages in sys.modules."""
    _require(
        sys.flags.isolated
        and sys.flags.no_site
        and sys.flags.dont_write_bytecode
        and not any(k == "econspec" or k.startswith("econspec.") for k in sys.modules),
        "Start a clean review interpreter",
    )
    message = submission._decode(sys.stdin.buffer.read(wire.MAX_RESPONSE_BYTES + 1).decode())
    parsed, options = message["parsed"], message["options"]
    lean = None
    if options["arm"] == "C" and options["eligible"]:
        lean = shutil.which("lean")
        _require(
            lean
            and Path(lean).is_absolute()
            and dispatch.hash_file(lean) == message["lean_sha256"],
            "Unregistered Lean executable",
        )
    if options["arm"] == "A":
        result = reproduction.reproduce(parsed, **options)
    else:
        path = sandbox._safe_root(options["engine_root"])
        _require(options["engine_sha256"] == dispatch.TREE, "Wrong engine pin")
        sys.meta_path.insert(0, _Installed(path))
        with reproduction._frozen_engine(path, dispatch.TREE, formal=True) as engine:
            _require(engine.__version__ == "2.6.0", "Wrong engine version")
            result = reproduction.reproduce(parsed, **options)
    if lean:
        _require(dispatch.hash_file(lean) == message["lean_sha256"], "Lean executable changed")
    sys.stdout.buffer.write(wire.encode(result))


def _independent(parsed, arm, eligible, runtime, timeout):
    options = {"arm": arm, "eligible": eligible, "timeout": timeout}
    if parsed["answer"] is None or parsed["answer"]["status"] != "solved":
        return reproduction.reproduce(parsed, **options)
    paths, lean_dir, lean_sha256 = runtime
    if arm != "A":
        options.update(engine_root=str(paths[arm]), engine_sha256=dispatch.TREE)
    needs_lean = arm == "C" and eligible
    payload = wire.encode(
        {
            "parsed": parsed,
            "options": options,
            "lean_sha256": lean_sha256 if needs_lean else None,
        }
    )
    _require(len(payload) <= wire.MAX_RESPONSE_BYTES, "Oversized delivery")
    with TemporaryDirectory(prefix="trial-rerun-") as tmp:
        worker = subprocess.run(
            [
                sandbox.PYTHON,
                "-I",
                "-S",
                "-B",
                "-X",
                "utf8",
                str(Path(__file__).resolve()),
                "--review-worker",
            ],
            cwd=tmp,
            env={
                "PATH": str(lean_dir) if needs_lean else tmp,
                "LANG": "C",
                "TMPDIR": tmp,
            },
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            timeout=3 * (timeout + 120),
            check=True,
        )
    result = submission._decode(worker.stdout.decode("utf-8"))
    _require(
        result["schema"] == reproduction.SCHEMA
        and result["submission_sha256"] == parsed["submission_sha256"]
        and result["answer_sha256"] == reproduction.review.digest(parsed["answer"])
        and result["program_sha256"] == reproduction._sha(parsed["program"])
        and result["arm"] == arm
        and result["eligible"] is eligible
        and result["engine_sha256"] == options.get("engine_sha256"),
        "Unbound independent report",
    )
    return result


def _previous(folder, identity, history):
    """An interrupted or torn write is never permission to repeat the program."""
    _folder(folder)
    marker = folder / "started.json"
    if not marker.exists():
        _require(not any(folder.iterdir()), "Missing start marker")
        return "interrupted"
    start = _object(marker)
    _same(start["identity"], identity, "Earlier report refers to a different delivery")
    _require(start["ledger_tip"] in history, "Ledger rolled back since the earlier run")
    if not (folder / "seal.json").exists():
        return "interrupted"
    seal = _object(folder / "seal.json")
    _require(
        seal["started_sha256"] == wire.digest(_bytes(marker))
        and seal["report_sha256"] == wire.digest(_bytes(folder / "report.json")),
        "Earlier report was modified",
    )
    return "archived"


def _save(folder, identity, tip, parsed, runtime, timeout):
    folder.mkdir(mode=0o700)
    start = {"identity": identity, "ledger_tip": tip, "time": wire.utc()}
    marker = wire.write(folder / "started.json", start)
    report = {"run": identity["run"], "manual_review_required": True, "reproduction": None}
    halt = False
    try:
        if parsed is None:
            report.update(
                status="no_submission",
                reason=identity["delivery_error"] or identity["receipt_status"],
            )
        else:
            result = _independent(parsed, identity["arm"], identity["eligible"], runtime, timeout)
            report.update(status=result["status"], reproduction=result)
            failures = [r["error"] for r in result["runs"] if r["error"]]
            report["reason"] = result.get("reason") or (failures[0] if failures else None)
            halt = any(r["stage"] == "isolation" for r in result["runs"])
    except Exception as exc:  # noqa: BLE001 - record any review failure, never rerun its program.
        # This run may already have executed. Preserve an explicit failure before
        # halting the batch. Never retry automatically or expose an exception body.
        report.update(status="worker_failure", reason=type(exc).__name__)
        if isinstance(exc, subprocess.CalledProcessError):
            report["worker_returncode"] = exc.returncode
        if isinstance(exc, subprocess.TimeoutExpired):
            report["worker_timeout_seconds"] = exc.timeout
        halt = True
    report["finished_at"] = wire.utc()
    digest = wire.write(folder / "report.json", report)
    wire.write(folder / "seal.json", {"started_sha256": marker, "report_sha256": digest})
    return halt


def rerun(
    directory,
    *,
    registration_sha256,
    eligibility,
    output=None,
    run=None,
    installs=None,
    timeout=10.0,
    ledger_tip=None,
):
    """Validate every closed delivery before processing any. No output means audit only."""
    root = _folder(Path(directory))
    _require(_seconds(timeout) and 0 < timeout <= 60, "Invalid sandbox timeout")
    timeout = float(timeout)
    plan, flags, env, audit, history = _registered(
        root, registration_sha256, Path(eligibility), ledger_tip
    )
    ids = {r["run"] for r in plan}
    _require(run is None or run in ids, "Unknown run")
    sessions = _folder(root / "sessions")
    _require({p.name for p in sessions.iterdir()} <= ids, "Unscheduled archive")
    tip = audit["summary"]["tip"]
    verified = {}
    for row, state in zip(plan, audit["sessions"], strict=True):
        if state["state"] not in budget.TERMINAL:
            continue
        key = row["run"]
        source, _ = _delivery(_folder(sessions / key), row, state)
        verified[key] = (row, state, source)
    progress = {
        "scheduled": len(plan),
        "closed": len(verified),
        "pending": len(plan) - len(verified),
        "ledger_tip": tip,
        "archived": 0,
        "interrupted": 0,
        "written": 0,
        "halted": False,
    }
    if output is None:
        return progress
    target = Path(output)
    _require(
        not target.resolve().is_relative_to(root.resolve()) and not target.is_symlink(),
        "Keep independent reports separate from the original archive",
    )
    header = {
        "schema": SCHEMA,
        "registration_sha256": registration_sha256,
        "engine_tree_sha256": dispatch.TREE,
        "sandbox_timeout": timeout,
        "review_software_sha256": dispatch.hash_file(Path(__file__)),
    }
    if not target.exists():
        target.mkdir(mode=0o700, parents=True)
        wire.write(target / "batch.json", header)
    _same(_object(_folder(target) / "batch.json"), header, "Different reproduction batch")
    _require(
        {p.name for p in target.iterdir()} <= {"batch.json", *verified},
        "Unbound prior reports or missing original deliveries",
    )
    pending = []
    for key, (row, state, source) in verified.items():
        identity = {
            "run": key,
            "arm": row["arm"],
            "eligible": flags[row["id"]],
            "registration_sha256": registration_sha256,
            **source,
        }
        folder = target / key
        if folder.exists():
            progress[_previous(folder, identity, history)] += 1
        elif run is None or key == run:
            pending.append((row, state, source, identity))
    runtime = None
    solved = [item[-1] for item in pending if item[-1]["answer_status"] == "solved"]
    if solved:
        runtime = _runtime(
            root,
            installs,
            env,
            arms={job["arm"] for job in solved},
            need_lean=any(job["arm"] == "C" and job["eligible"] for job in solved),
        )
    for row, state, source, identity in pending:
        key = row["run"]
        fresh, parsed = _delivery(_folder(sessions / key), row, state)
        _same(fresh, source, "Delivery changed after the integrity check")
        progress["halted"] = _save(target / key, identity, tip, parsed, runtime, timeout)
        progress["written"] += 1
        if progress["halted"]:
            break
    return progress


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("--registration-sha256", required=True)
    parser.add_argument("--eligibility", type=Path, required=True)
    parser.add_argument("--ledger-tip")
    parser.add_argument("--engine-b", type=Path)
    parser.add_argument("--engine-c", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--timeout", type=float, default=10.0)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--run")
    mode.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    if args.check != (args.output is None):
        parser.error("Supply --output for --run or --all only")
    if bool(args.engine_b) != bool(args.engine_c):
        parser.error("Override both installations together")
    installs = {"B": args.engine_b, "C": args.engine_c} if args.engine_b else None
    try:
        result = rerun(
            args.study,
            registration_sha256=args.registration_sha256,
            eligibility=args.eligibility,
            ledger_tip=args.ledger_tip,
            output=args.output,
            run=args.run,
            installs=installs,
            timeout=args.timeout,
        )
    except (
        ValueError,
        OSError,
        KeyError,
        IndexError,
        TypeError,
        sqlite3.Error,
        RuntimeError,
    ) as exc:
        # A response or archive can contain secrets. Print no exception payload.
        parser.error(f"Archive or worker validation failed ({type(exc).__name__})")
    print(json.dumps(result, sort_keys=True))
    if result["halted"] or result["interrupted"]:
        raise SystemExit(1)


if __name__ == "__main__":
    if sys.argv[1:] == ["--review-worker"]:
        _worker()
    else:
        main()
