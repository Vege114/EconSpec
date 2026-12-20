"""Prepare blind economic reviews, identify disagreements, and merge final judgments.

All inputs are JSON. Only the coordinator sees the allocation and receipt ledger.
No submitted code, model APIs, or private reference keys are accessed.
"""

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median

if __package__:
    from . import protocol_v2 as study
else:
    import protocol_v2 as study

SCHEMA = "econspec.blind.review.v2"
SUMMARY = ("agents", "constraints", "ownership", "equations", "information", "conclusion")
FIELDS = ("check1", "check2", "check3", "wrong_model", "unfounded")
STATUSES = ("submitted", "missing", "timeout", "invalid", "error")
AUDIT_FLAGS = ("reproduced", "compliant", "independent", "eligible", "proved")
# This catches obvious disclosure only. The coordinator must review all free text.
LEAKS = re.compile(
    r"econspec|(?<![a-z0-9_])(?:lean[0-9]*|python[0-9.]*|openai|claude|gemini|codex|gpt|s[12])"
    r"(?![a-z0-9_])|[ABC]\s*组|(?:arm|system|组别|方法)\s*[:=：]?\s*[ABC](?![a-z0-9_])"
    r"|https?://|file://|/Users/|/home/|\.(?:py|lean|json|zip)\b",
    re.IGNORECASE,
)


def require(ok, note):
    if not ok:
        raise ValueError(note)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def digest(data):
    canonical = json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def index(rows, expected, what):
    require(isinstance(rows, list), f"{what} must be an array")
    matched = {}
    for row in rows:
        run = row["run"]
        require(run in expected and run not in matched, f"Unscheduled or duplicate {what} row")
        matched[run] = row
    require(matched.keys() == expected, f"Incomplete {what}. Supply an explicit row for every run")
    return matched


def registry(allocation, ids):
    """Check the schedule once and discard treatment and system labels."""
    mapping = {}
    cells = set()
    for a in allocation:
        run = a["run"]
        require(re.fullmatch("[a-f0-9]{64}", run) and run not in mapping, "Invalid run label")
        mapping[run] = a["id"]
        cells.add((a["id"], a["system"], a["arm"]))
    expected = {(name, s, arm) for name in ids for s in study.SYSTEMS for arm in study.ARMS}
    require(len(mapping) == len(cells) and cells == expected, "Incomplete allocation")
    return mapping


def _receipt(row, name):
    status = row["receipt_status"]
    require(status in STATUSES, "Unknown receipt_status")
    when, fingerprint = row["received_at"], row["source_sha256"]
    if status in ("submitted", "invalid") or when is not None or fingerprint is not None:
        require(datetime.fromisoformat(when).utcoffset() is not None, "A time zone is required")
        require(re.fullmatch("[a-f0-9]{64}", fingerprint), "Invalid source digest")
    answer, summary = row["answer"], row["summary"]
    if status != "submitted":
        require(answer is None and summary is None, "Non-submissions must not include answers")
        return {"status": "missing", "summary": None}
    require(
        isinstance(answer, dict) and answer["id"] == name, "Answer ID does not match allocation"
    )
    require(answer["status"] in (*study.EXPECTED.values(), "abstain"), "Invalid status")
    require(
        isinstance(summary, dict) and set(summary) == set(SUMMARY), "Expected six review fields"
    )
    for value in summary.values():
        require(text(value) and not LEAKS.search(value), "Review summary needs manual redaction")
    # Never copy raw answer text, program output, paths or receipt metadata into the blind form.
    return {"status": answer["status"], "summary": {k: summary[k] for k in SUMMARY}}


def prepare(mapping, receipts):
    """Every run gets an opaque, fixed row, independent of the original trial order."""
    ledger = index(receipts, mapping.keys(), "receipts")
    rows = []
    for run, name in sorted(mapping.items()):
        rows.append(
            {
                "run": run,
                "id": name,
                **_receipt(ledger[run], name),
                "checks": [None] * 3,
                "wrong_model": None,
                "unfounded": None,
                "evidence": "",
                "guess": None,
            }
        )
    return {"schema": SCHEMA, "batch": digest(ledger), "reviewer": "", "rows": rows}


def _votes(row):
    return (*row["checks"], row["wrong_model"], row["unfounded"])


def _review(packet, form):
    reviewer = form["reviewer"]
    require(
        form["schema"] == SCHEMA
        and form["batch"] == packet["batch"]
        and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", reviewer),
        "Reviewer alias, batch or form version does not match",
    )
    fixed = {r["run"]: r for r in packet["rows"]}
    submitted = index(form["rows"], fixed.keys(), "reviews")
    for run, original in fixed.items():
        row = submitted[run]
        require(
            row.keys() == original.keys()
            and all(row[k] == original[k] for k in ("id", "status", "summary")),
            "The reviewer changed the blind material",
        )
        if original["status"] == "missing":
            require(row == original, "Do not score an absent submission")
            continue
        require(
            isinstance(row["checks"], list)
            and len(row["checks"]) == 3
            and all(type(v) is bool for v in _votes(row))
            and text(row["evidence"])
            and row["guess"] in (*study.ARMS, None),
            "Missing judgment or evidence",
        )
    return submitted


