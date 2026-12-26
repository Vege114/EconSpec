"""Offline reconstruction. Run python3 -I -S -B check.py [--technical-only].

The published replay records and individual review opinions are observations.
No submission is executed. Only the public design is imported.
"""

import argparse
import hashlib
import json
import math
import re
import statistics
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = next(
    p for p in Path(__file__).resolve().parents if (p / "tools/compact_design.py").is_file()
)
sys.path.append(str(ROOT / "tools"))
import compact_design

DATA = ROOT / "docs/evidence/compact"


def read(name):
    return json.loads((DATA / (name + ".json")).read_bytes())


def require(ok, where):
    if not ok:
        raise ValueError(f"Inconsistent or missing data at {where}")


def digest(x):
    return hashlib.sha256(
        json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def invoice(rows, meter):
    totals = {
        k: sum(x[k] for x in rows) for k in ("requests", "unknown", "input_tokens", "output_tokens")
    }
    totals["metered"] = totals["requests"] - totals["unknown"]
    require(meter["pending"] == 0 and all(meter[k] == v for k, v in totals.items()), "meter")
    require(
        sum(x["tools"] for x in rows) == sum(meter[k] for k in ("python", "lean", "manual")),
        "tools",
    )
    paid = sum(x["charged_pico"] for x in rows)
    held = sum(x["unknown_pico"] for x in rows)
    for k, value in (("metered_usd", paid), ("unknown_usd", held), ("encumbered_usd", paid + held)):
        require(Decimal(str(meter[k])) * 10**12 == value, k)
        totals[k] = value / 10**12
    return totals


def check_phase(plan, phase, rows):
    reg = read("register-" + phase)
    schedule = [r for r in plan["schedule"] if r["phase"] == phase]
    meta = reg["meta"][phase]
    require(reg["phase"] == phase and reg["repetitions"] == 3 and reg["cap_usd"] == 10, phase)
    require(
        digest(plan["schedule"]) == reg["schedule"] and digest(schedule) == meta["schedule_sha256"],
        phase,
    )
    for name in ("questions", "key"):
        require(
            digest({r["id"]: plan[name][r["id"]] for r in schedule}) == meta[name + "_sha256"], name
        )
    for r, x in zip(schedule, rows, strict=True):
        require(x["run"] == r["run"], r["run"])
        rates = reg["models"][r["system"]]
        cost = sum(
            x[k + "_tokens"] * Decimal(rates[k + "_per_million"]) for k in ("input", "output")
        )
        require(cost * 10**6 == x["charged_pico"], r["run"])
    return schedule


def technical(x, ref):
    if x["receipt"] != "submitted" or x["action"] != "solved":
        return (False,) * 4
    reps = x["repeats"]
    replay = len(reps) == 3 and all(y["replayed"] is True and y["reason"] == "ok" for y in reps)
    if replay:
        for k in ("source", "output"):
            require(len({y[k] for y in reps}) == 1 and reps[0][k], x["run"])
        if x["attached"]:
            require(
                x["offered_sources"][str(int(x["chosen_number"]))] == reps[0]["source"], x["run"]
            )
    v, target = x["values"], ref["values"]
    numbers = v.keys() == target.keys() and all(
        type(v[k]) in (int, float) and math.isclose(v[k], n, abs_tol=1e-9, rel_tol=1e-8)
        for k, n in target.items()
    )
    claims = len(x["claims"]) == 2 and all(
        a is b for a, b in zip(x["claims"], ref["claims"], strict=True)
    )
    return replay, numbers, claims, replay and numbers and claims


def certificate(family, reps):
    theorem, minimum = {"c14": ("EconSpec.Production.certify", 4), "c15": ("EconSpec.certify", 2)}[
        family
    ]
    if len(reps) != 3:
        return False
    instances = reps[0].get("instances")
    if not isinstance(instances, dict) or len(instances) < minimum:
        return False
    if not all(
        name and isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h)
        for name, h in instances.items()
    ):
        return False
    return all(
        y.get("proof") == "checked"
        and y.get("kernel_seconds") is not None
        and y.get("theorem") == theorem
        and y.get("instances") == instances
        for y in reps
    )


