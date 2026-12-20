"""Check the published shuttle evidence without extracting, importing or running it.

The pins refer only to this frozen study. This checks archived facts and arithmetic,
not a fresh optimization, external timestamp attestation or a formal proof.
"""

import argparse
import csv
import hashlib
import io
import json
import sys
from decimal import Decimal
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "v3.0"
WHEEL = "econspec-2.6.0-py3-none-any.whl"
RUNNER = "research_package.py"
MANIFEST = "study/manifest.json"
PORTABLE = "b64c0b2ddfdb9e8d90b79d7af6ae9d9bf7d22c16687432ef0919dffea87fa1de"
EXPLORATION = "ea50c62536f29494f5bfe4614b8a1fbe722cdf5caeb5e557b8b23a3c8a08faf2"
PINS = {
    WHEEL: "e8aa7fd124f57ebb9d7a2a63083670803999c87727023fbbea7788053e1cf6d3",
    RUNNER: "5a93c527f5fd42fffd284cda5e3d1b4eef9ed2f6052f3cabae3fc28c4b5073ac",
    MANIFEST: "d73a30cd0ce97d30d81ac4ed235e8bea2935d7182e8703ce115cff7b93914d39",
}
CASES = ("low_base", "low_policy", "high_base", "high_policy")
GROUPS = ("g0", "g1", "g2", "g3", "g4")
IDS = [f"{group}_{case}" for group in GROUPS for case in CASES]
REVERSALS = ["3.19375", "3.20", "3.25", "3.275"]
EPS = Decimal("0.00001")
RESOLUTION = Decimal("0.00625")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(root, name, pin=None):
    # Only literal names and enumerated case IDs are ever passed here.
    path = root
    for part in Path(name).parts:
        path = path / part
        require(not path.is_symlink(), f"symlink: {name}")
    require(path.is_file() and path.stat().st_size < 32_000_000, f"missing or oversized: {name}")
    data = path.read_bytes()
    if pin:
        require(sha(data) == pin, f"SHA-256 mismatch: {name}")
    return data


def rows(root, name):
    return list(csv.DictReader(io.StringIO(read(root, name).decode("utf-8-sig"), newline="")))


def unique(items, field, count):
    mapped = {item[field]: item for item in items}
    require(len(mapped) == len(items) == count, f"{field}: expected {count} unique entries")
    return mapped


def close(left, right, label):
    require(abs(Fraction(str(left)) - Fraction(str(right))) <= Fraction(1, 10**10), label)


def sign(x):
    return "+" if x > EPS else "-" if x < -EPS else "?"


def inventory(archive, names):
    require(
        len(archive.namelist()) == len(names) and set(archive.namelist()) == names,
        "unexpected or duplicate archive entries",
    )


def portable(root, archive):
    freeze = json.loads(
        read(
            root, "freeze.json", "11e83f85846ec804ce65b8b15ca831495bee11cfefb79de6d32185a3fae37274"
        )
    )
    require(
        freeze["tag"] == "v2.6.0"
        and freeze["wheel"] == WHEEL
        and freeze["wheel_sha256"] == PINS[WHEEL]
        and freeze["allowed_materials"]["tools/" + RUNNER] == PINS[RUNNER],
        "frozen build",
    )
    files = {"index.html", "study.json", "results.json", "claims.csv"}
    files.update(f"{kind}/{sid}.json" for kind in ("models", "records") for sid in IDS)
    expected = {f"study/{name}" for name in files} | {MANIFEST, RUNNER, WHEEL, "README.md"}
    inventory(archive, expected | {"study/", "study/models/", "study/records/", "SHA256SUMS"})
    lines = archive.read("SHA256SUMS").decode().splitlines()
    actual = {name: sha(archive.read(name)) for name in expected}
    require(
        sorted(lines) == sorted(f"{value}  {name}" for name, value in actual.items()),
        "portable SHA256SUMS",
    )
    require(
        all(actual[name] == pin for name, pin in PINS.items()), "frozen wheel, runner or manifest"
    )
    with ZipFile(io.BytesIO(archive.read(WHEEL))) as wheel:
        sources = freeze["wheel_sources"]
        require(
            len(sources) == 200 and all(sha(wheel.read(k)) == v for k, v in sources.items()),
            "frozen wheel sources",
        )
    header = json.loads(archive.read(MANIFEST))
    require(
        header["econspec_version"] == "2.6.0" and header["tool_sha256"] == PINS[RUNNER],
        "study manifest version",
    )
    require(
        header["files"]
        == {
            name: {
                "bytes": archive.getinfo("study/" + name).file_size,
                "sha256": actual["study/" + name],
            }
            for name in files
        },
        "study file manifest",
    )
    study_bytes = read(root, "study.json", actual["study/study.json"])
    study = json.loads(study_bytes)
    results = json.loads(archive.read("study/results.json"))
    require(
        results["study_sha256"] == sha(study_bytes) and not results["formal_proof"], "study input"
    )
    sources = {r["id"]: r["text"] for r in study["sources"]}
    for key in ("question", "proposal", "approval"):
        require(sources[key].encode() == read(root, f"design/{key}.md"), f"design/{key}.md")
    trial = json.loads(read(root, "attempts/study-01.json"))
    require(all(study[k] == trial[k] for k in ("scenarios", "claims")), "trial scenarios or claims")
    require([r["id"] for r in study["scenarios"]] == IDS, "registered scenario order")
    replay = json.loads(read(root, "replication/replay.json"))
    require(
        replay == json.loads(read(root, "attempts/verify-final.stdout"))
        and replay["manifest_sha256"] == PINS[MANIFEST]
        and replay["status"] == "reproduced"
        and replay["records_replayed"] == 20
        and not replay["failed_scenarios"]
        and replay["claims"] == 10
        and not replay["undetermined"],
        "main replay",
    )
    return {r["id"]: r["model"] for r in study["scenarios"]}, unique(results["claims"], "id", 10)


