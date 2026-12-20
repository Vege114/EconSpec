"""Registered, restart-safe paired trial. See docs/trial-dispatch.md.

Only a custodian should prepare the schedule. Only a designated dispatcher
should run the collection step. A progress display never contains a question,
submission, group result, API error body or credential.
"""

import json
import os
import platform
import re
import shutil
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import ContextVar
from pathlib import Path

if __package__:
    from . import protocol_v2 as design
    from . import trial_budget as budget
    from . import trial_manual as manual
    from . import trial_proof as proof
    from . import trial_sandbox as sandbox
    from . import trial_session as session
    from . import trial_transport as wire
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import protocol_v2 as design
    import trial_budget as budget
    import trial_manual as manual
    import trial_proof as proof
    import trial_sandbox as sandbox
    import trial_session as session
    import trial_transport as wire

ROOT = Path(__file__).resolve().parents[1]
FREEZE = ROOT / "docs/evidence/v3.0/freeze.json"
PRIVATE = ROOT / "output"
RUNS = PRIVATE / "private-sessions-v2"
PROBES = PRIVATE / "private-probes-v2"
LOCKED = "f7779d07b4af9598604c499a1bab15a7f9946b10928a9a1a7fe674aa53a70e98"
COMMITMENTS = "94384fe44c0f8793496320e00f76af26c9cca8e8c9045f67bd83be97afbff295"
TREE = "974cd1f2f62d5458da8caf9441cfd450cc840d941a13c486ec035017f15cfabc"
LEAN_SHA256 = "9544be237d91099efe1db8cb97d0c359fa13aa94f565e9972bfb8b63abbcb437"
PROBE_CAP = 3 * budget.PICO
MAX_BLOCKS = 12
_BATCH_STOP = ContextVar("trial_batch_stop", default=None)
EXAMPLE = {
    "id": "public_dry_run",
    "prompt": "合成接口核对题。研究者询问提高利率如何影响居民储蓄，但未提供偏好、预算、初始财富、收入和利率。请指出需要追问哪些条件。",
    "fields": ["saving"],
    "claims": ["储蓄不变", "消费增加"],
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def hash_file(p):
    return wire.digest(Path(p).read_bytes())


def engine_options(arm, installs):
    if arm == "A":
        return {}
    return {"engine_root": Path(installs[arm]), "engine_sha256": TREE}


def runtime(installs, wheel):
    frozen = design.read(FREEZE)
    require(hash_file(wheel) == frozen["wheel_sha256"], "The frozen wheel has changed")
    require(
        set(installs) == {"B", "C"} and installs["B"] != installs["C"],
        "Two separate installations required",
    )
    sandbox._check_host()
    for root in installs.values():
        require(sandbox.engine_digest(root) == TREE, "Engine tree does not match registration")
    binary = shutil.which("lean")
    require(binary and Path(binary).is_absolute(), "Pin an absolute Lean directory")
    require(hash_file(binary) == LEAN_SHA256, "Expected the audited Lean 4.24.0 executable")
    require(platform.python_version() == frozen["python"], "Use the registered Python release")
    return {
        "python": platform.python_version(),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "macos_build": sandbox.BUILD.decode(),
        "lean": "4.24.0",
        "lean_binary_sha256": LEAN_SHA256,
        "engine": frozen["git"],
        "wheel_sha256": frozen["wheel_sha256"],
        "engine_tree_sha256": TREE,
    }


def templates():
    rows = {}
    for arm in design.ARMS:
        docs, sha = manual.build_manual(arm)
        configs = {}
        for label, system in wire.SYSTEMS.items():
            config = session._configure(
                system["model"], arm, EXAMPLE, docs, True if arm == "C" else None
            )
            wire.validate_request(
                dict(config, input=[], tool_choice="auto", max_output_tokens=16384),
                system["model"],
                arm,
            )
            configs[label] = config
        rows[arm] = {
            "manual_sha256": sha,
            "manual": manual.manual_manifest(docs),
            "requests": configs,
        }
    return rows


def dispatch_locks():
    file = PRIVATE / "private-dispatch-v2.lock.json"
    require(hash_file(file) == LOCKED, "Dispatch index differs from the custodian lock")
    data = design.read(file)
    require(
        set(data) == set(design.item_ids(design.read(design.PUBLIC))), "Incomplete dispatch index"
    )
    return data


def question(name, locks):
    require(name in locks and re.fullmatch("[a-zA-Z0-9_-]+", name), "Unknown item")
    raw = (PRIVATE / "private-dispatch-v2" / f"{name}.json").read_bytes()
    require(wire.digest(raw) == locks[name], "Question changed after qualification")
    data = json.loads(raw)
    require(data["id"] == name and set(data) == set(EXAMPLE), "Bad dispatch copy")
    return data


def _schedule(directory, create):
    require(hash_file(design.PUBLIC) == COMMITMENTS, "Commitments changed")
    seed = directory / "seed.bin"
    if create:
        wire.write(seed, os.urandom(32))
    raw = seed.read_bytes()
    plan = design.schedule(design.item_ids(design.read(design.PUBLIC)), raw)
    if create:
        wire.write(directory / "allocation.json", plan)
    require((directory / "allocation.json").read_bytes() == wire.encode(plan), "Different schedule")
    return plan, {
        "seed_sha256": wire.digest(raw),
        "schedule_sha256": wire.digest(wire.encode(plan)),
    }


def _software():
    names = [
        "protocol_v2",
        "trial_budget",
        "trial_review",
        "trial_sandbox",
        "trial_submission",
        "trial_manual",
        "trial_reproduction",
        "trial_rerun",
        "trial_audits",
        "trial_packets",
        "trial_proof",
        "trial_session",
        "trial_transport",
        "trial_dispatch",
        "trial_tables",
    ]
    return {k + ".py": hash_file(Path(__file__).with_name(k + ".py")) for k in names}


def _prerequisites():
    eligibility = PRIVATE / "private-theorem-decision-v2"
    files = [eligibility / "eligible.json", eligibility / "review.json"]
    assignment = design.read(files[0])
    require(
        set(assignment) == set(design.item_ids(design.read(design.PUBLIC)))
        and all(type(v) is bool for v in assignment.values()),
        "Incomplete theorem scope audit",
    )
    pins = {p.name: hash_file(p) for p in files}
    require(
        pins
        == {
            "eligible.json": "9fb67a908d5b37cf5344ed4782bd1ce2f0f8cfb3cdd09e7050ab8bb9e9b0c1ce",
            "review.json": "516cfd2e19bb0472d4ce95e6deb0142a01327e3673fcecc58da0b2f355b81d58",
        },
        "The adjudicated scope changed before allocation",
    )
    return pins


def registration(plan, locks, environment, ledger, probe_digests, eligibility):
    require(len(plan) == 2160, "Incomplete session plan")
    return {
        "schema": "econspec.study.registration.v2",
        "provider": "OpenAI Responses API",
        "preregistration_sha256": COMMITMENTS,
        "dispatch_index_sha256": LOCKED,
        "environment": environment,
        "software": _software(),
        "schedule": locks,
        "eligibility": eligibility,
        "installed_examples": "The public Python library and required data are readable. Bundled examples, static pages, formal sources and archived pilot answers are denied to submitted programs. Separate assigned manuals and a trusted C-only certificate callback.",
        "isolation": "Separate model conversations, no prompt cache breakpoints, no store, fresh network-denied macOS sandbox per Python invocation. AI roles share one host and account. No third-party escrow.",
        "sessions": len(plan),
        "budget": design.BUDGET,
        "concurrent_blocks": MAX_BLOCKS,
        "accounting": wire.PRICING,
        "ledger_sha256": ledger.fingerprint,
        "preflight_cap_usd": "3",
        "total_cap_usd": "60",
        "probes": probe_digests,
        "model_version_limit": "Only public snapshot IDs shown by the provider. No guarantee against upstream behavioral changes.",
        "arms": templates(),
    }


def prepare(directory, installs, wheel, probes):
    for tag in design.SYSTEMS:
        require(tag in probes, "Missing system preflight verification")
    environment = runtime(installs, wheel)
    prerequisite = _prerequisites()
    index = dispatch_locks()
    for name in index:
        session._configure(wire.SYSTEMS["S1"]["model"], "A", question(name, index), {}, None)
    directory.mkdir(mode=0o700, exist_ok=False)
    (directory / "sessions").mkdir(mode=0o700)
    plan, locks = _schedule(directory, True)
    ledger = budget.Budget.create(directory / "ledger.sqlite", plan, wire.PRICING)
    data = registration(plan, locks, environment, ledger, probes, prerequisite)
    wire.write(directory / "runtime.json", {"installs": installs, "wheel": str(wheel)})
    return wire.write(directory / "registration.json", data)


def remaining(stop, maximum):
    available = stop - time.monotonic()
    if available <= 0:
        raise TimeoutError
    return min(maximum, available)


def handle(directory, row, ledger, send, installs, locks):
    """Process one new delivery. No shared conversation, output or retrieval state."""
    name = row["run"]
    item = question(row["id"], locks)
    folder = directory / "sessions" / name
    require(not folder.exists(), "Original session directory already exists")
    arm = row["arm"]
    options = engine_options(arm, installs)
    deadline = time.monotonic() + design.BUDGET["wall_seconds"]
    journal = wire.Journal(folder, row, ledger, send, deadline, stop=_BATCH_STOP.get())

    def run(source):
        try:
            output = sandbox.run_python(source, arm=arm, timeout=remaining(deadline, 30), **options)
        except sandbox.SandboxUnavailable:
            journal.halt = True
            raise
        return journal.log_local("python", source, output)

    def check(request):
        outcome = proof.check_certificate(request, timeout=remaining(deadline, 60), **options)
        if outcome["status"] == "error" and outcome.get("reason") == "worker_unavailable":
            journal.halt = True
        return journal.log_local("lean", request, outcome)

    result = session.run_session(
        model=journal.model,
        arm=arm,
        question=item,
        request=journal.request,
        python=run,
        documents=manual.build_manual(arm)[0],
        lean=check if arm == "C" else None,
        deadline=deadline,
        on_turn=journal.on_turn,
    )
    journal.close(result)
    if journal.halt:
        raise RuntimeError("Transmission, metering or worker failed. Reconcile before resuming.")


def progress(ledger):
    status = ledger.audit()["summary"]
    return {k: v for k, v in status.items() if k != "state_counts"} | {
        "closed": sum(status["state_counts"].get(k, 0) for k in budget.TERMINAL)
    }


def run_blocks(directory, rows, ledger, worker, *, parallel=MAX_BLOCKS, report=None):
    """Run blocks concurrently in registered order. Sequence treatments within each block."""
    if __package__:
        from . import trial_rerun as replay
    else:
        import trial_rerun as replay

    require(1 <= parallel <= MAX_BLOCKS and len(rows) % 3 == 0, "Invalid block plan")
    audit = ledger.audit()
    done = {s["run"] for s in audit["sessions"] if s["state"] in budget.TERMINAL}
    registered = {row["run"]: row for row in rows}
    require(not audit["summary"]["locked"], "Ledger locked")
    for info in audit["sessions"]:
        path = directory / "sessions" / info["run"]
        if info["run"] in done:
            require(
                (path / "receipt.json").is_file() and (path / "session.json").is_file(),
                "Missing original receipt",
            )
            replay._delivery(replay._folder(path), registered[info["run"]], info)
        else:
            require(
                info["state"] == "unstarted" and not path.exists(),
                "Interrupted exchange requires reconciliation",
            )
    blocks = iter(
        [
            rows[i : i + 3]
            for i in range(0, len(rows), 3)
            if any(r["run"] not in done for r in rows[i : i + 3])
        ]
    )
    stop = threading.Event()

    def execute(block):
        token = _BATCH_STOP.set(stop)
        try:
            for row in block:
                if stop.is_set():
                    break
                if row["run"] not in done:
                    worker(row)
        except BaseException:
            stop.set()
            raise
        finally:
            _BATCH_STOP.reset(token)

    with ThreadPoolExecutor(max_workers=parallel) as pool:
        futures = set()
        while True:
            while not stop.is_set() and len(futures) < parallel:
                block = next(blocks, None)
                if block is None:
                    break
                futures.add(pool.submit(execute, block))
            if not futures:
                break
            finished, futures = wait(futures, return_when=FIRST_COMPLETED)
            for task in finished:
                task.result()
            if report:
                report()
    return progress(ledger)


def _probe_payload(tag):
    # Exercise the closed schema and all three function declarations without
    # using a real item, charging for a hosted tool or starting a worker.
    model = wire.SYSTEMS[tag]["model"]
    payload = session._configure(model, "C", EXAMPLE, manual.build_manual("C")[0], True)
    payload.update(
        input=[{"role": "user", "content": wire.encode(EXAMPLE).decode()}],
        max_output_tokens=2048,
        tool_choice="none",
    )
    wire.validate_request(payload, model, "C")
    return payload


def probe(directory, tag, send):
    """Burn one exclusive slot before dispatch. No slot is ever refunded."""
    payload = _probe_payload(tag)
    quote = budget.quote_pico(wire.PRICING, tag, payload["max_output_tokens"])
    max_quote = max(budget.quote_pico(wire.PRICING, s, budget.MAX_OUTPUT) for s in design.SYSTEMS)
    require(
        quote <= max_quote and PROBE_CAP + budget._config(wire.PRICING)["cap"] <= budget.HARD_CAP,
        "Preflight and study exceed the approved ceiling",
    )
    directory.mkdir(mode=0o700, exist_ok=True)
    for i in range(PROBE_CAP // max_quote):
        path = directory / f"probe-{i + 1:02}"
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            continue
        break
    else:
        raise budget.LimitExceeded("Preflight capacity exhausted")
    raw = wire.encode(payload)
    wire.write(path / "request.json", raw)
    wire.write(path / "reservation.json", {"at": wire.utc(), "system": tag, "max_pico": quote})
    code, body = send(raw, 90)
    wire.write(path / "response.bin", body)
    arrival = {"http_status": code, "at": wire.utc(), "sha256": wire.digest(body)}
    wire.write(path / "arrival.json", arrival)
    meta = _probe_result(tag, payload, quote, arrival, body)
    wire.write(path / "result.json", meta)
    return meta


def _probe_result(tag, payload, quote, arrival, body):
    meta = {
        "system": tag,
        **arrival,
        "request_sha256": wire.digest(wire.encode(payload)),
        "ok": False,
    }
    if arrival["http_status"] != 200:
        return meta
    try:
        reply = wire.submission._decode(body.decode("utf-8"))
        if not isinstance(reply, dict):
            return meta
        basis, charge = budget._charge(
            {"reserved_pico": quote, "max_output_tokens": payload["max_output_tokens"]},
            budget._card(wire.PRICING, tag),
            budget._tiered_usage(reply.get("usage")),
            wire.observed_model(reply, payload["model"]),
        )
        meta.update(basis=basis, charge_pico=charge)
        if basis == "metered" and reply.get("status") == "completed":
            calls, submission = session._output(reply, payload["tools"], set())
            if not calls and submission is not None:
                parsed = wire.submission.parse_submission(submission, EXAMPLE["id"])
                meta["ok"] = parsed["receipt_status"] == "submitted"
    except (session._Stop, ValueError, TypeError, RecursionError):
        # Refusal and malformed output are failed probes; retain their original bytes.
        pass
    return meta


def qualified(directory):
    result = {}
    for path in sorted(directory.glob("probe-*/result.json")):
        meta = design.read(path)
        if not meta["ok"]:
            continue
        hold = design.read(path.parent / "reservation.json")
        tag = hold["system"]
        payload = _probe_payload(tag)
        quote = budget.quote_pico(wire.PRICING, tag, payload["max_output_tokens"])
        arrival = design.read(path.parent / "arrival.json")
        body = (path.parent / "response.bin").read_bytes()
        require(
            set(arrival) == {"http_status", "sha256", "at"}
            and wire.digest(body) == arrival["sha256"]
            and quote == hold["max_pico"]
            and (path.parent / "request.json").read_bytes() == wire.encode(payload)
            and wire.encode(_probe_result(tag, payload, quote, arrival, body)) == path.read_bytes(),
            "Preflight changed",
        )
        result.setdefault(tag, meta)
    return result


def collect(directory, expected, probes, send):
    """Only the originally registered release, prompts and allocation can run."""
    require(
        hash_file(directory / "registration.json") == expected,
        "Mismatch with the published registration hash",
    )
    options = design.read(directory / "runtime.json")
    environment = runtime(options["installs"], options["wheel"])
    plan, locks = _schedule(directory, False)
    ledger = budget.Budget(directory / "ledger.sqlite")
    data = registration(plan, locks, environment, ledger, probes, _prerequisites())
    require(wire.digest(wire.encode(data)) == expected, "Configuration changed after registration")
    index = dispatch_locks()
    last = time.monotonic()

    def report():
        nonlocal last
        if time.monotonic() - last >= 60:
            print(json.dumps(progress(ledger)), flush=True)
            last = time.monotonic()

    def worker(row):
        handle(directory, row, ledger, send, options["installs"], index)

    return run_blocks(directory, plan, ledger, worker, report=report)


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="task", required=True)
    cmds.add_parser("status")
    cmds.add_parser("models")
    check = cmds.add_parser("probe")
    check.add_argument("system", choices=design.SYSTEMS)
    register = cmds.add_parser("prepare")
    register.add_argument("--wheel", type=Path, required=True)
    register.add_argument("--engine-b", required=True)
    register.add_argument("--engine-c", required=True)
    run = cmds.add_parser("collect")
    run.add_argument("--registration-sha256", required=True)
    args = parser.parse_args(argv)
    if args.task == "status":
        result = progress(budget.Budget(RUNS / "ledger.sqlite"))
    elif args.task == "prepare":
        digest = prepare(
            RUNS, {"B": args.engine_b, "C": args.engine_c}, args.wheel.resolve(), qualified(PROBES)
        )
        result = {"registration_sha256": digest}
    else:
        require(
            sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode,
            "Run the authorized client with python3 -I -B -S",
        )
        client = wire.Responses(os.environ.pop("OPENAI_API_KEY", ""))
        if args.task == "models":
            result = client.available()
        elif args.task == "probe":
            require(not RUNS.exists(), "Preflight closed after schedule creation")
            result = probe(PROBES, args.system, client.send)
        else:
            result = collect(RUNS, args.registration_sha256, qualified(PROBES), client.send)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
