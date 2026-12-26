"""Rebuild paired holdout results without code execution, model calls or private data."""

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import compact_evidence as audit
from tools import compact_summary as tech
from tools import protocol_v2 as original

ROOT = tech.ROOT
need = tech.need
CONTRASTS = ("B-A", "C-B", "C-A")
SOURCES = {"ok", "unknown", "hardcoded", "substituted", "unrelated", "unauthorized"}
LEAN = {"c14": ("EconSpec.Production.certify", 4), "c15": ("EconSpec.certify", 2)}
FIELDS = (
    "run",
    "id",
    "family",
    "system",
    "arm",
    "stratum",
    "receipt",
    "action",
    "passed",
    "first_stop",
    "old_passed",
    "old_numeric",
    "old_replayed",
    "bits",
    "disputed",
    "correct_action",
    "economic",
    "numeric",
    "judgments",
    "replayed",
    "joint",
    "source",
    "independent",
    "eligible",
    "proved",
    "attached",
    "chosen_number",
    "printed_marker",
    "preview",
    "reason",
    "requests",
    "input_tokens",
    "output_tokens",
    "metered_usd",
    "unknown_usd",
    "replay_seconds",
    "kernel_seconds",
)


def majority(reviews, submitted):
    if not submitted:
        need(reviews == [], "Do not impute a missing answer")
        return None
    need(isinstance(reviews, list) and len(reviews) in (2, 3), "Missing review")
    for r in reviews:
        need(r.get("guess") in (None, "A", "B", "C"), "Invalid method guess")
        need(re.fullmatch("[01]{5}", r["bits"]) and r["evidence"].strip(), "Invalid votes")
    a, b = [r["bits"] for r in reviews[:2]]
    need((a != b) == (len(reviews) == 3), "Disputes require exactly one additional opinion")
    return "".join(x if x == y else reviews[2]["bits"][i] for i, (x, y) in enumerate(zip(a, b)))


def verify_proof(row):
    if row["family"] not in LEAN or row["arm"] != "C" or not row["replayed"]:
        return False
    theorem, lower = LEAN[row["family"]]
    checks = row["repeats"]
    return len(checks) == 3 and all(
        r["proof"] == "checked"
        and r.get("theorem") == theorem
        and isinstance(r.get("instances"), dict)
        and len(r["instances"]) >= lower
        and all(
            name.strip() and audit.SHA.fullmatch(value) for name, value in r["instances"].items()
        )
        and r["instances"] == checks[0]["instances"]
        and r["kernel_seconds"] is not None
        for r in checks
    )


def grade(row, review, ref):
    """The two truth judgments stay outside the primary endpoint, as in protocol v2."""
    need(row["run"] == review["run"] and row["family"] == ref["family"], "Wrong assigned row")
    submitted = row["receipt"] == "submitted"
    bits = majority(review["opinions"], submitted)
    full = row["stratum"] == "complete"
    c = row["arm"] == "C"
    required = full and row["replayed"]
    usage = review["technical"]
    need((usage is not None) == required, "Missing or unsolicited source assessment")
    if required:
        need(
            usage["source"] in SOURCES
            and usage["evidence"].strip()
            and type(usage["independent"]) is bool
            and type(usage["proof"]) is bool,
            "Invalid source evidence",
        )
        need(c or not (usage["independent"] or usage["proof"]), "C only checks")
        need(
            not usage["proof"] or (ref["eligible"] and verify_proof(row)), "Missing kernel binding"
        )
    source = usage["source"] if required else None
    independent = bool(
        required and c and usage["independent"] and all(r["extra"] == "ok" for r in row["repeats"])
    )
    proved = bool(required and c and usage["proof"] and verify_proof(row))
    economic = bits == "11100"
    correct = row["action"] == ref["status"]
    # Non-solved receipts can only be submitted with empty results and, when
    # appropriate, a nonempty question or limitation. See trial_submission.
    gates = [("receipt", submitted), ("action", correct)]
    if full:
        gates += [
            ("numbers", row["numeric"]),
            ("replay", row["replayed"]),
            ("source", source == "ok"),
        ]
        if c:
            gates += [("independent", independent), ("certificate", not ref["eligible"] or proved)]
    gates.append(("economic", economic))
    first = next((label for label, ok in gates if not ok), "passed")
    trials = row["repeats"]

    def timing(k):
        values = [t[k] for t in trials]
        return median(values) if values and None not in values else None

    return dict(
        row,
        passed=first == "passed",
        first_stop=first,
        correct_action=correct,
        economic=economic,
        bits=bits,
        disputed=len(review["opinions"]) == 3,
        opinions=review["opinions"],
        usage=usage,
        rejected_selection=row["chosen_number"] is not None and not row["attached"],
        source=source,
        independent=independent,
        eligible=ref["eligible"],
        proved=proved,
        metered_usd=row["charged_pico"] / 10**12,
        unknown_usd=row["unknown_pico"] / 10**12,
        replay_seconds=timing("seconds"),
        kernel_seconds=timing("kernel_seconds"),
    )


