"""Rebuild the paired study from its independently pinned, offline public archive.

Read only data from the archive. Never import the reference generator or run a
submitted program. The registered verifier and analysis scripts come from this
checkout. See docs/trial-release.md for what is and is not reproducible here.
"""

import argparse
import hashlib
import json
import re
import runpy
import stat
import sys
import tempfile
import zipfile
from collections import defaultdict
from io import BytesIO
from pathlib import Path

if __package__:
    from . import protocol_v2 as design
    from . import trial_ballots as ballots
    from . import trial_packets as packets
    from . import trial_review as review
    from . import trial_submission as submission
    from . import trial_tables as tables
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import protocol_v2 as design
    import trial_ballots as ballots
    import trial_packets as packets
    import trial_review as review
    import trial_submission as submission
    import trial_tables as tables

ROOT = design.PUBLIC.parent
PUBLISHED_ARCHIVE = "c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959"
PUBLISHED_LOCK = "3e7737ec6a5215c5050b484e9efd06e947fbb1b693bce6786b82f7994e91d22c"
REGISTRATION = "78fe2d66ed80a31aa86673f0b1b312a71af0e919fd26041bc6bf7da2b5741b16"
COLLECTION = "e9f3a71c250ae020a89144bb992bd91ecb328055897e3c55b6b41fe9741ae0aa"
ACCOUNTING = "83222039e34f2074bc74c96b97ff7394d35df32b100c330b37d5abe74f373f41"
DISPUTED = "5b81cbbe1f9a9160e4fdd842e4ea8850235abea2318ec652625aac4423b37633"
LOCK = "econspec.study.blind-lock.v2"
BOUND = frozenset(
    {
        "deliveries.json",
        "changes.json",
        "reviews/first.json",
        "reviews/second.json",
        "reviews/third.json",
        "audits.json",
        "accounting.json",
        "replays.json",
        "deviations.json",
    }
)
FIXED = frozenset(
    {
        "seed.bin",
        "eligible.json",
        "theorem-review.json",
        "disputed-ids.json",
        "opening/salts.json",
        "opening/build.py",
        "opening/audit.py",
        "opening/handoff.md",
    }
)
MAX_FILE = 72 * 1024 * 1024
MAX_EXPANDED = 256 * 1024 * 1024
MAX_ZIP = 90 * 1024 * 1024
HASH = re.compile("[0-9a-f]{64}")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    return packets._decode(raw)


def binary(path, limit=MAX_FILE):
    path = Path(path)
    need(path.is_file() and not path.is_symlink(), "Missing or linked input")
    need(path.stat().st_size <= limit, "Oversized input")
    with path.open("rb") as handle:
        data = handle.read(limit + 1)
    need(len(data) <= limit, "Oversized input")
    return data


def registration():
    raw = binary(ROOT / "registration.json")
    need(digest(raw) == REGISTRATION, "Registration changed")
    reg = decode(raw)
    need(digest(binary(design.PUBLIC)) == reg["preregistration_sha256"], "Commitments changed")
    for name, sha in reg["software"].items():
        need(digest(binary(Path(__file__).with_name(name))) == sha, "Registered code drift")
    return reg


def members(ids):
    return (
        BOUND
        | FIXED
        | {f"opening/{part}/{key}.json" for key in ids for part in ("questions", "references")}
    )


def unpack(path, expected, names):
    """Only read allowlisted regular files, after checking the independent archive digest."""
    data = binary(path, MAX_ZIP)
    need(digest(data) == expected, "Archive SHA-256 mismatch")
    with zipfile.ZipFile(BytesIO(data)) as bundle:
        infos = bundle.infolist()
        need(
            len(infos) == len(names) and set(bundle.namelist()) == names, "Wrong archive inventory"
        )
        need(sum(f.file_size for f in infos) <= MAX_EXPANDED, "Expanded archive too large")
        files = {}
        for info in infos:
            need(
                info.orig_filename == info.filename
                and not info.flag_bits & 1
                and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                and info.file_size <= MAX_FILE,
                "Invalid archive member",
            )
            files[info.filename] = bundle.read(info)
            need(len(files[info.filename]) == info.file_size, "Truncated archive")
    return files