def decide(x, ref, arm, review, checks, counts):
    run = x["run"]
    require(review["run"] == run, run)
    votes = [o["bits"] for o in review["opinions"]]
    if x["receipt"] != "submitted":
        require(not votes, run)
        return False
    require(len(votes) >= 2 and all(len(v) == 5 and set(v) <= set("01") for v in votes), run)
    a, b = votes[:2]
    require(len(votes) == 2 + (a != b), run)
    counts["reviewed"] += 1
    counts["disputed_sessions"] += a != b
    counts["disputed_bits"] += sum(u != v for u, v in zip(a, b))
    ruling = "".join(u if u == v else votes[2][i] for i, (u, v) in enumerate(zip(a, b)))
    economic = ruling == "11100" and x["action"] == ref["status"]
    if ref["stratum"] != "complete":
        return economic and x["values"] == {} and x["claims"] == []
    replay, numbers, _, _ = checks
    if not replay:
        return False
    t = review["technical"]
    require(t and t["source"], run)
    if not (economic and numbers and t["source"] == "ok"):
        return False
    if arm != "C":
        return True
    independent = t["independent"] is True and all(y["extra"] == "ok" for y in x["repeats"])
    proof = not ref["eligible"] or (t["proof"] is True and certificate(ref["family"], x["repeats"]))
    return independent and proof


def paired(outcomes, left, right):
    differences = []
    for i in range(1, 25):
        sides = [outcomes[f"c{i:02d}", system] for system in ("S1", "S2")]
        differences.append([p[left] - p[right] for p in sides])
    families = [statistics.mean(pair) for pair in differences]
    delta = statistics.mean(families)
    half = 2.068657610419 * statistics.stdev(families) / math.sqrt(24)  # t(.975, 23)
    omitted = [(sum(families) - v) / 23 for v in families]
    return {
        "difference": delta,
        "left_only": sum(row.count(1) for row in differences),
        "right_only": sum(row.count(-1) for row in differences),
        "t95": [delta - half, delta + half],
        "delete_one": [min(omitted), max(omitted)],
    }


def compute(technical_only):
    plan = compact_design.build()
    meter = read("meter")
    dev, rows = read("dev"), read("holdout")
    check_phase(plan, "dev", dev)
    schedule = check_phase(plan, "holdout", rows)
    fees = {
        "dev": invoice(dev, meter["stages"]["dev"]),
        "holdout": invoice(rows, meter["stages"]["holdout"]),
        "shared": invoice(dev + rows, meter["shared"]),
    }
    require(fees["shared"]["encumbered_usd"] <= meter["shared"]["peak_usd"] <= 10, "budget")
    reviews = [None] * len(rows) if technical_only else read("reviews")
    tech = {a: Counter() for a in "ABC"}
    passed, counts, bits, outcomes = {}, Counter(), {}, {}
    for r, x, review in zip(schedule, rows, reviews, strict=True):
        ref, arm = plan["key"][r["id"]], r["arm"]
        kind = ref["stratum"]
        checks = None
        if kind == "complete":
            checks = technical(x, ref)
            tech[arm].update(
                dict(zip(("replay", "numbers", "claims", "all_three"), map(int, checks)))
            )
        if technical_only:
            continue
        ok = int(decide(x, ref, arm, review, checks, counts))
        bits[r["run"]] = ok
        cell = passed.setdefault(kind, {}).setdefault(arm, {"pass": 0, "n": 0})
        cell["pass"] += ok
        cell["n"] += 1
        if kind == "complete":
            outcomes.setdefault((ref["family"], r["system"]), {})[arm] = ok
    result = {"cost": fees, "holdout_complete": tech}
    if not technical_only:
        contrasts = {a + "-" + b: paired(outcomes, a, b) for a, b in ("BA", "CB", "CA")}
        result.update(first_pass=passed, reviews=counts, complete_pairs=contrasts, pass_bits=bits)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--technical-only", action="store_true")
    print(json.dumps(compute(parser.parse_args().technical_only), indent=2, allow_nan=False))