def compare(packet, first, second):
    """Return item/field agreement and a clean third form with no earlier votes."""
    left, right = _review(packet, first), _review(packet, second)
    require(
        first["reviewer"].lower() != second["reviewer"].lower(),
        "Two distinct reviewers are required",
    )
    disagreements, adjudicate = {}, []
    by_field = Counter()
    n = 0
    for row in packet["rows"]:
        if row["status"] == "missing":
            continue
        n += 1
        run = row["run"]
        a, b = _votes(left[run]), _votes(right[run])
        flags = [k for k, x, y in zip(FIELDS, a, b) if x != y]
        if flags:
            disagreements[run] = flags
            by_field.update(flags)
            adjudicate.append(row)

    def agreement(different):
        return {"agree": n - different, "n": n, "rate": (n - different) / n if n else None}

    return {
        "batch": packet["batch"],
        "missing": len(packet["rows"]) - n,
        "all_fields": agreement(len(disagreements)),
        "by_field": {key: agreement(by_field[key]) for key in FIELDS},
        "disagreements": disagreements,
    }, {**packet, "rows": adjudicate}


def _audit(row, missing):
    require(all(type(row[key]) is bool for key in AUDIT_FLAGS), "Invalid audit flags")
    require(text(row["evidence"]), "Audit requires a source or failure log")
    require(not row["proved"] or row["eligible"], "No applicable theorem")
    if missing:
        require(
            not row["reproduced"] and not row["independent"] and not row["proved"],
            "A missing submission cannot be certified",
        )
    require(set(row["cost"]) == set(study.COSTS), "Report all cost fields, even if null")
    for key in ("replay_seconds", "lean_seconds"):
        if "timings" in row:
            samples = row["timings"][key]
            if samples is None:
                require(row["cost"][key] is None, "Missing measurements cannot have a median")
            else:
                require(
                    isinstance(samples, list)
                    and len(samples) == 3
                    and all(study._number(x) and x >= 0 for x in samples)
                    and median(samples) == row["cost"][key],
                    "Supply three measurements consistent with the archived median",
                )
    replay, kernel = (row["cost"][k] for k in ("replay_seconds", "lean_seconds"))
    require(replay is None or kernel is None or replay >= kernel, "Kernel time exceeds total time")


def merge(mapping, receipts, first, second, audits, third=None):
    """Apply majority votes only to disputed fields, with no implicit replacement of failures."""
    packet = prepare(mapping, receipts)
    report, blank = compare(packet, first, second)
    first_by_run = {row["run"]: row for row in first["rows"]}
    second_by_run = {row["run"]: row for row in second["rows"]}
    if blank["rows"]:
        require(third is not None, "Unresolved disagreements. Collect the third review")
        deciding = _review(blank, third)
        require(
            third["reviewer"].lower()
            not in (first["reviewer"].lower(), second["reviewer"].lower()),
            "The adjudicator must be a distinct reviewer",
        )
    else:
        require(third is None, "No third review is needed for agreeing assessments")
        deciding = {}
    ledger = index(receipts, mapping.keys(), "receipts")
    by_run = index(audits, mapping.keys(), "audits")
    require(
        len({(mapping[k], x["eligible"]) for k, x in by_run.items()}) == len(set(mapping.values())),
        "Certificate eligibility differs within an item",
    )
    results = []
    for run in sorted(mapping):
        receipt, audit = ledger[run], by_run[run]
        missing = receipt["answer"] is None
        _audit(audit, missing)
        evidence = [
            f"receipt={receipt['receipt_status']}",
            f"sha256={receipt['source_sha256']}",
            audit["evidence"],
        ]
        if missing:
            votes = [False] * 5
        else:
            left, right = first_by_run[run], second_by_run[run]
            evidence.extend([left["evidence"], right["evidence"]])
            votes = list(_votes(left))
            if run in deciding:
                evidence.append(deciding[run]["evidence"])
                votes = [
                    x if x == y else z
                    for x, y, z in zip(votes, _votes(right), _votes(deciding[run]))
                ]
        result = {
            "run": run,
            "answer": receipt["answer"],
            "checks": votes[:3],
            "wrong_model": votes[3],
            "unfounded": votes[4],
            "evidence": " | ".join(evidence),
            **{key: audit[key] for key in (*AUDIT_FLAGS, "edits", "cost")},
        }
        study._check_review(result)
        results.append(result)
    return results, report


def write_new(directory, files):
    rendered = {
        name: json.dumps(contents, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        for name, contents in files.items()
    }
    directory.mkdir(parents=True, exist_ok=False)
    for name, content in rendered.items():
        (directory / name).write_text(content, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for command in ("prepare", "compare", "merge"):
        sub = actions.add_parser(command)
        sub.add_argument("allocation", type=Path)
        sub.add_argument("receipts", type=Path)
        if command != "prepare":
            sub.add_argument("first", type=Path)
            sub.add_argument("second", type=Path)
        if command == "merge":
            sub.add_argument("audits", type=Path)
            sub.add_argument("--third", type=Path)
        sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        ids = study.item_ids(study.read(study.PUBLIC))
        mapping = registry(study.read(args.allocation), ids)
        receipts = study.read(args.receipts)
        if args.action == "prepare":
            files = {"blind.json": prepare(mapping, receipts)}
        elif args.action == "compare":
            report, remaining = compare(
                prepare(mapping, receipts), study.read(args.first), study.read(args.second)
            )
            files = {"agreement.json": report, "adjudication.json": remaining}
        else:
            rows, report = merge(
                mapping,
                receipts,
                study.read(args.first),
                study.read(args.second),
                study.read(args.audits),
                study.read(args.third) if args.third else None,
            )
            files = {"reviewed.json": rows, "agreement.json": report}
        write_new(args.output, files)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
