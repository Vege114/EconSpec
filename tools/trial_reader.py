"""Build an offline case reader from the verified CSV output of trial_release.py."""

import argparse
import base64
import csv
import hashlib
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

if __package__:
    from . import trial_tables as tables
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_tables as tables

study = tables.study
ARMS = study.ARMS
ACTIONS = {"solved": "求解", "clarify": "追问", "unsupported": "说明越界", "abstain": "弃答"}
ABSENT = {"error": "故障", "timeout": "超时", "missing": "缺交", "invalid": "无效答卷"}
STAGES = {
    "unavailable": "收件",
    "unexpected_action": "作答状态",
    "semantics": "经济设定",
    "procedure": "程序合规或改动",
    "values": "参考数值",
    "replay": "复算",
    "independent_check": "独立核验",
    "theorem": "定理检查",
    "passed": "通过",
}


def _read(directory, name, *keys):
    """Index by the published grain. Project displayed fields separately."""
    rows = {}
    with (directory / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        tables.require(headers and len(headers) == len(set(headers)), f"{name}: bad header")
        for row in reader:
            key = tuple(row[k] for k in keys)
            tables.require(
                key not in rows and None not in row and None not in row.values(),
                f"{name}: duplicate key or malformed record",
            )
            rows[key] = row
    return rows


def _check(row, **expected):
    for key, value in expected.items():
        if isinstance(value, float):
            same = math.isclose(float(row[key]), value, rel_tol=0, abs_tol=1e-13)
        else:
            same = row[key] == ("" if value is None else str(value))
        tables.require(same, f"Aggregate mismatch in {key}")


def _sessions(directory):
    cells = _read(directory, "sessions", "id", "system", "arm")
    items, runs = {}, set()
    for (item, system, arm), row in cells.items():
        kind, number, run = row["stratum"], row["family_no"], row["run"]
        tables.require(
            re.fullmatch("H[0-9a-f]{16}", item)
            and re.fullmatch("[0-9a-f]{64}", run)
            and run not in runs
            and system in study.SYSTEMS
            and arm in ARMS
            and kind in study.EXPECTED
            and re.fullmatch("[1-9][0-9]?", number)
            and items.setdefault(item, (kind, int(number))) == (kind, int(number)),
            "Invalid or inconsistent session label",
        )
        runs.add(run)
        receipt, action, stage = row["receipt"], row["action"], row["first_failed_check"]
        submitted = receipt == "submitted"
        tables.require(
            ((submitted and action in ACTIONS) or (receipt in ABSENT and action == "missing"))
            and stage in STAGES
            and (stage == "unavailable") == (not submitted)
            and (stage == "unexpected_action") == (submitted and action != study.EXPECTED[kind])
            and row["passed"] == str(int(stage == "passed")),
            "Inconsistent outcome",
        )
        cells[item, system, arm] = {
            "run": run,
            "action": ACTIONS[action] if submitted else ABSENT[receipt],
            "stage": STAGES[stage],
            "passed": int(row["passed"]),
        }

    expected = Counter(
        {
            (k, i): study.PER_FAMILY[k]
            for k, count in study.FAMILIES.items()
            for i in range(1, count + 1)
        }
    )
    tables.require(
        Counter(items.values()) == expected
        and len(cells) == len(items) * len(ARMS) * len(study.SYSTEMS),
        "Incomplete paired design",
    )
    pairs = {k: [] for k in study.EXPECTED}
    for item, (kind, family) in sorted(items.items()):
        for system in study.SYSTEMS:
            pairs[kind].append(
                {
                    "id": item,
                    "system": system,
                    "family": family,
                    **{arm: cells[item, system, arm] for arm in ARMS},
                }
            )
    return pairs


def _view(kind, system, group, main, paired, families, discordance):
    """Reproduce the protocol quantities and reconcile the fields shown on screen."""
    prefix = kind, system
    n = len(group)
    rates = {}
    for arm in ARMS:
        hits = sum(p[arm]["passed"] for p in group)
        _check(main.pop((*prefix, arm)), passed=hits, n=n, rate=hits / n)
        rates[arm] = f"{hits}/{n}（{hits / n:.1%}）"
    view = {"rates": rates}
    rows = [
        {"family": p["family"], "arm": a, "passed": p[a]["passed"]} for p in group for a in ARMS
    ]
    family_rows = [families.pop((*prefix, str(i))) for i in range(1, study.FAMILIES[kind] + 1)]
    for contrast in tables.CONTRASTS:
        left, right = contrast.split("-")
        counts = Counter((p[left]["passed"], p[right]["passed"]) for p in group)
        estimate = study.paired(rows, contrast)
        delta = estimate["difference"]
        low, high = estimate["approximate_ci95"] or (None, None)
        lo, hi = estimate["leave_one_family_out"]
        _check(
            paired.pop((*prefix, contrast)),
            families=len(family_rows),
            difference=delta,
            ci95_low=low,
            ci95_high=high,
            loo_min=lo,
            loo_max=hi,
        )
        _check(
            discordance.pop((*prefix, contrast)),
            pairs=n,
            both=counts[1, 1],
            left_only=counts[1, 0],
            right_only=counts[0, 1],
            neither=counts[0, 0],
            difference=delta,
        )
        for index, row in enumerate(family_rows, 1):
            _check(row, **{contrast: estimate["families"][index]})
        view[contrast] = {
            "delta": tables._pp(delta),
            "ci": tables._ci(low, high),
            "loo": tables._ci(lo, hi),
            # Each family contains 5, 10 or 20 pairs, so these points are integers.
            "families": [round(x * 100) for x in estimate["families"].values()],
        }
    return view


def load_data(directory):
    pairs = _sessions(directory)
    summaries = [
        _read(directory, name, "stratum", "system", key)
        for name, key in (
            ("main", "arm"),
            ("paired", "contrast"),
            ("families", "family_index"),
            ("discordance", "contrast"),
        )
    ]
    views = {}
    for kind, cases in pairs.items():
        views[kind] = {}
        for system in tables.SYSTEMS:
            group = [p for p in cases if system == "pooled" or p["system"] == system]
            views[kind][system] = _view(kind, system, group, *summaries)
    tables.require(not any(summaries), "Unexpected aggregate rows")
    return {"views": views, "pairs": pairs}


def _systems(synthetic):
    if synthetic:
        return "S1、S2 均为模拟系统。"
    systems = study.read(study.PUBLIC.with_name("registration.json"))["accounting"]["systems"]
    models = [systems[s]["model"] for s in study.SYSTEMS]
    tables.require(
        all(re.fullmatch(r"[a-zA-Z0-9._-]{1,64}", m) for m in models), "Unexpected model identifier"
    )
    return f"登记模型为 S1 {models[0]}、S2 {models[1]}。"


def render(directory, *, synthetic=False):
    data = load_data(directory)
    complete = data["views"]["complete"]
    primary = complete["pooled"]["B-A"]
    matrix = []
    for arm, label in zip(ARMS, ("直接编程", "声明建模", "增加核验"), strict=True):
        cells = [complete[s]["rates"][arm].replace("（", "<br>（") for s in tables.SYSTEMS]
        matrix.append(
            f'<tr><th scope="row">{arm} {label}</th><td>' + "</td><td>".join(cells) + "</td></tr>"
        )
    page = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    script = page.split("<script>")[1].split("</script>")[0]
    substitutions = {
        "HASH": base64.b64encode(hashlib.sha256(script.encode()).digest()).decode(),
        "SAMPLE": "合成资料，仅供测试。不得引用为正式试验结果。" if synthetic else "",
        "SYSTEMS": _systems(synthetic),
        "DELTA": primary["delta"],
        "CI": primary["ci"],
        "LOO": primary["loo"],
        "MATRIX": "".join(matrix),
        "DATA": json.dumps(
            data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).replace("<", r"\u003c"),
    }
    return re.sub(r"@@([A-Z]+)@@", lambda match: substitutions[match[1]], page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Verified output of trial_release.py")
    parser.add_argument("--output", required=True, type=Path, help="New standalone HTML file")
    parser.add_argument("--synthetic", action="store_true", help="Label a synthetic rehearsal")
    parser.add_argument("--check", action="store_true", help="Compare bytes without writing")
    args = parser.parse_args()
    try:
        content = render(args.directory, synthetic=args.synthetic).encode()
        if args.check:
            tables.require(args.output.read_bytes() == content, "Reader differs from rebuild")
        else:
            with args.output.open("xb") as output:
                output.write(content)
    except (OSError, KeyError, TypeError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
