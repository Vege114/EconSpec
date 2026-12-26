"""Rebuild technical counts directly from the compact study's public first receipts."""

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path

if __package__:
    from . import compact_design as design
else:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import compact_design as design

ROOT = Path(__file__).resolve().parents[1] / "docs/evidence/compact"
METRICS = ("solved", "numeric", "judgments", "replayed", "joint", "attached", "preview")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def load(phase, plan, data=None):
    """Require full fixed coverage; no optional dropping of errors or empty answers."""
    if data is None:
        data = json.loads((ROOT / (phase + ".json")).read_bytes())
    expected = [row for row in plan["schedule"] if row["phase"] == phase]
    need(expected and len(data) == len(expected), "Incomplete phase")
    rows = []
    for item, row in zip(expected, data, strict=True):
        need(item["run"] == row["run"], "Missing or reordered session")
        ref = plan["key"][item["id"]]
        full = ref["stratum"] == "complete"
        solved = row["action"] == "solved"
        need((row["receipt"] == "submitted") == (row["action"] is not None), "Bad receipt")
        numbers, votes = row["values"], row["claims"]
        need(
            isinstance(numbers, dict)
            and all(type(x) in (int, float) and math.isfinite(x) for x in numbers.values())
            and isinstance(votes, list)
            and all(type(v) is bool or v is None for v in votes),
            "Malformed result",
        )
        if solved:
            need(len(votes) == 2 and numbers, "Missing numbers or judgments")
        else:
            need(not votes and not numbers, "Results in a non-answer")
        for field in (
            "requests",
            "unknown",
            "input_tokens",
            "output_tokens",
            "tools",
            "charged_pico",
            "unknown_pico",
        ):
            need(type(row[field]) is int and row[field] >= 0, "Invalid measurement")
        need(
            row["requests"] >= row["unknown"]
            and row["output_tokens"] <= 16384
            and row["tools"] <= 32,
            "Invalid budget",
        )
        checks = row["repeats"]
        need(
            type(row["attached"]) is bool and type(row["preview"]) is bool, "Invalid program fields"
        )
        if row["attached"]:
            need(phase == "holdout" and row["preview"] and solved, "Missing preview")
        if checks:
            need(
                len(checks) == 3 and solved and len({r["source"] for r in checks}) == 1,
                "Incomplete or mixed replays",
            )
            for r in checks:
                need(
                    all(re.fullmatch(r"[0-9a-f]{64}", r[k]) for k in ("source", "output")),
                    "Bad evidence hash",
                )
                need(
                    type(r["replayed"]) is bool and r["replayed"] == (r["reason"] == "ok"),
                    "Inconsistent replay",
                )
                need(0 <= (r["kernel_seconds"] or 0) <= r["seconds"], "Invalid timing")
        elif solved:
            need("attachment" in row["reason"], "Missing replay")
        replayed = bool(checks) and all(r["replayed"] for r in checks)
        need(replayed == (row["reason"] == "ok"), "Inconsistent outcome")
        mismatches = [
            k
            for k, v in ref["values"].items()
            if k not in numbers or not math.isclose(numbers[k], v, rel_tol=1e-8, abs_tol=1e-9)
        ]
        numeric = full and solved and not mismatches
        judgments = full and solved and votes == ref["claims"]
        rows.append(
            {
                **row,
                **item,
                "family": ref["family"],
                "stratum": ref["stratum"],
                "solved": solved,
                "numeric": numeric,
                "judgments": judgments,
                "replayed": replayed,
                "joint": numeric and judgments and replayed,
                "mismatches": mismatches,
            }
        )
    return rows


def counts(rows):
    return {
        "n": len(rows),
        **{k: sum(r[k] for r in rows) for k in METRICS},
        "reasons": dict(Counter(r["reason"] for r in rows)),
        "requests": sum(r["requests"] for r in rows),
        "metered_usd": sum(r["charged_pico"] for r in rows) / 10**12,
        "unknown_reserve_usd": sum(r["unknown_pico"] for r in rows) / 10**12,
    }


def summary(rows):
    return {
        kind: {
            arm: counts(
                [r for r in rows if r["stratum"] == kind and (arm == "all" or r["arm"] == arm)]
            )
            for arm in [*sorted({r["arm"] for r in rows}), "all"]
        }
        for kind in sorted({r["stratum"] for r in rows})
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=["dev", "holdout"])
    print(json.dumps(summary(load(cli.parse_args().phase, design.build())), indent=2))
