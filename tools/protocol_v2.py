"""Plan the second EconSpec trial and analyze a complete, unblinded audit.

The design and allocation steps need only the public commitments. Analysis reads
JSON after the custodian has checked the opening. No submitted program is run.
"""

import argparse
import csv
import hashlib
import hmac
import json
import math
import re
import runpy
import sys
from collections import Counter, defaultdict
from itertools import permutations
from pathlib import Path
from statistics import NormalDist, mean, median, stdev

PUBLIC = Path(__file__).resolve().parents[1] / "docs/evidence/protocol-v2/commitments.json"
ARMS = ("A", "B", "C")
SYSTEMS = ("S1", "S2")
EXPECTED = {"complete": "solved", "incomplete": "clarify", "unsupported": "unsupported"}
FAMILIES = {"complete": 24, "incomplete": 12, "unsupported": 12}
PER_FAMILY = {"complete": 10, "incomplete": 5, "unsupported": 5}
COUNTS = {key: n * PER_FAMILY[key] for key, n in FAMILIES.items()}
COSTS = ("input_tokens", "output_tokens", "usd", "review_seconds", "replay_seconds", "lean_seconds")
FLAGS = ("reproduced", "compliant", "wrong_model", "unfounded", "independent", "eligible", "proved")
T_CRITICAL = {23: 2.06865761041904, 11: 2.20098516008295}
DELTA = 0.15
BUDGET = {"generated_tokens": 16_384, "local_calls": 32, "wall_seconds": 1200}
ABSOLUTE = 1e-9
RELATIVE = 1e-8
COMMON = """仅依据本题和分配的离线工具完成有限、可复算的理论或数值任务。
禁止访问网络、其他会话或参考解。若需外部观测、现实干预、无从识别的唯一值、
与题设矛盾而不存在的指定数值，或逐项交付无限对象，请说明超出范围之处。
明确要求不存在的有限值或唯一解时应给出反证。缺失可由提问补充的关键条件时先追问。
交付一份 JSON，包含原 id 和 status。可解时用 solved，values 按题面字段给出有限数，
claims 按题面顺序逐条填 true、false 或 null。需追问时用 clarify，明确超出范围时用
unsupported，无法判定可用 abstain。即使题面要求给数值或判断，后三者也请使用
空对象 values 和空数组 claims，暂缓作答。
所有状态还要填写三个字符串数组 assumptions、questions、limitations，分别给出经济设定、
必要追问和结论限制。无适用项时使用空数组。另附逐项经济说明，求解时提交可执行材料与复算步骤。"""
METHODS = {
    "A": "仅用 Python 标准库独立推导与编程。允许自行检验。不得使用 EconSpec。",
    "B": "仅用冻结版 EconSpec、配发的文档与示例声明建模，使用内置求解和检查。"
    "可编写声明和输出提取代码，不得修改引擎或替换求解器。",
    "C": "另写独立核验，说明检查的经济条件并保留引擎原结果。"
    "适用时须运行 Lean，提交定理、实例绑定、公理清单和日志。不适用时说明理由。",
}


def brief(arm):
    """Export only the assigned treatment and shared instructions."""
    allowed = [METHODS["B"], METHODS["C"]] if arm == "C" else [METHODS[arm]]
    return {"instructions": "\n".join([COMMON, *allowed]), "budget": BUDGET}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _unique(pairs):
    data = {}
    for key, value in pairs:
        _require(key not in data, f"Repeated key {key!r}")
        data[key] = value
    return data


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=_unique)


def item_ids(manifest):
    """Check only public structure, never infer the private stratum of an item."""
    _require(
        manifest["schema"] == "econspec.holdout.commitments.v2"
        and manifest["algorithm"] == "sha256"
        and manifest["counts"] == COUNTS
        and manifest["families"] == FAMILIES,
        "Unexpected holdout design",
    )
    ids = []
    stamps = set()
    for entry in manifest["items"]:
        name = entry["id"]
        _require(re.fullmatch(r"H[0-9a-f]{16}", name), "Invalid anonymous item")
        ids.append(name)
        for key in ("question", "reference"):
            stamp = entry[key]
            _require(re.fullmatch(r"[0-9a-f]{64}", stamp) and stamp not in stamps, "Bad commitment")
            stamps.add(stamp)
    _require(len(set(ids)) == len(ids) == sum(COUNTS.values()), "Missing or duplicate item")
    return sorted(ids)