def preflight(root, archive, models):
    frozen = json.loads(
        read(
            root,
            "design/observed-before-exploration.json",
            "b438142a2d1578f681c76c3dafe04b2e4393fbcb482b91edd63bacf8af60fe8d",
        )
    )
    observed = unique(frozen["observations"], "scenario", 20)
    ends = [o for o in frozen["observations"] if o["scenario"][:2] in ("g0", "g2")]
    require(
        json.loads(read(root, "exploration/endpoints.json")) == {**frozen, "observations": ends},
        "exploration endpoints",
    )
    for sid, model in models.items():
        obs = observed[sid]
        source = f"attempts/all-03/{sid}"
        raw = read(root, source + ".json", obs["model_sha256"])
        solution = json.loads(read(root, source + ".solution.json", obs["solution_sha256"]))
        record = json.loads(archive.read(f"study/records/{sid}.json"))
        require(
            json.loads(raw)
            == model
            == json.loads(archive.read(f"study/models/{sid}.json"))
            == record["result"]["compiled"]["model"],
            f"model: {sid}",
        )
        require(
            record["tool"] == "run_model"
            and record["result"]["solution"] == solution
            and solution["status"] == obs["status"] == "candidate"
            and solution["checks"]["valid"]
            and obs["residual"] == solution["checks"]["residual"] <= 1e-8
            and solution["candidate"]["utilities"]["riders"] == obs["riders"],
            f"preflight: {sid}",
        )
    return observed


def replication(root):
    primary = json.loads(
        read(
            root,
            "replication/independent.json",
            "3dde3fa833dccc2937b4b43e4c3b0f8ff05c297833f95dcedea6da64f010fa1d",
        )
    )
    extra = json.loads(
        read(
            root,
            "replication/exploration-check.json",
            "4f05fd525feb9d4056747af1316b3ad39512bcf66114d25e8db9109b4dcf60d2",
        )
    )
    origin = primary["provenance"]
    require(
        origin["zip_sha256"] == PORTABLE
        and origin["registered_sha256"] == PINS
        and origin["verified_files"] == 48
        and origin["manifest_entries"] == 44,
        "replication pins",
    )
    require(
        primary["reversal"] == dict.fromkeys(GROUPS, "same_sign")
        and extra["point"] == REVERSALS[0]
        and extra["reversal"] == "reversal",
        "replicated signs",
    )
    require(
        sha(read(root, "replication/independent.py")) == extra["solver_sha256"], "reviewer script"
    )
    for payload, identifiers in ((primary, IDS), (extra, CASES)):
        require(
            Fraction(payload["absolute_policy_tolerance"]) == EPS
            and set(payload["cases"]) == set(identifiers),
            "replication coverage",
        )
        for sid, case in payload["cases"].items():
            cert = case["certificate"]
            fields = (
                "stationarity",
                "primal_violation",
                "dual_violation",
                "complementarity",
                "duality_gap",
            )
            require(
                cert["exact_profit"] == cert["exact_dual"] == case["total_exact"]["profit"]
                and all(cert[k] == 0 for k in fields),
                f"recorded certificate: {sid}",
            )
    return primary, extra


