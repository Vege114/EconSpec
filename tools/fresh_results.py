"""Rebuild the fresh-problem comparison from inert, public evidence only."""

import argparse
import csv
import io
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, stdev

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import compact_evidence as evidence
from tools import compact_results as rules
from tools import compact_summary as tech
from tools import fresh_design as design
from tools import protocol_v2 as study
from tools import trial_review
from tools import trial_transport as wire

ROOT = design.ROOT
need = tech.need
PIN = "5cd7d565253030cc417edf31750a587fa4c67d96e9bc92980cab01a8fd67ee31"
T24 = 2.06389856162802
CSV_FIELDS = (
    "run",
    "id",
    "family",
    "domain",
    "system",
    "arm",
    "first_arm",
    "passed",
    "first_stop",
    "strict",
    "receipt",
    "action",
    "solved",
    "numeric",
    "judgments",
    "replayed",
    "joint",
    "economic",
    "source",
    "bits",
    "disputed",
    "attached",
    "preview",
    "printed_marker",
    "reason",
    "requests",
    "tools",
    "python",
    "bare_number",
    "input_tokens",
    "output_tokens",
    "metered_usd",
    "unknown_usd",
)


def inspect_delivery(row, detail):
    """Verify a post hoc diagnosis without resolving or substituting anyone's program."""
    need(detail["run"] == row["run"], "Diagnostics assigned to wrong session")
    attempts, errors = detail["python"], detail["local_errors"]
    need(
        type(attempts) is int
        and 0 <= attempts <= row["tools"]
        and all(type(n) is int and n > 0 for n in errors.values())
        and sum(errors.values()) <= attempts,
        "Local tool totals",
    )
    short = detail["bare_reference"]
    if short is not None:
        need(len(row["offered_sources"]) == 1, "Ambiguous preview")
        number = next(iter(row["offered_sources"])).zfill(2)
        need(
            not row["attached"]
            and not row["replayed"]
            and row["solved"]
            and short["offered"] == "@python:" + number
            and short["preview_matches_receipt"] is True
            and row["reason"] == "SyntaxError"
            and len(row["repeats"]) == 3
            and all(
                r["source"] == wire.digest(number.encode()) and r["reason"] == "SyntaxError"
                for r in row["repeats"]
            ),
            "Unsubstantiated bare number",
        )
    row.update(python=attempts, local_errors=errors, bare_number=short is not None)


def timing(rows, timeline, meter):
    """Check session overlap between launch and the last returned API message."""
    events, previous = [], {}
    for row, t in zip(rows, timeline, strict=True):
        start = datetime.fromisoformat(t["start_utc"])
        replies = [datetime.fromisoformat(x) for x in t["received_utc"]]
        need(
            t["run"] == row["run"]
            and len(replies) == row["requests"]
            and replies
            and all(x.utcoffset() == timedelta(0) for x in [start, *replies])
            and start <= replies[0]
            and replies == sorted(replies),
            "Request chronology",
        )
        key = row["id"], row["system"]
        need(key not in previous or previous[key] <= start, "Concurrent attempts in a pair")
        previous[key] = replies[-1]
        events.extend([(start, 1), (replies[-1], -1)])
    active = peak = 0
    for _, change in sorted(events):
        active += change
        peak = max(peak, active)
    need(active == 0 and peak == meter["concurrent_sessions"], "Session concurrency")


def check_summaries(rows, summaries):
    for row, entry in zip(rows, summaries, strict=True):
        text = entry["summary"]
        need(
            entry["run"] == row["run"] and (text is not None) == (row["receipt"] == "submitted"),
            "Wrong summary",
        )
        need(
            entry["masked"] == sorted(set(entry["masked"]))
            and set(entry["masked"]) <= set(text or {}),
            "Unexpected masking field",
        )
        if text is not None:
            need(
                set(text) == set(trial_review.SUMMARY)
                and all(
                    trial_review.text(s) and not trial_review.LEAKS.search(s) for s in text.values()
                ),
                "Invalid anonymous summary",
            )
        row["summary"] = text
        row["masked"] = entry["masked"]