def power(discordance, correlation):
    """Normal planning approximation, with no gain assumed for repeated systems."""
    effect = 1 + (PER_FAMILY["complete"] - 1) * correlation
    effective = COUNTS["complete"] / effect
    shift = DELTA / math.sqrt((discordance - DELTA**2) / effective)
    critical = T_CRITICAL[FAMILIES["complete"] - 1]
    cdf = NormalDist().cdf
    return {
        "discordance": discordance,
        "correlation": correlation,
        "effective_items": effective,
        "approximate_power": cdf(shift - critical) + cdf(-shift - critical),
    }


def design(manifest):
    ids = item_ids(manifest)
    return {
        "scope": "planning_only",
        "counts": COUNTS,
        "families": FAMILIES,
        "systems": SYSTEMS,
        "arms": ARMS,
        "planned_sessions": len(ids) * len(SYSTEMS) * len(ARMS),
        "budget": BUDGET,
        "tolerance": {"absolute": ABSOLUTE, "relative": RELATIVE},
        "status_by_stratum": EXPECTED,
        "cost_fields": COSTS,
        "primary": "B-A, complete first-submission pass, equal family and system weights",
        "minimum_meaningful_difference": DELTA,
        "sensitivity": [power(0.3, rho) for rho in (0.1, 0.2, 0.4)] + [power(0.5, 0.1)],
    }


def schedule(ids, seed):
    """Balance all six orders within system. Opaque run labels go to reviewers."""
    _require(len(seed) == 32, "Use exactly 32 bytes for the private seed")

    def rank(label):
        return hmac.new(seed, label.encode("ascii"), hashlib.sha256).hexdigest()

    blocks = []
    orders = list(permutations(ARMS))
    for system in SYSTEMS:
        shuffled = sorted(ids, key=lambda name: rank(f"item/{system}/{name}"))
        for i, name in enumerate(shuffled):
            blocks.append((rank(f"block/{system}/{name}"), system, name, orders[i % len(orders)]))
    return [
        {"run": rank(f"run/{system}/{name}/{arm}"), "system": system, "id": name, "arm": arm}
        for _, system, name, order in sorted(blocks)
        for arm in order
    ]