def audit_main(root, observed, claims, replica):
    fields = {
        "cs_out": "cs_out",
        "cs_in": "cs_in",
        "cs_total": "cs",
        "recorded_cs": "cs",
        "empty_in_peak": "peak_ei",
        "loaded_out": "qo",
        "loaded_in": "qi",
        "loaded_out_peak": "peak_qo",
        "loaded_in_peak": "peak_qi",
        "empty_out": "eo",
        "empty_in": "ei",
        "paid": "paid",
        "profit": "profit",
    }
    audit = json.loads(read(root, "audit/audit.json"))["summary"]
    require(
        (audit["scenarios"], audit["pairs"], audit["histories"]) == (20, 10, 620)
        and audit["preflight_equality"]
        and Decimal(audit["audit_max"]) <= Decimal("1e-10"),
        "audit summary",
    )
    # Hash original bytes, including the BOM and CRLF in the two long audit tables.
    read(
        root,
        "audit/history.csv",
        "5a702d09d2d5d5e8e5a8a7da5db17835eaefdd420616e64ce0f4ba42b0342541",
    )
    read(
        root,
        "audit/periods.csv",
        "6771779f01af075d12e742348d128b455e972f1d0e0216891260a0a2eeb29348",
    )
    levels = unique(rows(root, "audit/summary.csv"), "scenario", 20)
    effects = rows(root, "audit/effects.csv")
    require(len(effects) == 10, "audit/effects.csv count")
    for sid in IDS:
        require(Decimal(levels[sid]["recorded_cs"]) == Decimal(str(observed[sid]["riders"])), sid)
        for col, key in fields.items():
            close(
                levels[sid][col], replica["cases"][sid]["total_exact"][key], f"summary: {sid} {col}"
            )
    for group in GROUPS:
        for regime, rho in (("low", "0"), ("high", "3/4")):
            name = group + "_" + regime
            (effect,) = [e for e in effects if e["group"] == group.upper() and e["rho"] == rho]
            base, policy = (levels[name + suffix] for suffix in ("_base", "_policy"))
            claim = claims[name + "_increase"]
            delta = Decimal(policy["recorded_cs"]) - Decimal(base["recorded_cs"])
            direction, status = (
                ("positive", "candidate_supported")
                if group == "g2"
                else ("negative", "candidate_refuted")
            )
            other = replica["comparisons"][name]
            require(
                Decimal(effect["recorded_cs"]) == delta == Fraction(claim["difference"])
                and sign(delta) == ("+" if group == "g2" else "-")
                and effect["sign"] == direction == other["direction"]
                and effect["status"] == status == claim["status"]
                and Decimal(claim["tolerance"]) == EPS
                and claim["op"] == "gt"
                and claim["left"]["scenario"] == policy["scenario"]
                and claim["right"]["scenario"] == base["scenario"],
                f"main claim: {name}",
            )
            for col, key in fields.items():
                close(effect[col], other["delta_exact"][key], f"effects: {name} {col}")
                close(
                    effect[col], Decimal(policy[col]) - Decimal(base[col]), f"paired: {name} {col}"
                )


def selection(points, execution):
    grid = [f"{Decimal(n) / 10:.2f}" for n in range(25, 36)]
    rounds = execution["rounds"]
    require(
        len(rounds) == 5 and rounds[0] == {"stage": "grid", "selected": grid, "skipped": []},
        "exploration grid",
    )
    stages = {"2.40": "g2", "3.60": "g0", **dict.fromkeys(grid, "grid")}
    for number, step in enumerate(rounds[1:], 1):
        snapshot = [
            [x, True, points[x]["low_sign"], points[x]["high_sign"]]
            for x in sorted(stages, key=Decimal)
        ]
        intervals = []
        for left, right in pairwise(snapshot):
            changed = [mode for i, mode in enumerate(("low", "high"), 2) if left[i] != right[i]]
            width = Decimal(right[0]) - Decimal(left[0])
            if changed and width > RESOLUTION:
                intervals.append((left[0], right[0], width, changed))
        intervals.sort(key=lambda item: (-item[2], Decimal(item[0])))
        recorded = [
            (r["left"], r["right"], Decimal(r["width"]), r["changed"]) for r in step["ranked"]
        ]
        chosen = sorted((Decimal(a) + Decimal(b)) / 2 for a, b, _, _ in intervals)
        stage = "bisect" + str(number)
        require(
            step["stage"] == stage
            and step["snapshot"] == snapshot
            and recorded == intervals
            and len(chosen) <= step["remaining"] == 32 - (len(stages) - 2)
            and list(map(Decimal, step["selected"])) == chosen
            and not step["skipped"],
            stage,
        )
        stages.update(dict.fromkeys(step["selected"], stage))
    require(
        execution["stop"] == "four_bisections" and set(stages) == set(points), "exploration stop"
    )
    return stages