def verify_design(files, reg, ids):
    """Reopen the original commitments with the verifier from the trusted source tree."""
    seed = files["seed.bin"]
    need(digest(seed) == reg["schedule"]["seed_sha256"], "Seed mismatch")
    plan = design.schedule(ids, seed)
    need(review.digest(plan) == reg["schedule"]["schedule_sha256"], "Schedule mismatch")
    for key, name in (("eligible.json", "eligible.json"), ("review.json", "theorem-review.json")):
        need(digest(files[name]) == reg["eligibility"][key], "Theorem review mismatch")
    eligible = decode(files["eligible.json"])
    need(
        eligible.keys() == set(ids) and all(type(v) is bool for v in eligible.values()),
        "Invalid eligibility",
    )
    need(digest(files["disputed-ids.json"]) == DISPUTED, "Disputed items changed")
    disputed = decode(files["disputed-ids.json"])
    need(
        isinstance(disputed, list)
        and len(disputed) == len(set(disputed)) == 5
        and set(disputed) <= set(ids),
        "Invalid disputed list",
    )
    verify = runpy.run_path(str(ROOT / "verify.py"))["verify"]
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for name in sorted(members(ids)):
            if name.startswith("opening/"):
                target = root / name.removeprefix("opening/")
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(files[name])
        references = verify(root, design.PUBLIC)
    ballots.verify_opening(files, references)
    return plan, references, eligible, disputed