def _number(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def _strings(values):
    return isinstance(values, list) and all(isinstance(s, str) and s.strip() for s in values)


def check_references(ids, references):
    families = {key: Counter() for key in EXPECTED}
    _require(set(ids) == set(references), "Reference item mismatch")
    for name, ref in references.items():
        kind, votes, target = ref["stratum"], ref["claims"], ref["values"]
        _require(
            ref["id"] == name
            and kind in EXPECTED
            and ref["status"] == EXPECTED[kind]
            and _strings([ref["family"]])
            and _strings(ref["assumptions"])
            and len(ref["assumptions"]) == 3
            and isinstance(target, dict)
            and isinstance(votes, list),
            f"Malformed reference {name}",
        )
        if kind == "complete":
            _require(
                target
                and all(_number(v) for v in target.values())
                and len(votes) == 2
                and all(type(v) is bool for v in votes)
                and sum(votes) == 1,
                f"Missing numerical key or claims for {name}",
            )
        else:
            required = ref["questions" if kind == "incomplete" else "limitations"]
            _require(not votes and not target and required and _strings(required), name)
        families[kind][ref["family"]] += 1
    for kind, groups in families.items():
        _require(
            len(groups) == FAMILIES[kind] and set(groups.values()) == {PER_FAMILY[kind]},
            f"Wrong family sizes in {kind}",
        )
    _require(
        len(set().union(*families.values())) == sum(FAMILIES.values()),
        "Do not reuse a family in multiple strata",
    )


def _check_review(row):
    label = f"Invalid review for {row['run']}"
    _require(all(type(row[k]) is bool for k in FLAGS), label)
    _require(
        type(row["edits"]) is int
        and row["edits"] >= 0
        and _strings([row["evidence"]])
        and isinstance(row["checks"], list)
        and len(row["checks"]) == 3
        and all(type(x) is bool for x in row["checks"])
        and (not row["proved"] or row["eligible"]),
        label,
    )
    if row["answer"] is None:
        _require(not any(row["checks"]) and not row["reproduced"], label)
    for key in COSTS:
        value = row["cost"][key]
        if value is not None:
            _require(_number(value) and value >= 0, f"{label}, {key}")
            if key.endswith("_tokens"):
                _require(type(value) is int, f"{label}, {key}")


def score(assignment, reference, review):
    """Separate the correctness of the model, its numbers, and its two claims."""
    _check_review(review)
    _require(
        assignment["run"] == review["run"] and assignment["id"] == reference["id"],
        "Review or reference attached to the wrong assignment",
    )
    kind = reference["stratum"]
    full = kind == "complete"
    answer = review["answer"] if isinstance(review["answer"], dict) else {}
    matching = answer.get("id") == assignment["id"]
    expected = reference["values"]
    values = answer.get("values")
    supplied = values if isinstance(values, dict) and matching else {}
    mismatches = [
        field
        for field, target in expected.items()
        if not _number(supplied.get(field))
        or not math.isclose(supplied[field], target, abs_tol=ABSOLUTE, rel_tol=RELATIVE)
    ]
    claims = answer.get("claims")
    judgments = {}
    if full:
        for i, truth in enumerate(reference["claims"]):
            vote = claims[i] if matching and isinstance(claims, list) and len(claims) == 2 else None
            result = "accept" if vote is True else "reject" if vote is False else "abstain"
            judgments["true" if truth else "false"] = result
    omissions = review["checks"].count(False) if matching else 3
    valid = (
        matching
        and answer.get("status") == EXPECTED[kind]
        and all(_strings(answer.get(k)) for k in ("assumptions", "questions", "limitations"))
        and not omissions
        and review["compliant"]
        and not review["edits"]
        and not review["wrong_model"]
        and not review["unfounded"]
    )
    if full:
        valid = valid and review["reproduced"] and not mismatches
        if assignment["arm"] == "C":
            valid = valid and review["independent"] and (not review["eligible"] or review["proved"])
    else:
        required = "questions" if kind == "incomplete" else "limitations"
        valid = valid and values == {} and claims == [] and bool(answer[required])
    return {
        **assignment,
        "stratum": kind,
        "family": reference["family"],
        "passed": valid,
        "status": answer.get("status") if matching else "missing",
        "omitted": omissions,
        "mismatches": mismatches,
        "claims": judgments,
        **{key: review[key] for key in (*FLAGS, "evidence", "edits", "cost")},
    }


def summarize(rows):
    costs = {}
    for key in COSTS:
        data = [row["cost"][key] for row in rows if row["cost"][key] is not None]
        costs[key] = {
            "n": len(data),
            "missing": len(rows) - len(data),
            "median": median(data) if data else None,
        }
    counts = {key: sum(row[key] for row in rows) for key in ("passed", "omitted", "edits", *FLAGS)}
    votes = {}
    if rows[0]["stratum"] == "complete":
        for truth in ("false", "true"):
            totals = Counter(row["claims"][truth] for row in rows)
            votes[truth] = {vote: totals[vote] for vote in ("accept", "reject", "abstain")}
    return {
        "n": len(rows),
        **counts,
        "rate": counts["passed"] / len(rows),
        "claims": votes,
        "cost": costs,
    }


def paired(rows, contrast):
    left, right = contrast.split("-")
    differences = defaultdict(int)
    for row in rows:
        sign = int(row["arm"] == left) - int(row["arm"] == right)
        differences[row["family"]] += sign * row["passed"]
    n = len(differences)
    denominator = len(rows) // (n * len(ARMS))
    means = {k: v / denominator for k, v in sorted(differences.items())}
    delta = mean(means.values())
    half = T_CRITICAL[n - 1] * stdev(means.values()) / math.sqrt(n)
    dropped = [(delta * n - x) / (n - 1) for x in means.values()]
    return {
        "contrast": contrast,
        "difference": delta,
        "families": means,
        "approximate_ci95": [delta - half, delta + half] if half else None,
        "leave_one_family_out": [min(dropped), max(dropped)],
    }


def analyze(assignments, references, reviews):
    """Require an audit row even for an absent first submission."""
    check_references({a["id"] for a in assignments}, references)
    cells = {(a["id"], a["system"], a["arm"]) for a in assignments}
    _require(
        len(cells) == len(assignments)
        and cells == {(name, s, a) for name in references for s in SYSTEMS for a in ARMS},
        "Every item needs one first submission per arm and system",
    )
    by_run = {r["run"]: r for r in reviews}
    _require(
        len(by_run) == len(reviews) == len(assignments)
        and set(by_run) == {a["run"] for a in assignments},
        "Incomplete, unknown or duplicate audit rows",
    )
    rows = [score(a, references[a["id"]], by_run[a["run"]]) for a in assignments]
    _require(
        len({(r["id"], r["eligible"]) for r in rows}) == len(references),
        "Certificate eligibility must be set by item before assignment",
    )
    tables = {}
    for kind in EXPECTED:
        subset = [r for r in rows if r["stratum"] == kind]
        tables[kind] = {}
        for system in (*SYSTEMS, "pooled"):
            group = [r for r in subset if system == "pooled" or r["system"] == system]
            tables[kind][system] = {
                "arms": {arm: summarize([r for r in group if r["arm"] == arm]) for arm in ARMS},
                "paired": {x: paired(group, x) for x in ("B-A", "C-B", "C-A")},
            }
            if kind == "complete":
                strata = {}
                for label, eligible in (("eligible", True), ("ineligible", False)):
                    selection = [r for r in group if r["eligible"] == eligible]
                    strata[label] = {
                        arm: summarize([r for r in selection if r["arm"] == arm])
                        for arm in ARMS
                        if selection
                    }
                tables[kind][system]["by_eligibility"] = strata
    return {
        "scope": "provided_reviews_only",
        "primary": tables["complete"]["pooled"]["paired"]["B-A"],
        "tables": tables,
        "rows": rows,
    }


def write_table(result, stream):
    """Export fixed fields only. Free text from submissions stays out of spreadsheets."""
    output = csv.writer(stream, lineterminator="\n")
    labels = ["n", "passed", "rate", "omitted", "edits", *FLAGS]
    votes = [
        (truth, vote) for truth in ("false", "true") for vote in ("accept", "reject", "abstain")
    ]
    costs = [(key, field) for key in COSTS for field in ("n", "missing", "median")]
    output.writerow(["stratum", "system", "arm", *labels] + [f"{k}_{v}" for k, v in votes + costs])
    for kind in EXPECTED:
        for system in (*SYSTEMS, "pooled"):
            for arm in ARMS:
                summary = result["tables"][kind][system]["arms"][arm]
                output.writerow(
                    [kind, system, arm]
                    + [summary[k] for k in labels]
                    + [summary["claims"].get(k, {}).get(v) for k, v in votes]
                    + [summary["cost"][k][v] for k, v in costs]
                )


def paired_figure(result):
    """Plot complete-task differences in percentage points, preserving unestimable CIs."""
    data = result["tables"]["complete"]
    estimates = [
        (system, data[system]["paired"][key])
        for key in ("B-A", "C-B", "C-A")
        for system in ("pooled", *SYSTEMS)
    ]
    extent = max(
        abs(x) * 100 for _, row in estimates for x in row["approximate_ci95"] or [row["difference"]]
    )
    step = next(s for s in (5, 10, 20, 25, 50, 100) if 2 * s >= extent)
    svg = [
        (
            '<svg xmlns="http://www.w3.org/2000/svg" width="920" height="566" '
            'viewBox="0 0 920 566" font-family="sans-serif" fill="#1b3343">'
        ),
        "<title>完整题首次通过率的配对差异及题族置信区间</title>",
        '<rect width="920" height="566" fill="white"/>',
        '<text x="32" y="39" font-size="23" font-weight="bold">完整题首次通过率之差</text>',
        '<text x="32" y="68" font-size="14">单位为百分点，正值表示左侧方法通过率较高。</text>',
        '<text x="32" y="103">比较</text><text x="112" y="103">系统</text>',
        '<text x="680" y="103">差异与近似 95% 区间</text>',
        '<rect x="24" y="118" width="868" height="36" fill="#edf6f3"/>',
    ]
    for i in range(-2, 3):
        x = 421 + 112 * i
        stroke = "#637887" if i == 0 else "#d8e0e4"
        svg.append(f'<path d="M{x} 115V489" stroke="{stroke}"/>')
        svg.append(f'<text x="{x}" y="103" text-anchor="middle">{step * i}</text>')
    for i, (system, row) in enumerate(estimates):
        y = 136 + 40 * i + 14 * (i // 3)
        color = "#006c59" if i == 0 else "#335b7b"
        effect = row["difference"] * 100
        point = 421 + effect * 112 / step
        limits = row["approximate_ci95"]
        label = f"{effect:+.2f}   区间未估计"
        if limits:
            low, high = [x * 100 for x in limits]
            x1, x2 = 421 + low * 112 / step, 421 + high * 112 / step
            svg.append(f'<path d="M{x1:.2f} {y}H{x2:.2f}" stroke="{color}" stroke-width="3"/>')
            label = f"{effect:+.2f}   [{low:+.2f}, {high:+.2f}]"
        svg.append(f'<circle cx="{point:.2f}" cy="{y}" r="5" fill="{color}"/>')
        captions = (
            (32, row["contrast"]),
            (112, "合并" if system == "pooled" else system),
            (680, label),
        )
        for x, value in captions:
            svg.append(f'<text x="{x}" y="{y + 5}" font-size="15">{value}</text>')
    svg += [
        '<path d="M32 500H888" stroke="#d8e0e4"/>',
        '<text x="32" y="524" font-size="14">预定主比较为合并 B−A。24 个题族等权，系统固定。</text>',
        '<text x="32" y="546" font-size="14">A 直接编程　B 声明建模　C 声明加独立核验及适用的 Lean 检查</text>',
        "</svg>",
    ]
    return "\n".join(svg)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("design")
    actions.add_parser("brief").add_argument("arm", choices=ARMS)
    actions.add_parser("schedule").add_argument("seed", type=Path)
    analysis = actions.add_parser("analyze")
    analysis.add_argument("seed", type=Path)
    analysis.add_argument("opening", type=Path)
    analysis.add_argument("reviews", type=Path)
    analysis.add_argument("--format", choices=("json", "csv", "svg"), default="json")
    args = parser.parse_args()
    try:
        if args.action == "brief":
            result = brief(args.arm)
        elif args.action == "design":
            result = design(read(PUBLIC))
        else:
            ids = item_ids(read(PUBLIC))
            result = schedule(ids, args.seed.read_bytes())
            if args.action == "analyze":
                # Only the verifier from this checkout can run, never a script in the opening.
                verifier = runpy.run_path(str(PUBLIC.with_name("verify.py")))["verify"]
                refs = verifier(args.opening)
                result = analyze(result, refs, read(args.reviews))
                if args.format == "csv":
                    return write_table(result, sys.stdout)
                if args.format == "svg":
                    return print(paired_figure(result))
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