def audit_case(archive, models, observed, case, attempt, row, extra):
    name, x = attempt["name"], attempt["A_H"]
    raw = archive.read(name + ".json")
    solved = archive.read(name + ".solution.json")
    require(
        sha(raw) == attempt["model_sha256"] and sha(solved) == attempt["solution_sha256"],
        f"exploration digests: {name}",
    )
    model, solution = json.loads(raw), json.loads(solved)
    high = model["parameters"]["high"]
    require(high["value"] == x, f"demand: {name}")
    high["value"] = "3.60"
    require(model == models["g0_" + case], f"unexpected model change: {name}")
    if x in ("2.40", "3.60"):
        src = observed[attempt["source"]]
        require(
            src["model_sha256"] == sha(raw) and src["solution_sha256"] == sha(solved),
            f"reused endpoint: {name}",
        )
    if x == extra["point"]:
        canonical = json.dumps(model, sort_keys=True, separators=(",", ":")).encode()
        require(
            extra["g0_canonical_sha256"][case] == sha(canonical)
            and extra["entry_sha256"][case + ".json"] == sha(raw)
            and extra["entry_sha256"][case + ".solution.json"] == sha(solved),
            f"example: {case}",
        )
    verify = json.loads(archive.read(name + ".verify.json"))
    audit = json.loads(archive.read(name + ".audit.json"))
    compiled = json.loads(archive.read(name + ".compiled.json"))
    require(
        verify == solution["checks"]
        and verify["valid"]
        and attempt["valid"]
        and verify["residual"] == attempt["residual"] == float(row["residual"]) <= 1e-8
        and solution["status"] == attempt["status"] == row["status"] == "candidate"
        and solution["candidate"]["utilities"]["riders"] == float(row["riders"])
        and row["valid"] == "True"
        and audit["fresh_verify_matches"]
        and audit["peak_probability"] == ["1/2"] * 4
        and row["peak_marginals"] == "|".join(["1/2"] * 4)
        and len(compiled["histories"]) == len(audit["nodes"]) == 31
        and len(compiled["equations"]) == 713,
        f"exploration checks: {name}",
    )
    for key, value in {**audit["totals"], **audit["maxima"]}.items():
        require(float(row[key]) == value, f"exploration scenario: {name} {key}")
    require(max(audit["maxima"].values()) <= 1e-8, f"exploration residual: {name}")


def audit_points(points, levels, stages, summary):
    reversals = []
    require(list(points) == sorted(points, key=Decimal), "point order")
    for x, point in points.items():
        require(point["valid"] == "True" and point["stage"] == stages[x], f"point: {x}")
        signs = []
        for mode in ("low", "high"):
            base = levels[x + "/" + mode + "_base"]
            policy = levels[x + "/" + mode + "_policy"]
            for item in (base, policy):
                require(point[item["case"]] == item["riders"], f"point level: {x}")
            for key in (
                "riders",
                "out",
                "back",
                "peak_empty_in",
                "qo",
                "qi",
                "peak_qo",
                "peak_qi",
                "wtp_net",
            ):
                delta = Decimal(policy[key]) - Decimal(base[key])
                close(delta, point[mode + "_delta_" + key], f"point contrast: {x} {mode} {key}")
            signs.append(sign(Decimal(policy["riders"]) - Decimal(base["riders"])))
            require(point[mode + "_sign"] == signs[-1], f"point sign: {x} {mode}")
        reversal = set(signs) == {"+", "-"}
        require(point["reversal"] == str(reversal), f"point reversal: {x}")
        if reversal:
            reversals.append(x)
    require(
        reversals == summary["reversals"] == REVERSALS and summary["example"] == reversals[0],
        "exploratory reversals",
    )
    for mode in ("low", "high"):
        signs = {x: row[mode + "_sign"] for x, row in points.items()}
        bands = [
            {
                "left": a,
                "right": b,
                "signs": [signs[a], signs[b]],
                "width": str(Decimal(b) - Decimal(a)),
            }
            for a, b in pairwise(signs)
            if signs[a] != signs[b]
        ]
        require(
            len(bands) == 1
            and bands[0]["width"] == str(RESOLUTION)
            and summary["bands"][mode] == {"strict_adjacent": bands, "indeterminate": []},
            f"sign change bands: {mode}",
        )