def check_questions(files, reg, plan, events):
    """Bind each registered on-wire first request to the opened economic question."""
    initial = {}
    for event in events:
        if event["kind"] == "reserve":
            initial.setdefault(event["run"], event["request_sha256"])
    need(set(initial) == {row["run"] for row in plan}, "Missing first requests")
    locks, prompts = {}, {}
    for item in sorted({row["id"] for row in plan}):
        source = decode(files[f"opening/questions/{item}.json"])
        question = {k: source[k] for k in ("id", "prompt", "fields", "claims")}
        need(question["id"] == item, "Different item in released question")
        copy = json.dumps(question, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        locks[item] = digest(copy.encode())
        prompts[item] = json.dumps(
            question, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        )
    need(review.digest(locks) == reg["dispatch_index_sha256"], "Dispatch copy mismatch")
    for row in plan:
        template = reg["arms"][row["arm"]]["requests"][row["system"]]
        payload = {
            **template,
            "input": [{"role": "user", "content": prompts[row["id"]]}],
            "max_output_tokens": reg["budget"]["generated_tokens"],
            "tool_choice": "auto",
        }
        need(review.digest(payload) == initial[row["run"]], "First request mismatch")


def raw_receipts(mapping, deliveries):
    """Parse first submissions again. No submission is inferred from an API error."""
    need(isinstance(deliveries, dict) and deliveries.keys() == mapping.keys(), "Delivery coverage")
    raw, receipts = {}, []
    for run, item in sorted(mapping.items()):
        entry = deliveries[run]
        need(
            set(entry)
            == {"receipt_status", "source_sha256", "received_at", "error", "raw_submission"},
            "Unexpected delivery metadata",
        )
        status = entry["receipt_status"]
        need(status in ("submitted", "invalid", "error", "timeout"), "Unknown delivery status")
        raw[run] = original = entry["raw_submission"]
        need(original is None or isinstance(original, str), "Invalid original text")
        fields = {
            "run": run,
            "source_sha256": entry["source_sha256"],
            "received_at": entry["received_at"],
        }
        if original is not None and status in ("submitted", "invalid"):
            parsed = submission.parse_submission(original, item)
            need(
                parsed["receipt_status"] == status and parsed["error"] == entry["error"],
                "Submission parsing disagrees with archive",
            )
            receipt = submission.make_receipt(parsed, **fields)
        else:
            need(status != "submitted", "Missing original submission")
            receipt = {
                **fields,
                "receipt_status": status,
                "answer": None,
                "summary": None,
                "error": entry["error"],
            }
        receipts.append(receipt)
    return raw, receipts


def verify_lock(lock, files):
    need(lock["schema"] == LOCK and lock["registration_sha256"] == REGISTRATION, "Wrong study")
    pins = {
        "ledger_tip",
        "prepared_sha256",
        "joined_sha256",
        "audit_manifest_sha256",
        "findings_sha256",
        "raw_batch",
        "batch",
        "reviewed_sha256",
        "agreement_sha256",
    }
    need(
        set(lock) == pins | {"schema", "registration_sha256", "files"}
        and all(isinstance(lock[key], str) and HASH.fullmatch(lock[key]) for key in pins),
        "Missing or unexpected handoff field",
    )
    need(set(lock["files"]) == BOUND, "Incomplete pre-unblinding lock")
    for name in BOUND:
        need(digest(files[name]) == lock["files"][name], f"Locked input mismatch in {name}")


def audit_binding(lock, replay):
    manifest = {
        "schema": "econspec.trial.audits.v2",
        "batch_sha256": replay["batch_sha256"],
        "count": len(replay["rows"]),
        "registration_sha256": REGISTRATION,
        "ledger_tip": lock["ledger_tip"],
        "findings_sha256": lock["findings_sha256"],
        "audits_sha256": lock["files"]["audits.json"],
    }
    need(
        review.digest(manifest) == lock["audit_manifest_sha256"]
        and replay["receipts_sha256"] == lock["batch"],
        "Reproduction audit seal changed",
    )


def bind_logs(replays, accounting, tip):
    """Each attempt must refer to the same conversation and ledger history."""
    need(
        replays["registration_sha256"] == accounting["registration_sha256"] == REGISTRATION
        and replays["ledger_tip"] == accounting["ledger_tip"] == tip,
        "Mixed study logs",
    )
    history = defaultdict(list)
    for event in accounting["events"]:
        history[event["run"]].append(event)
    for row in replays["rows"]:
        events = history.pop(row["run"], None)
        need(events and row["events_sha256"] == review.digest(events), "Different replay history")
    need(not history, "Missing replay history")


def check_roles(archivist, forms, audits):
    names = [archivist]
    for form in forms:
        if form is not None:
            need(set(form) == {"schema", "batch", "reviewer", "rows"}, "Extra review metadata")
            names.append(form["reviewer"])
    # The replay verifier checks the same auditor on every technical finding.
    attribution = re.match(
        r"(?:reproduction_sha256=[0-9a-f]{64} \| )?auditor=([A-Za-z0-9_-]{1,48}) ",
        audits[0]["evidence"],
    )
    need(attribution is not None, "Missing technical auditor")
    names.append(attribution[1])
    need(len({name.lower() for name in names}) == len(names), "Overlapping review roles")


def reconstruct(plan, eligible, files, lock):
    mapping = review.registry(plan, eligible.keys())
    texts, raw = raw_receipts(mapping, decode(files["deliveries.json"]))
    original_hash = review.digest(review.index(raw, mapping.keys(), "original receipts"))
    need(original_hash == lock["raw_batch"], "Original receipts changed")
    changes = decode(files["changes.json"])
    receipts = packets.redact(raw, mapping, changes, original_hash)
    need(review.prepare(mapping, receipts)["batch"] == lock["batch"], "Anonymous receipts changed")
    first, second, third = [
        decode(files[f"reviews/{k}.json"]) for k in ("first", "second", "third")
    ]
    audits = decode(files["audits.json"])
    merged, agreement = review.merge(mapping, receipts, first, second, audits, third)
    check_roles(changes["archivist"], (first, second, third), audits)
    need(all(a["eligible"] is eligible[mapping[a["run"]]] for a in audits), "Eligibility drift")
    need(review.digest(merged) == lock["reviewed_sha256"], "Final reviews changed")
    need(review.digest(agreement) == lock["agreement_sha256"], "Review agreement changed")
    return texts, receipts, first, second, third, audits, merged, agreement


def check_closed(meter, accounting, reg, costs):
    collection = binary(ROOT / "collection.json")
    need(digest(collection) == COLLECTION, "Published collection record changed")
    need(review.digest(accounting) == ACCOUNTING, "Independent meter export changed")
    meter.check_collection(accounting, reg, costs, decode(collection))


def _measured_cost_labels(markdown):
    """Name what was measured without changing the registered generator or data."""
    replacements = {
        "| 实付美元 |": "| 按用量估价（美元） |",
        "| 内核秒 |": "| 证书检查秒 |",
        "复算用时已含内核用时。": (
            "美元数按登记费率与完整会话用量估计，未核对实际扣款。"
            "缺测请求的预算预留另见[计量记录](meter.json)。"
            "复算用时包含证书检查，其中包括生成、编译和核对公理。"
        ),
    }
    for original, label in replacements.items():
        need(markdown.count(original) == 1, "Unexpected registered cost labels")
        markdown = markdown.replace(original, label)
    return markdown


def rebuild(files, lock):
    """Validate provenance, replay the merge and return anonymous paper outputs."""
    if __package__:
        from . import trial_breakdown as breakdown
        from . import trial_meter as meter
        from . import trial_replay_log as replay
        from . import trial_review_stats as stats
    else:
        import trial_breakdown as breakdown
        import trial_meter as meter
        import trial_replay_log as replay
        import trial_review_stats as stats

    reg = registration()
    ids = design.item_ids(design.read(design.PUBLIC))
    need(set(files) == members(ids), "Incomplete release")
    verify_lock(lock, files)
    plan, refs, eligible, disputed = verify_design(files, reg, ids)
    texts, receipts, first, second, third, audits, merged, agreement = reconstruct(
        plan, eligible, files, lock
    )
    accounting = decode(files["accounting.json"])
    costs = meter.verify(
        accounting,
        registration=reg,
        plan=plan,
        audits=audits,
        ledger_tip=lock["ledger_tip"],
        receipts=receipts,
    )
    check_closed(meter, accounting, reg, costs)
    check_questions(files, reg, plan, accounting["events"])
    replay_log = decode(files["replays.json"])
    audit_binding(lock, replay_log)
    bind_logs(replay_log, accounting, lock["ledger_tip"])
    replays = replay.verify(
        replay_log,
        plan=plan,
        receipts=receipts,
        audits=audits,
        submissions=texts,
    )
    results = design.analyze(plan, refs, merged)
    exhibits = tables.render(results, disputed_ids=disputed)
    exhibits["tables.md"] = _measured_cost_labels(exhibits["tables.md"])
    reviews = stats.render(plan, receipts, first, second, audits, third)
    detail = breakdown.render(results, receipts, merged)
    need(
        len(exhibits | reviews | detail) == len(exhibits) + len(reviews) + len(detail),
        "Duplicate exhibit",
    )
    return {
        **exhibits,
        **reviews,
        **detail,
        "meter.json": pretty(costs),
        "replay.json": pretty(replays),
    }, {"results.json": results, "agreement.json": agreement, "reviewed.json": merged}


def pretty(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def read_lock(path, expected_archive):
    """Check all lock bytes for this edition, including provenance outside the bundle."""
    raw = binary(path)
    if expected_archive == PUBLISHED_ARCHIVE:
        need(digest(raw) == PUBLISHED_LOCK, "Published blind lock changed")
    return raw


def reproduce(bundle, expected, lock_path, *, output=None, compare=None):
    ids = design.item_ids(design.read(design.PUBLIC))
    lock = decode(read_lock(lock_path, expected))
    outputs, detail = rebuild(unpack(bundle, expected, members(ids)), lock)
    if compare is not None:
        for name, text in outputs.items():
            need(binary(compare / name) == text.encode(), f"Exhibit mismatch in {name}")
    if output is not None:
        output.mkdir(mode=0o700, parents=True, exist_ok=False)
        for name, text in outputs.items():
            (output / name).write_bytes(text.encode())
        for name, data in detail.items():
            (output / name).write_bytes(pretty(data).encode())
    return {
        "sessions": len(detail["reviewed.json"]),
        "exhibits": len(outputs),
        "compared": compare is not None,
        "archive_sha256": expected,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--lock", type=Path, required=True)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        info = reproduce(
            args.bundle, args.sha256, args.lock, output=args.output, compare=args.compare
        )
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(info, sort_keys=True))


if __name__ == "__main__":
    main()