def validate(plan, root=ROOT):
    """Check the registration, full denominator, tools, receipt links and monetary ledger."""
    reg = design.read("registration", root)
    report = design.read("meter", root)
    meter = report["stages"]["holdout"]
    need(PIN == design.digest(reg) == meter["preflight_sha256"], "Registration changed")
    need(reg["version"] == "3.3.2" and reg["models"] == wire.SYSTEMS, "Wrong treatment")
    need(reg["schedule"] == design.digest(plan["schedule"]), "Unexpected schedule")
    need(reg["budget"] == study.BUDGET and reg["repetitions"] == 3, "Session limits")
    need(0 < meter["concurrent_sessions"] <= reg["workers"] == 12, "Parallelism")
    need(report["shared"]["cap_usd"] == reg["cap_usd"] == 10, "Budget mismatch")
    rows = tech.load("holdout", plan, data=design.read("holdout", root))
    need(
        len(rows) == 100
        and all(meter[k] == 100 for k in ("expected", "started", "closed", "receipts")),
        "Incomplete batch",
    )
    for row, detail in zip(rows, design.read("diagnostics", root), strict=True):
        evidence.check_attachment(row)
        evidence.check_cost(row)
        inspect_delivery(row, detail)
        need(len({t["output"] for t in row["repeats"]}) <= 1, "Inconsistent replay output hashes")
        need(row["receipt"] in {"submitted", "invalid", "error", "timeout"}, "Unknown receipt")
        need(
            row["action"] in {None, "solved", "abstain", "clarify", "unsupported"}, "Unknown action"
        )
        if row["submission"] is None:
            exhausted = (
                row["receipt"] == "invalid"
                and row["reason"] == "output_limit"
                and row["output_tokens"] == study.BUDGET["generated_tokens"]
            )
            need(
                row["receipt"] in {"error", "timeout"} or exhausted,
                "Missing first submission fingerprint",
            )
        else:
            need(evidence.SHA.fullmatch(row["submission"]), "Invalid submission fingerprint")
        if row["replayed"]:
            need(
                set(row["values"]) == set(plan["questions"][row["id"]]["fields"]),
                "Replayed output has wrong fields",
            )
        need(
            all(t["proof"] is None and t["extra"] is None for t in row["repeats"]),
            "Unexpected third treatment",
        )
    need(
        sum(r["python"] for r in rows) == meter["python"]
        and sum(r["tools"] for r in rows) == meter["python"] + meter["manual"]
        and meter["lean"] == 0,
        "Local invocation mismatch",
    )
    for section in meter, report["shared"]:
        evidence.check_meter(rows, section)
    totals = {k: v for k, v in report["shared"].items() if k != "cap_usd"}
    need(
        totals
        == {
            k: meter[k]
            for k in meter
            if k
            not in {
                "expected",
                "started",
                "closed",
                "receipts",
                "concurrent_sessions",
                "preflight_sha256",
            }
        },
        "Inconsistent totals",
    )
    timing(rows, design.read("timeline", root), meter)
    check_summaries(rows, design.read("summaries", root))
    unmetered = [r for r in rows if r["unknown"]]
    incidents = design.read("incidents", root)
    need(len(incidents) == len(unmetered), "Missing request incidents")
    for row, problem in zip(unmetered, incidents, strict=True):
        need(
            problem["run"] == row["run"]
            and problem["turn"] == row["requests"]
            and problem["http_status"] == 400
            and problem["error_type"] == "invalid_request_error"
            and problem["message"] == "Request blocked."
            and problem["reserved_pico"] == row["unknown_pico"]
            and evidence.SHA.fullmatch(problem["response_sha256"]),
            "Request incident does not match its receipt",
        )
    return rows


