"""Prepare private receipt records, split blind reviews by item and join returned forms.

Offline only. The registration, ledger endpoint and subsequent seals must come
from independent custody. No program execution, new submissions or scoring.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import unicodedata
from copy import deepcopy
from pathlib import Path

if __package__:
    from . import trial_rerun as rerun
    from . import trial_review as review
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_rerun as rerun
    import trial_review as review

SCHEMA = "econspec.trial.packets.v2"
ITEMS, PER_ITEM = 360, 6
RUNS = ITEMS * PER_ITEM
SHA = re.compile(r"[0-9a-f]{64}")
ALIAS = re.compile(r"[A-Za-z0-9_-]{1,48}")
wire = rerun.wire

# These are tripwires for the archivist, never automatic substitutions.
# In particular, do not rewrite equations, numbers, ambiguous claims or mistakes.
SIGNALS = {
    "tool": r"econspec|openai|chatgpt|gpt[-_. ]?\d|python|anthropic|"
    r"claude|gemini|codex|deepseek|matlab|wolfram|jupyter|numpy|scipy|sympy|"
    r"(?<![a-z0-9])(?:lean\d*|luna)(?![a-z0-9])|manual\s*(?:\(|工具)|工具\s*manual|"
    r"run_(?:model|python|lean)|export_experiment|make_record|check_certificate|"
    r"lean_(?:scope|request)|replay_instructions|"
    r"independent_method|(?:工具|模型|供应商|引擎|系统)\s*(?:名称|版本|编号|代号)\s*[:=]",
    "assignment": r"(?:组别?|方法|系统|实验臂|分组|arm|group|system|treatment)[\s_:=#-]*"
    r"(?:[abc]|s[12]|[12])(?![a-z0-9])|(?<![a-z0-9])(?:[abc][ _-]*(?:组|方法|arm)|"
    r"s[12](?![a-z0-9]))",
    "location": r"(?:https?|file|ftp)://|www\.|[a-z]:[\\/]|\\\\|(?:\.{1,2}|~)/|"
    r"/(?:users|home|private|var|tmp|opt|etc|usr|root|mnt|volumes|workspace|data)/|"
    r"(?:^|[\s=:(])/[a-z0-9_.-]+/|\.(?:py|ipynb|lean|jsonl?|zip|csv|log|sh|txt|md)\b|"
    r"[\w.+-]+@[\w.-]+\.[a-z]{2,}",
    "runtime": r"[0-9a-f]{64}|sha[-_ ]?256|(?:input|output)_tokens|\btokens?\b|"
    r"received_at|elapsed_seconds|[0-9]{4}-[0-9]{2}-[0-9]{2}[t ]\d\d:\d\d|"
    r"(?:用时|耗时|运行时间|时长|wall[ _-]?time|latency|runtime)\s*[:=约]?\s*\d|"
    r"(?:系统提示词?|原始提示|system prompt|api[_ -]?key|tool[_ -]?call)",
    "program": r"```|~~~|(?<![a-z0-9_])(?:from\s+\S+\s+import\s+|import\s+[a-z_]|"
    r"def\s+\w+\s*\(|(?:print|exec|eval)\s*\(|(?:np|pd|json)\.[a-z_]+\s*\()|"
    r"__[a-z_]+__|(?:源码|源代码|程序代码)\s*[:=]",
}
PATTERNS = {k: re.compile(v, re.IGNORECASE | re.MULTILINE) for k, v in SIGNALS.items()}


class PacketError(ValueError):
    """Only constant, public instructions may appear in these messages."""


def _need(ok, reason):
    if not ok:
        raise PacketError(reason)


def _digest(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def _bytes(path):
    _need(path.is_file() and not path.is_symlink(), "Missing or linked input file")
    return path.read_bytes()


def _folder(path):
    _need(path.is_dir() and not path.is_symlink(), "Missing or linked input directory")
    return path


def _decode(raw):
    # Reuse the strict upstream object decoder (including duplicate key checks)
    # for arrays as well. Reject attempts to add siblings to the temporary key.
    obj = rerun.submission._decode('{"payload":' + raw.decode("utf-8") + "}")
    _need(set(obj) == {"payload"}, "Unexpected JSON content")
    return obj["payload"]


def _pinned(path, expected):
    _need(_digest(expected), "Supply an independently recorded SHA-256")
    raw = _bytes(path)
    _need(wire.digest(raw) == expected, "File does not match its seal")
    return _decode(raw)


def _separate(*paths):
    roots = [p.resolve() for p in paths]
    for i, path in enumerate(roots):
        for other in roots[:i]:
            _need(
                not path.is_relative_to(other) and not other.is_relative_to(path),
                "Keep the archive, packets, returns and new output separate",
            )


def _new(path, *inputs):
    _separate(path, *inputs)
    _need(not path.exists() and not path.is_symlink(), "Use a fresh output directory")


def _write(path, obj):
    raw = (json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    with path.open("xb") as stream:
        stream.write(raw)
    return wire.digest(raw)


def _seal(output, stage, **fields):
    # Written last. A partial directory is not a complete batch.
    return _write(output / "seal.json", {"schema": SCHEMA, "stage": stage, **fields})


def _read_seal(path, expected, stage):
    seal = _pinned(_folder(path) / "seal.json", expected)
    _need(seal["schema"] == SCHEMA and seal["stage"] == stage, "Wrong stage or schema")
    return seal


def signals(value):
    """Return categories only. Never log excerpts or modify the supplied string."""
    _need(review.text(value), "Empty anonymous summary")
    normalized = unicodedata.normalize("NFKC", value)
    found = []
    if any(unicodedata.category(c) == "Cf" for c in normalized):
        found.append("invisible")
    if review.LEAKS.search(value) or review.LEAKS.search(normalized):
        found.append("review")
    return found + [k for k, pattern in PATTERNS.items() if pattern.search(normalized)]


def _screen(receipts):
    flagged = []
    for row in receipts:
        if row["receipt_status"] == "submitted":
            summary = row["summary"]
            _need(
                isinstance(summary, dict) and set(summary) == set(review.SUMMARY),
                "Incomplete six-field summary",
            )
            for key in review.SUMMARY:
                reasons = signals(summary[key])
                if reasons:
                    flagged.append({"run": row["run"], "field": key, "signals": reasons})
        else:
            _need(
                row["receipt_status"] in review.STATUSES
                and row["answer"] is None
                and row["summary"] is None,
                "Invalid absence record",
            )
    return flagged


def _archive(study, registration_sha256, ledger_tip, eligibility):
    """Bracket the read-only verifier with byte checks on the selected inputs."""
    _need(_digest(registration_sha256) and _digest(ledger_tip), "Pin registration and ledger tip")
    registered = _pinned(_folder(study) / "registration.json", registration_sha256)
    schedule_hash = registered["schedule"]["schedule_sha256"]
    flags_hash = registered["eligibility"]["eligible.json"]
    allocation = _pinned(study / "allocation.json", schedule_hash)
    ids = {a["id"] for a in allocation}
    _need(len(ids) == ITEMS and len(allocation) == RUNS, "Expected all 360 items and 2160 runs")
    mapping = review.registry(allocation, ids)
    sessions = _folder(study / "sessions")
    # An unfinished study may not even have a receipt yet. Never invent one.
    before = {}
    for run in sorted(mapping):
        folder = sessions / run
        if folder.exists() and (_folder(folder) / "receipt.json").exists():
            before[run] = wire.digest(_bytes(folder / "receipt.json"))
    progress = rerun.rerun(
        study,
        registration_sha256=registration_sha256,
        eligibility=eligibility,
        ledger_tip=ledger_tip,
        output=None,
    )
    _need(
        progress["scheduled"] == progress["closed"] == RUNS
        and progress["ledger_tip"] == ledger_tip
        and progress["pending"] == 0
        and len(before) == RUNS,
        "Require a complete, closed snapshot at the registered endpoint",
    )
    _pinned(study / "registration.json", registration_sha256)
    _pinned(study / "allocation.json", schedule_hash)
    _pinned(eligibility, flags_hash)
    _need({p.name for p in _folder(sessions).iterdir()} == mapping.keys(), "Session set changed")
    receipts = []
    for run, sha in before.items():
        row = _pinned(_folder(sessions / run) / "receipt.json", sha)
        _need(row["run"] == run, "Receipt run mismatch")
        receipts.append(row)
    return receipts, {
        "registration_sha256": registration_sha256,
        "ledger_tip": ledger_tip,
        "eligibility_sha256": flags_hash,
        "allocation_sha256": schedule_hash,
        "receipt_sha256": before,
        "items": {run: mapping[run] for run in sorted(mapping)},
        "raw_batch": review.digest(review.index(receipts, mapping.keys(), "original receipts")),
    }


def extract(study, *, registration_sha256, ledger_tip, eligibility, output):
    """Archive every original receipt privately and draft an unapproved editing log."""
    _new(output, study)
    receipts, source = _archive(study, registration_sha256, ledger_tip, eligibility)
    flagged = _screen(receipts)
    original = {row["run"]: row for row in receipts}
    output.mkdir(mode=0o700, parents=True)
    raw_sha = _write(output / "original.json", receipts)
    draft = {
        "schema": SCHEMA,
        "raw_batch": source["raw_batch"],
        "archivist": "",
        "reviewed_all": False,
        "changes": [
            {
                "run": flag["run"],
                "field": flag["field"],
                "before": original[flag["run"]]["summary"][flag["field"]],
                "after": "",
                "reason": "",
                "evidence": "",
            }
            for flag in flagged
        ],
    }
    draft_sha = _write(output / "changes.template.json", draft)
    seal = _seal(
        output,
        "source",
        **source,
        original_sha256=raw_sha,
        template_sha256=draft_sha,
        flagged=flagged,
    )
    return {"source_sha256": seal, "rows": len(receipts), "flagged_fields": len(flagged)}


def redact(original, mapping, changes, raw_batch):
    """Apply human-specified changes to summary cells only, retaining original metadata."""
    _need(
        set(changes) == {"schema", "raw_batch", "archivist", "reviewed_all", "changes"}
        and changes["schema"] == SCHEMA
        and changes["raw_batch"] == raw_batch
        and ALIAS.fullmatch(changes["archivist"])
        and changes["reviewed_all"] is True
        and isinstance(changes["changes"], list),
        "Require a matching, completed human review log",
    )
    receipts = deepcopy(original)
    ledger = review.index(receipts, mapping.keys(), "original receipts")
    _need(review.digest(ledger) == raw_batch, "Raw receipt batch changed")
    seen = set()
    for edit in changes["changes"]:
        _need(
            set(edit) == {"run", "field", "before", "after", "reason", "evidence"}
            and all(review.text(v) for v in edit.values()),
            "Record exact old and new text, reason and evidence for each edited field",
        )
        run, key = edit["run"], edit["field"]
        _need(
            run in ledger
            and ledger[run]["receipt_status"] == "submitted"
            and key in review.SUMMARY
            and (run, key) not in seen,
            "Unknown, absent, duplicate or non-summary edit",
        )
        summary = ledger[run]["summary"]
        _need(summary[key] == edit["before"] != edit["after"], "Stale or ineffective edit")
        summary[key] = edit["after"]
        seen.add((run, key))
    _need(not _screen(receipts), "Identity or code indicators remain in anonymous text")
    return receipts


def split(packet, items_per_packet):
    """Balance by anonymous item ID. Keep all six rows, even for missing submissions."""
    _need(
        type(items_per_packet) is int and 1 <= items_per_packet <= ITEMS,
        "Choose between 1 and 360 items per packet",
    )
    by_id = {}
    for row in packet["rows"]:
        by_id.setdefault(row["id"], []).append(row)
    ids = sorted(by_id)
    _need(
        len(ids) == ITEMS
        and all(len(by_id[name]) == PER_ITEM for name in ids)
        and len({r["run"] for r in packet["rows"]}) == RUNS,
        "A packet must cover every item six times",
    )
    count = (ITEMS + items_per_packet - 1) // items_per_packet
    size, extra = divmod(ITEMS, count)
    packets = {}
    start = 0
    for i in range(count):
        end = start + size + (i < extra)
        rows = [r for name in ids[start:end] for r in sorted(by_id[name], key=lambda r: r["run"])]
        packets[f"packet-{i + 1:03}.json"] = {**packet, "rows": rows}
        start = end
    return packets


def prepare(source, changes, *, source_sha256, output, items_per_packet=12):
    """Write coordinator documents and a separate, blind-only packet directory."""
    _new(output, source)
    lock = _read_seal(source, source_sha256, "source")
    original = _pinned(source / "original.json", lock["original_sha256"])
    _pinned(source / "changes.template.json", lock["template_sha256"])
    log = _decode(_bytes(changes))
    receipts = redact(original, lock["items"], log, lock["raw_batch"])
    packet = review.prepare(lock["items"], receipts)
    parts = split(packet, items_per_packet)
    output.mkdir(mode=0o700, parents=True)
    folder = output / "packets"
    folder.mkdir(mode=0o700)
    seal = _seal(
        output,
        "prepared",
        source_sha256=source_sha256,
        raw_batch=lock["raw_batch"],
        batch=packet["batch"],
        items_per_packet=items_per_packet,
        changes_sha256=_write(output / "changes.json", log),
        receipts_sha256=_write(output / "receipts.json", receipts),
        blind_sha256=_write(output / "blind.json", packet),
        files={name: _write(folder / name, form) for name, form in parts.items()},
    )
    return {"prepared_sha256": seal, "packets": len(parts), "rows": len(receipts)}


def _files(directory, expected):
    actual = {path.name for path in _folder(directory).iterdir()}
    _need(actual == set(expected), "Missing, duplicated or extra packet files")


def _blanks(prepared, pin):
    lock = _read_seal(prepared, pin, "prepared")
    log = _pinned(prepared / "changes.json", lock["changes_sha256"])
    receipts = _pinned(prepared / "receipts.json", lock["receipts_sha256"])
    blank = _pinned(prepared / "blind.json", lock["blind_sha256"])
    mapping = {r["run"]: r["id"] for r in blank["rows"]}
    _need(
        lock["batch"] == blank["batch"] and review.prepare(mapping, receipts) == blank,
        "Blind form no longer matches the receipt batch",
    )
    expected = split(blank, lock["items_per_packet"])
    folder = prepared / "packets"
    _files(folder, expected)
    _need(lock["files"].keys() == expected.keys(), "Wrong packet manifest")
    for name, form in expected.items():
        original = _pinned(folder / name, lock["files"][name])
        _need(form == original, "The blank packet set changed")
    return blank, expected, log["archivist"]


def assemble(blank, expected, directory):
    """Check one review against each assigned slice. Preserve every returned vote."""
    _files(directory, expected)
    rows, fingerprints = {}, {}
    reviewer = None
    for name, form in expected.items():
        raw = _bytes(directory / name)
        returned = _decode(raw)
        _need(returned.keys() == form.keys(), "Unexpected review metadata")
        if reviewer is None:
            reviewer = returned["reviewer"]
        _need(returned["reviewer"] == reviewer, "Mixed reviewer aliases")
        # The upstream validator binds batch, schema, exact run set, original
        # summaries, judgments, evidence and all unscored absence fields.
        checked = review._review(form, returned)
        _need(rows.keys().isdisjoint(checked), "Repeated run across review packets")
        rows.update(checked)
        fingerprints[name] = wire.digest(raw)
    _need(len(rows) == len(blank["rows"]), "Incomplete review")
    combined = {**blank, "reviewer": reviewer, "rows": [rows[r["run"]] for r in blank["rows"]]}
    return combined, fingerprints


def join(prepared, first, second, *, prepared_sha256, output):
    """Validate both sets in isolation before writing either combined review."""
    _new(output, prepared, first, second)
    blank, expected, archivist = _blanks(prepared, prepared_sha256)
    left, a = assemble(blank, expected, first)
    right, b = assemble(blank, expected, second)
    aliases = {name.lower() for name in (archivist, left["reviewer"], right["reviewer"])}
    _need(len(aliases) == 3, "Require an independent archivist and two distinct reviewers")
    review.compare(blank, left, right)
    output.mkdir(mode=0o700, parents=True)
    seal = _seal(
        output,
        "joined",
        prepared_sha256=prepared_sha256,
        batch=blank["batch"],
        first_returns=a,
        second_returns=b,
        first_sha256=_write(output / "first.json", left),
        second_sha256=_write(output / "second.json", right),
    )
    return {"joined_sha256": seal, "rows_each": len(blank["rows"])}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="command", required=True)
    raw = cmds.add_parser("extract", help="verify a locked, fully closed intake snapshot")
    raw.add_argument("study", type=Path)
    raw.add_argument("--registration-sha256", required=True)
    raw.add_argument("--ledger-tip", required=True)
    raw.add_argument("--eligibility", type=Path, required=True)
    prepared = cmds.add_parser("prepare", help="apply reviewed summary changes and split")
    prepared.add_argument("source", type=Path)
    prepared.add_argument("changes", type=Path)
    prepared.add_argument("--source-sha256", required=True)
    prepared.add_argument("--items-per-packet", type=int, default=12)
    joined = cmds.add_parser("join", help="validate and reassemble two separate returns")
    joined.add_argument("prepared", type=Path)
    joined.add_argument("first", type=Path)
    joined.add_argument("second", type=Path)
    joined.add_argument("--prepared-sha256", required=True)
    for sub in (raw, prepared, joined):
        sub.add_argument("--output", type=Path, required=True)
    args = vars(parser.parse_args(argv))
    fn = {"extract": extract, "prepare": prepare, "join": join}[args.pop("command")]
    try:
        result = fn(**args)
    except PacketError as exc:
        parser.error(str(exc))
    except (
        AttributeError,
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        OSError,
        RuntimeError,
        ArithmeticError,
        sqlite3.Error,
    ) as exc:
        # An upstream error can contain private answer material or machine paths.
        parser.error(f"Invalid archive, edit log or review ({type(exc).__name__})")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