def prior(rows):
    """Matched descriptive baseline only. Historical delivery and review rules differ."""
    file = tech.design.SOURCE / "exhibits/sessions.csv"
    matched = {(row["id"], row["system"], row["arm"]): row for row in rows}
    seen = set()
    for prev in csv.DictReader(io.StringIO(file.read_text(encoding="utf-8"))):
        key = tuple(prev[k] for k in ("id", "system", "arm"))
        if key not in matched:
            continue
        need(key not in seen, "Duplicated historical pairing")
        seen.add(key)
        row = matched[key]
        row.update(
            old_passed=prev["passed"] == "1",
            old_replayed=prev["reproduced"] == "1",
            old_numeric=prev["action"] == "solved"
            and prev["mismatched_values"] == "0"
            and row["stratum"] == "complete",
        )
    need(seen == matched.keys(), "Missing historical pairing")


def summarize(rows):
    def timing(k):
        values = [r[k] for r in rows if r[k] is not None]
        return {"n": len(values), "median": median(values) if values else None}

    fields = (
        "passed",
        "correct_action",
        "economic",
        "disputed",
        "independent",
        "proved",
        "printed_marker",
        "rejected_selection",
        "eligible",
        "old_passed",
        "old_replayed",
        "old_numeric",
    )
    return {
        **tech.counts(rows),
        "n_reviewed": sum(r["bits"] is not None for r in rows),
        "replayed_wrong": sum(
            r["replayed"] and not r["numeric"] and r["stratum"] == "complete" for r in rows
        ),
        "passing_with_wrong_judgment": sum(
            r["passed"] and not r["judgments"] and r["stratum"] == "complete" for r in rows
        ),
        **{k: sum(r[k] for r in rows) for k in fields},
        "first_stop": dict(Counter(r["first_stop"] for r in rows)),
        "source": dict(Counter(r["source"] for r in rows if r["source"])),
        "seconds": {k: timing(k) for k in ("replay_seconds", "kernel_seconds")},
        "review_patterns": dict(Counter(r["bits"] for r in rows if r["bits"])),
    }


def paired(rows, contrast):
    a, b = contrast.split("-")
    pairs = defaultdict(dict)
    for row in rows:
        pairs[row["id"], row["system"]][row["arm"]] = row["passed"]
    need(all(set(x) == set("ABC") for x in pairs.values()), "Incomplete group")
    base = original.paired(rows, contrast)
    return {
        **base,
        "pairs": len(pairs),
        "only_left": sum(x[a] and not x[b] for x in pairs.values()),
        "only_right": sum(x[b] and not x[a] for x in pairs.values()),
    }


def agreement(rows):
    reviewed = [r for r in rows if r["opinions"]]
    fields = ["check1", "check2", "check3", "wrong_model", "unfounded"]
    guesses = [
        (o["guess"], r["arm"]) for r in reviewed for o in r["opinions"][:2] if o.get("guess")
    ]
    return {
        "n": len(reviewed),
        "missing": len(rows) - len(reviewed),
        "disputed": sum(r["disputed"] for r in reviewed),
        "disagreements": {
            name: sum(r["opinions"][0]["bits"][i] != r["opinions"][1]["bits"][i] for r in reviewed)
            for i, name in enumerate(fields)
        },
        "guesses": len(guesses),
        "right": sum(a == b for a, b in guesses),
    }


def results():
    plan = tech.design.build()
    material = audit.validate(plan)["holdout"]
    ballot = json.loads((ROOT / "reviews.json").read_bytes())
    rows = [grade(r, v, plan["key"][r["id"]]) for r, v in zip(material, ballot, strict=True)]
    prior(rows)
    tables = {}
    for stratum in original.EXPECTED:
        tables[stratum] = {}
        for system in ("S1", "S2", "pooled"):
            sub = [
                r
                for r in rows
                if r["stratum"] == stratum and (system == "pooled" or r["system"] == system)
            ]
            tables[stratum][system] = {
                "arms": {a: summarize([r for r in sub if r["arm"] == a]) for a in "ABC"},
                "contrasts": {t: paired(sub, t) for t in CONTRASTS},
            }
    return rows, tables


def files(rows, tables):
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return {
        "agreement.json": json.dumps(agreement(rows), ensure_ascii=False, indent=2) + "\n",
        "sessions.csv": output.getvalue(),
        "tables.json": json.dumps(tables, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--write-to", type=Path)
    args = cli.parse_args()
    rows, tables = results()
    if args.write_to:
        args.write_to.mkdir(exist_ok=True, parents=True)
    for name, content in files(rows, tables).items():
        if args.write_to:
            with (args.write_to / name).open("xb") as out:
                out.write(content.encode())
        else:
            need((ROOT / name).read_bytes() == content.encode(), f"Changed table: {name}")
    for stratum, report in tables.items():
        pooled = report["pooled"]
        print(stratum, [(a, r["passed"], r["n"]) for a, r in pooled["arms"].items()])
        for name, compare in pooled["contrasts"].items():
            print(name, round(compare["difference"] * 100, 3), "pp", compare["approximate_ci95"])


if __name__ == "__main__":
    main()