def flip_pvalue(deltas):
    """Exact two-sided item-wise sign flips, in integer units of one model win."""
    counts = Counter({0: 1})
    for delta in deltas:
        updated = Counter()
        for previous, n in counts.items():
            updated[previous - delta] += n
            updated[previous + delta] += n
        counts = updated
    observed = abs(sum(deltas))
    return sum(n for k, n in counts.items() if abs(k) >= observed) / 2 ** len(deltas)


def pairs(rows, metric="passed"):
    paired = defaultdict(dict)
    for r in rows:
        cell = paired[r["id"], r["system"]]
        need(r["arm"] not in cell and type(r[metric]) is bool, "Duplicate or invalid outcome")
        cell[r["arm"]] = r[metric]
    need(paired and all(set(x) == {"A", "B"} for x in paired.values()), "Unpaired result")
    return paired


def counts(rows, metric="passed"):
    cells = pairs(rows, metric)
    winners = Counter((p["A"], p["B"]) for p in cells.values())
    a, b = winners[True, False], winners[False, True]
    return {
        "pairs": len(cells),
        "A_only": a,
        "B_only": b,
        "both": winners[True, True],
        "neither": winners[False, False],
        "difference": (b - a) / len(cells),
    }


def contrast(rows, metric="passed"):
    """Both model responses on the same problem belong to one cluster."""
    by_item = defaultdict(dict)
    for (uid, model), outcome in pairs(rows, metric).items():
        by_item[uid][model] = outcome["B"] - outcome["A"]
    need(
        len(by_item) == 25 and all(set(x) == set(study.SYSTEMS) for x in by_item.values()),
        "Need two systems per problem on 25 problems",
    )
    deltas = [sum(x.values()) for x in by_item.values()]
    differences = [d / 2 for d in deltas]
    gap = mean(differences)
    margin = T24 * stdev(differences) / math.sqrt(len(differences))
    leave_one = [(sum(deltas) - d) / (2 * (len(deltas) - 1)) for d in deltas]
    return {
        **counts(rows, metric),
        "items": len(by_item),
        "ci95": [gap - margin, gap + margin],
        "leave_one": [min(leave_one), max(leave_one)],
        "p_flip": flip_pvalue(deltas),
        "supports_B": gap - margin > 0,
    }


def group(rows):
    result = {}
    for arm in design.ARMS:
        part = [r for r in rows if r["arm"] == arm]
        result[arm] = {
            **tech.counts(part),
            **{
                k: sum(r[k] for r in part)
                for k in (
                    "passed",
                    "strict",
                    "economic",
                    "rejected_selection",
                    "printed_marker",
                    "disputed",
                    "input_tokens",
                    "output_tokens",
                    "tools",
                    "python",
                    "bare_number",
                )
            },
            "first_stop": dict(Counter(r["first_stop"] for r in part)),
            "source": dict(Counter(r["source"] for r in part if r["source"])),
            "replayed_wrong": sum(r["replayed"] and not r["numeric"] for r in part),
            "numeric_and_replayed": sum(r["numeric"] and r["replayed"] for r in part),
            "abstained_with_spec_error": sum(
                r["action"] == "abstain" and any(k.startswith("spec_") for k in r["local_errors"])
                for r in part
            ),
            "bare_number_correct": sum(r["bare_number"] and r["numeric"] for r in part),
            "replays": sum(len(r["repeats"]) for r in part),
        }
    return {"arms": result, **counts(rows)}


def reports(rows):
    def split(name):
        return {
            val: group([r for r in rows if r[name] == val])
            for val in sorted({r[name] for r in rows})
        }

    # Post hoc stress test. Retain every row in the primary comparison.
    failures = Counter(r["arm"] for r in rows if r["unknown"])
    interrupted = {(r["id"], r["system"]) for r in rows if r["unknown"]}
    intact = [r for r in rows if (r["id"], r["system"]) not in interrupted]
    primary = contrast(rows)
    wins = primary["B_only"] - primary["A_only"]
    return {
        "primary": primary,
        "numeric": contrast(rows, "numeric"),
        "strict": contrast(rows, "strict"),
        "request_sensitivity": {
            "unknown_by_arm": {arm: failures[arm] for arm in design.ARMS},
            "intact": counts(intact) if intact else None,
            "difference_bounds": [
                (wins - failures["A"]) / primary["pairs"],
                (wins + failures["B"]) / primary["pairs"],
            ],
        },
        "review_sensitivity": review_sensitivity(rows),
        "pooled": group(rows),
        "by_system": split("system"),
        "by_domain": split("domain"),
        "by_order": split("first_arm"),
        "agreement": rules.agreement(rows),
    }