def audit_example(root, points, levels, extra):
    example = json.loads(read(root, "exploration/example.json"))
    x = REVERSALS[0]
    require(example["A_H"] == x, "example selection")
    for case in CASES:
        totals = extra["cases"][case]["total_exact"]
        row = levels[x + "/" + case]
        for key, field in (("riders", "cs"), ("out", "cs_out"), ("back", "cs_in")):
            close(example["cases"][case][key], totals[field], f"example: {case} {key}")
            close(row[key], totals[field], f"replicated case: {case} {key}")
    for mode, direction in (("low", "positive"), ("high", "negative")):
        comparison = extra["comparisons"][mode]
        require(comparison["direction"] == direction, "example direction")
        for key, field in (("riders", "cs"), ("out", "cs_out"), ("back", "cs_in")):
            expected = comparison["delta_exact"][field]
            close(example["deltas"][mode][key], expected, f"example delta: {mode} {key}")
            close(points[x][mode + "_delta_" + key], expected, f"replicated contrast: {mode} {key}")


def exploration(root, models, observed, extra):
    approval = read(root, "design/exploration-approval.md", extra["approval_sha256"])
    require(approval == read(root, "exploration/exploration-approval.md"), "exploration approval")
    execution = json.loads(read(root, "exploration/execution.json"))
    summary = json.loads(read(root, "exploration/summary.json"))
    require(
        summary["engine"] == "2.6.0"
        and Decimal(str(summary["threshold"])) == EPS
        and Decimal(summary["resolution"]) == RESOLUTION
        and summary["stop"] == "four_bisections"
        and (
            summary["points"],
            summary["new_points"],
            summary["scenarios"],
            summary["new_scenarios"],
            summary["approved_scenarios"],
        )
        == (21, 19, 84, 76, 84)
        and not any(summary[k] for k in ("skipped", "failed_points", "blocked", "retries")),
        "exploration summary",
    )
    points = unique(rows(root, "exploration/points.csv"), "A_H", 21)
    levels = unique(rows(root, "exploration/scenarios.csv"), "name", 84)
    stages = selection(points, execution)
    order = [(x, case) for x in stages for case in CASES]
    suffixes = ("", ".solution", ".compiled", ".verify", ".audit")
    with ZipFile(io.BytesIO(read(root, "exploration/evidence.zip", EXPLORATION))) as archive:
        inventory(archive, {f"{x}/{case}{ext}.json" for x, case in order for ext in suffixes})
        attempts = zip(order, execution["attempts"], levels.values(), strict=True)
        for i, ((x, case), attempt, row) in enumerate(attempts, 1):
            source = stages[x] + "_" + case if stages[x] in GROUPS else "new"
            identity = {
                "index": i,
                "name": x + "/" + case,
                "case": case,
                "stage": stages[x],
                "A_H": x,
                "attempt": 1,
                "source": source,
            }
            require(
                all(attempt[k] == v and row[k] == str(v) for k, v in identity.items()),
                f"execution order: {i}",
            )
            audit_case(archive, models, observed, case, attempt, row, extra)
    audit_points(points, levels, stages, summary)
    audit_example(root, points, levels, extra)


def check(root=ROOT):
    """Read a fixed evidence layout. Check archive digests before opening either ZIP."""
    root = Path(root)
    with ZipFile(io.BytesIO(read(root, "portable.zip", PORTABLE))) as archive:
        models, claims = portable(root, archive)
        observed = preflight(root, archive, models)
    primary, extra = replication(root)
    audit_main(root, observed, claims, primary)
    exploration(root, models, observed, extra)
    return {
        "status": "checked",
        "frozen_engine": "2.6.0",
        "portable_files": 48,
        "main_scenarios": len(observed),
        "main_claims": len(claims),
        "main_reversals": 0,
        "exploration_scenarios": 84,
        "reversals": REVERSALS,
        "independent_example": extra["point"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="published v3.0 evidence directory")
    args = parser.parse_args(argv)
    try:
        report = check(args.root)
    except (
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ArithmeticError,
        OSError,
        csv.Error,
        BadZipFile,
        RecursionError,
    ) as error:
        print(f"Shuttle evidence check failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