def review_sensitivity(rows):
    """Descriptive alternatives only. Do not replace or revise the sealed ballots."""
    result = {}
    for arm in design.ARMS:
        part = [r for r in rows if r["arm"] == arm]
        eligible = [r for r in part if r["first_stop"] in {"passed", "economic"}]
        result[arm] = {
            "before_economic": len(eligible),
            "by_single_reader": [
                sum(r["opinions"][i]["bits"] == "11100" for r in eligible) for i in (0, 1)
            ],
            "without_unfounded": sum(r["bits"][:4] == "1110" for r in eligible),
            "only_unfounded_failed": sum(r["bits"] == "11101" for r in eligible),
            "bare_number_eligible": sum(
                r["bare_number"] and r["numeric"] and r["economic"] for r in part
            ),
        }
    return result


def check_precision(rows, key):
    """Post hoc only. Recompare numbers with a common, coarser accuracy threshold."""

    def close(row):
        ref = key[row["id"]]["values"]
        return (
            row["solved"]
            and row["values"].keys() == ref.keys()
            and all(
                math.isclose(row["values"][k], v, rel_tol=1e-6, abs_tol=1e-6)
                for k, v in ref.items()
            )
        )

    near = [r for r in rows if close(r) and not r["numeric"]]
    return {
        arm: {
            "correct_1e_6": sum(close(r) for r in rows if r["arm"] == arm),
            "additional": sorted(r["family"] + "-" + r["system"] for r in near if r["arm"] == arm),
        }
        for arm in design.ARMS
    }


def results(root=ROOT):
    plan = design.build(root)
    data = validate(plan, root)
    votes = design.read("reviews", root)
    rows = []
    for i, (row, review) in enumerate(zip(data, votes, strict=True)):
        ref = plan["key"][row["id"]]
        graded = rules.grade(row, review, ref)
        graded["domain"] = ref["domain"]
        graded["strict"] = graded["passed"] and graded["judgments"]
        graded["first_arm"] = data[i - i % 2]["arm"]
        rows.append(graded)
    return rows, {**reports(rows), "precision_sensitivity": check_precision(rows, plan["key"])}


def files(rows, tables):
    stream = io.StringIO()
    out = csv.DictWriter(stream, fieldnames=CSV_FIELDS, lineterminator="\n")
    out.writeheader()
    for row in rows:
        values = {k: int(row[k]) if type(row[k]) is bool else row[k] for k in CSV_FIELDS}
        need(
            all(
                not isinstance(v, str) or not v.startswith(("=", "+", "-", "@", "\t", "\r", "\n"))
                for v in values.values()
            ),
            "Unsafe CSV cell",
        )
        out.writerow(values)
    return {
        "tables.json": json.dumps(
            tables, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
        )
        + "\n",
        "sessions.csv": stream.getvalue(),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write-to", type=Path)
    target = cli.parse_args().write_to
    rows, tables = results()
    if target:
        target.mkdir(parents=True, exist_ok=True)
    for name, content in files(rows, tables).items():
        if target:
            with (target / name).open("xb") as out:
                out.write(content.encode())
        else:
            need((ROOT / name).read_bytes() == content.encode(), "Changed exhibit " + name)
    print({k: (v["passed"], v["n"]) for k, v in tables["pooled"]["arms"].items()})
    print("B minus A", tables["primary"])


if __name__ == "__main__":
    main()
