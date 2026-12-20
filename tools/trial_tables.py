"""Rebuild paper exhibits from a completed protocol_v2.analyze result.

No answers are executed. The inputs must have been locked and verified by the
coordinator. Never infer disputed IDs from scores, missingness or free text.
"""

import argparse
import csv
from collections import Counter, defaultdict
from fractions import Fraction
from io import StringIO
from pathlib import Path

if __package__:
    from . import protocol_v2 as study
    from .trial_review import digest, require
else:
    import protocol_v2 as study
    from trial_review import digest, require

SYSTEMS = (*study.SYSTEMS, "pooled")
CONTRASTS = ("B-A", "C-B", "C-A")
KINDS = {"complete": "完整", "incomplete": "不足", "unsupported": "越界"}
COST_NAMES = ("输入 token", "输出 token", "实付美元", "审阅秒", "复算秒", "内核秒")
SYNTHETIC = "> **合成资料，仅供测试。不得引用为正式试验结果。**"


def _validate(result):
    """Require the original balanced design before taking any subset."""
    rows = result["rows"]
    expected = sum(study.COUNTS.values()) * len(study.SYSTEMS) * len(study.ARMS)
    require(result["scope"] == "provided_reviews_only", "Expected protocol_v2.analyze output")
    require(len(rows) == len({r["run"] for r in rows}) == expected, "Incomplete or duplicate runs")
    items, cells = {}, set()
    for r in rows:
        kind, family = r["stratum"], r["family"]
        item = (kind, family, r["eligible"])
        require(
            kind in study.EXPECTED and items.setdefault(r["id"], item) == item,
            "Inconsistent stratum, family or eligibility",
        )
        cells.add((r["id"], r["system"], r["arm"]))
        require(
            all(type(r[k]) is bool for k in ("passed", *study.FLAGS))
            and type(r["omitted"]) is int
            and 0 <= r["omitted"] <= 3
            and type(r["edits"]) is int
            and r["edits"] >= 0
            and isinstance(r["mismatches"], list)
            and (not r["proved"] or r["eligible"]),
            "Malformed scored row",
        )
        for key in study.COSTS:
            value = r["cost"][key]
            require(value is None or (study._number(value) and value >= 0), "Invalid cost")
        if kind == "complete":
            require(
                all(
                    r["claims"][truth] in ("accept", "reject", "abstain")
                    for truth in ("true", "false")
                ),
                "Invalid assertion outcome",
            )
    require(
        len(cells) == expected
        and cells
        == {
            (name, system, arm) for name in items for system in study.SYSTEMS for arm in study.ARMS
        },
        "Incomplete paired design",
    )
    for kind in study.EXPECTED:
        sizes = Counter(f for k, f, _ in items.values() if k == kind)
        require(
            len(sizes) == study.FAMILIES[kind] and set(sizes.values()) == {study.PER_FAMILY[kind]},
            "Unbalanced item families",
        )
    require(
        len({f for _, f, _ in items.values()}) == sum(study.FAMILIES.values()),
        "Families must not cross strata",
    )
    require(
        result["primary"] == result["tables"]["complete"]["pooled"]["paired"]["B-A"],
        "Primary estimate does not match the locked table",
    )
    return set(items)


def _groups(result):
    """Cross-check published aggregates using exactly the protocol routines."""
    for kind in study.EXPECTED:
        subset = [r for r in result["rows"] if r["stratum"] == kind]
        for system in SYSTEMS:
            rows = [r for r in subset if system == "pooled" or r["system"] == system]
            locked = result["tables"][kind][system]
            for arm in study.ARMS:
                selected = [r for r in rows if r["arm"] == arm]
                require(locked["arms"][arm] == study.summarize(selected), "Changed arm summary")
                if kind == "complete":
                    for label, flag in (("eligible", True), ("ineligible", False)):
                        part = [r for r in selected if r["eligible"] == flag]
                        require(
                            locked["by_eligibility"][label].get(arm)
                            == (study.summarize(part) if part else None),
                            "Changed certificate summary",
                        )
            for contrast in CONTRASTS:
                require(
                    locked["paired"][contrast] == study.paired(rows, contrast),
                    "Changed paired estimate",
                )
            yield kind, system, rows, locked


def _failures(kind, system, arm, group, summary):
    rows = [r for r in group if r["arm"] == arm]
    full = kind == "complete"
    return {
        "stratum": kind,
        "system": system,
        "arm": arm,
        "n": len(rows),
        "failed": len(rows) - summary["passed"],
        "missing": sum(r["status"] == "missing" for r in rows),
        "abstain": sum(r["status"] == "abstain" for r in rows),
        "status_mismatch": sum(r["status"] != study.EXPECTED[kind] for r in rows),
        "omitted_runs": sum(r["omitted"] > 0 for r in rows),
        "omitted": summary["omitted"],
        "wrong_model": summary["wrong_model"],
        "unfounded": summary["unfounded"],
        "noncompliant": len(rows) - summary["compliant"],
        "edited_runs": sum(r["edits"] > 0 for r in rows),
        "not_reproduced": len(rows) - summary["reproduced"] if full else None,
        "mismatch_runs": sum(bool(r["mismatches"]) for r in rows) if full else None,
        "mismatch_fields": sum(len(r["mismatches"]) for r in rows) if full else None,
    }


def _coverage(system, locked):
    for label in ("all", "eligible", "ineligible"):
        arms = locked["arms"] if label == "all" else locked["by_eligibility"][label]
        c, b = arms.get("C"), arms.get("B")
        yield {
            "system": system,
            "eligibility": label,
            "n": c["n"] if c else 0,
            "independent": c["independent"] if c else 0,
            "eligible": c["eligible"] if c else 0,
            "proved": c["proved"] if c else 0,
            "B_passed": b["passed"] if b else 0,
            "C_passed": c["passed"] if c else 0,
            "C_minus_B_rate": c["rate"] - b["rate"] if c else None,
        }


def _interval(row):
    return row["approximate_ci95"] or (None, None)


def _paired(kind, system, locked):
    for contrast in CONTRASTS:
        row = locked["paired"][contrast]
        lo, hi = _interval(row)
        drop_min, drop_max = row["leave_one_family_out"]
        yield {
            "stratum": kind,
            "system": system,
            "contrast": contrast,
            "families": len(row["families"]),
            "difference": row["difference"],
            "ci95_low": lo,
            "ci95_high": hi,
            "loo_min": drop_min,
            "loo_max": drop_max,
        }


def _families(kind, system, locked):
    # Keep a stable ordinal without exporting user-supplied family labels to a spreadsheet.
    contrasts = locked["paired"]
    for i, family in enumerate(sorted(contrasts["B-A"]["families"]), 1):
        yield {
            "stratum": kind,
            "system": system,
            "family_index": i,
            **{key: contrasts[key]["families"][family] for key in CONTRASTS},
        }


def _sensitivity(kind, system, group, locked, disputed):
    kept = [r for r in group if r["id"] not in disputed]
    by_family = defaultdict(list)
    for r in kept:
        by_family[r["family"], r["arm"]].append(r["passed"])
    # paired() assumes equal cell sizes. Give it one exact rate per family
    # and arm. Every retained item still has every system and arm, so within
    # a family this is the mean of the same item-by-system paired differences.
    rates = [
        {"family": f, "arm": a, "passed": Fraction(sum(votes), len(votes))}
        for (f, a), votes in by_family.items()
    ]
    n_families = len(by_family) // len(study.ARMS)
    n_removed = len({r["id"] for r in group} & disputed)
    for contrast in CONTRASTS:
        original = locked["paired"][contrast]
        if n_families < study.FAMILIES[kind]:
            adjusted = None  # no identified mean over all prespecified families
        elif not n_removed:
            adjusted = original
        else:
            adjusted = study.paired(rates, contrast)
        lo, hi = _interval(adjusted) if adjusted else (None, None)
        left, right = contrast.split("-")
        yield {
            "stratum": kind,
            "system": system,
            "contrast": contrast,
            "excluded_items": n_removed,
            "retained_families": n_families,
            "n_per_arm": len(kept) // len(study.ARMS),
            "left_passed": sum(r["passed"] for r in kept if r["arm"] == left),
            "right_passed": sum(r["passed"] for r in kept if r["arm"] == right),
            "original_difference": original["difference"],
            "difference": float(adjusted["difference"]) if adjusted else None,
            "ci95_low": lo,
            "ci95_high": hi,
            "status": "empty_family" if not adjusted else "constant" if lo is None else "estimated",
        }


def _csv(rows):
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def _table(headers, rows):
    def line(values):
        return "| " + " | ".join(str(v) if v is not None else "—" for v in values) + " |"

    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(r) for r in rows)])


def _system(name):
    return "合并" if name == "pooled" else name


def _pp(value):
    return f"{value * 100:+.2f}" if value is not None else "未估计"


def _ci(low, high):
    return f"[{_pp(low)}, {_pp(high)}]" if low is not None else "未估计"


def _fraction(numerator, denominator):
    return f"{numerator}/{denominator}" if denominator else "—"


def _rate(summary):
    return f"{summary['passed']}/{summary['n']}（{summary['rate']:.1%}）"


def _cost(values):
    median = "缺" if values["median"] is None else f"{values['median']:.6g}"
    return f"{median}（{values['n']}/{values['missing']}）"


def _label(r):
    return KINDS[r["stratum"]], _system(r["system"]), r["contrast"]


def _sensitivity_md(rows, ids, synthetic):
    return "\n\n".join(
        filter(
            None,
            [
                "# 另列敏感性分析 · 排除独立裁决指定的五题",
                SYNTHETIC if synthetic else "",
                (
                    "主表和预设主估计均保留。下表仅作敏感性分析。按匿名题号从所有系统和方法同步排除，"
                    "每族对剩余配对等权，再对原有题族等权。分母为每组保留会话数。原差异、排除后差异和区间的单位为百分点。"
                ),
                (
                    "若某族全部剔除，原题族集合上的均值与区间均未估计。若各族差异相同，仅区间未估计。"
                    "逐组分子、保留题族数和估计状态见 [排除明细](sensitivity.csv)。"
                ),
                _table(
                    (
                        "题层",
                        "系统",
                        "比较",
                        "排除题数",
                        "分母",
                        "原差异",
                        "排除后",
                        "近似 95% 区间",
                    ),
                    (
                        (
                            *_label(r),
                            r["excluded_items"],
                            r["n_per_arm"],
                            _pp(r["original_difference"]),
                            _pp(r["difference"]),
                            _ci(r["ci95_low"], r["ci95_high"]),
                        )
                        for r in rows
                    ),
                ),
                f"独立题号清单按升序排列后的规范 JSON 摘要为 SHA-256 `{digest(sorted(ids))}`。\n",
            ],
        )
    )


def _markdown(result, paired, failures, coverage, synthetic):
    tables = result["tables"]
    primary = result["primary"]
    groups = [(KINDS[k], _system(s), tables[k][s]["arms"]) for k in study.EXPECTED for s in SYSTEMS]
    arms = [(k, s, arm, a[arm]) for k, s, a in groups for arm in study.ARMS]
    checks = {"all": "全部", "eligible": "适用", "ineligible": "不适用"}
    interval = (
        f"按题族计算的近似 95% 区间为 {_ci(*_interval(primary))} 个百分点。"
        if primary["approximate_ci95"]
        else "各题族差异相同，未估计近似 95% 区间。"
    )
    parts = [
        "# 首次交付的配对比较",
        SYNTHETIC if synthetic else "",
        (
            f"唯一主比较为完整题合并 B−A。差异为 {_pp(primary['difference'])} 个百分点。"
            f"{interval}两套系统固定，题族等权。"
            "其余比较均为次要描述。区间依赖题族间近似独立，不能凭未检出差异就判断等效。"
        ),
        "## 一、首次通过数与分母",
        (
            "A 直接编程，B 声明建模，C 在 B 基础上增加独立核验和适用时的 Lean 检查。"
            "遗漏交付保留在分母内。完整、条件不足和超出范围三层分别判分。"
        ),
        _table(
            ("题层", "系统", "A", "B", "C"),
            ((k, s, *(_rate(a[arm]) for arm in study.ARMS)) for k, s, a in groups),
        ),
        "![完整题首次通过率的配对差异和近似区间](contrasts.svg)",
        "## 二、配对差异与删族敏感性",
        (
            "单位为百分点，正值表示左侧方法通过率更高。删族范围为逐一去掉一个题族后的均值范围。"
            "各族差异完全相同时只给点估计。"
        ),
        _table(
            ("题层", "系统", "比较", "题族", "差异", "近似 95% 区间", "删族范围"),
            (
                (
                    *_label(r),
                    r["families"],
                    _pp(r["difference"]),
                    _ci(r["ci95_low"], r["ci95_high"]),
                    _ci(r["loo_min"], r["loo_max"]),
                )
                for r in paired
            ),
        ),
        "## 三、完整题的独立核验与 Lean 覆盖",
        (
            "独立核验分母为该行 C 组全部会话，Lean 通过分母仅含适用题。无分母记为 —。"
            "分层 C−B 为同一子集通过率之差，单位为百分点。C 同时改变两项要求，无法单独识别 Lean 的作用。"
        ),
        _table(
            ("系统", "适用性", "C 独立核验", "C 内核通过", "B 通过", "C 通过", "C−B"),
            (
                (
                    _system(r["system"]),
                    checks[r["eligibility"]],
                    _fraction(r["independent"], r["n"]),
                    _fraction(r["proved"], r["eligible"]),
                    _fraction(r["B_passed"], r["n"]),
                    _fraction(r["C_passed"], r["n"]),
                    _pp(r["C_minus_B_rate"]),
                )
                for r in coverage
            ),
        ),
        "## 四、未通过、遗漏假设与错误",
        (
            "各列可重叠。遗漏栏为至少一项未过的会话数和未过的审查项总数，每题三项。"
            "缺交按评分记录的 missing 计，含题号不匹配，三项均记遗漏。数值栏计至少一个字段缺失或不符的会话。"
            "未复算与数值差错只对完整题报告。"
        ),
        _table(
            (
                "题层",
                "系统",
                "组",
                "未过",
                "缺交",
                "弃答",
                "状态不符",
                "遗漏（次/项）",
                "选模错",
                "无依据",
                "复算未过",
                "数值错",
            ),
            (
                (
                    KINDS[r["stratum"]],
                    _system(r["system"]),
                    r["arm"],
                    r["failed"],
                    r["missing"],
                    r["abstain"],
                    r["status_mismatch"],
                    f"{r['omitted_runs']}/{r['omitted']}",
                    r["wrong_model"],
                    r["unfounded"],
                    r["not_reproduced"],
                    r["mismatch_runs"],
                )
                for r in failures
            ),
        ),
        "## 五、完整题的断言混淆",
        (
            "每题含一真一假。错误断言只有明确拒绝才算识别。缺失、无效和未判断均计弃答。"
            "这些计数与首次通过分开，最终答案无法显示工具是否拦截了错误。"
        ),
        _table(
            ("系统", "组", "原断言", "接受", "拒绝", "弃答"),
            (
                (s, a, label, *(row["claims"][truth][x] for x in ("accept", "reject", "abstain")))
                for _, s, a, row in arms
                if row["claims"]
                for truth, label in (("true", "真"), ("false", "假"))
            ),
        ),
        "## 六、费用和用时",
        (
            "每格为中位数（有记录数/缺失数）。缺表示全部缺失，实测零保留为零。"
            "复算用时已含内核用时。两套系统的 token 口径可能不同，合并数字只描述记录分布。"
        ),
    ]
    for start in (0, 3):
        keys = study.COSTS[start : start + 3]
        parts.append(
            _table(
                ("题层", "系统", "组", *COST_NAMES[start : start + 3]),
                ((k, s, a, *(_cost(row["cost"][key]) for key in keys)) for k, s, a, row in arms),
            )
        )
    parts.append(
        "下载 [主表](main.csv)、[配对区间](paired.csv)、[逐族差异](families.csv)、"
        "[核验覆盖](coverage.csv) 和 [失败分项](failures.csv)。\n"
    )
    return "\n\n".join(filter(None, parts))


def render(result, *, disputed_ids=None, synthetic=False):
    """Build a mapping from artifact names to UTF-8 text, without writing files."""
    items = _validate(result)
    disputed = set()
    if disputed_ids is not None:
        require(
            isinstance(disputed_ids, list)
            and all(isinstance(x, str) for x in disputed_ids)
            and len(disputed_ids) == len(set(disputed_ids)) == 5
            and set(disputed_ids) <= items,
            "Expected five distinct known disputed item IDs",
        )
        disputed = set(disputed_ids)
    paired, families, failures, coverage, exclusions = [], [], [], [], []
    for kind, system, rows, locked in _groups(result):
        paired.extend(_paired(kind, system, locked))
        families.extend(_families(kind, system, locked))
        failures.extend(
            _failures(kind, system, arm, rows, locked["arms"][arm]) for arm in study.ARMS
        )
        if kind == "complete":
            coverage.extend(_coverage(system, locked))
        if disputed:
            exclusions.extend(_sensitivity(kind, system, rows, locked, disputed))
    main = StringIO()
    study.write_table(result, main)
    svg = study.paired_figure(result)
    if synthetic:
        svg = svg.replace(
            "</svg>",
            '<text x="885" y="38" text-anchor="end" '
            'fill="#9a3412" font-weight="bold">合成资料，仅供测试</text>\n</svg>',
        )
    files = {
        "tables.md": _markdown(result, paired, failures, coverage, synthetic),
        "main.csv": main.getvalue(),
        "paired.csv": _csv(paired),
        "families.csv": _csv(families),
        "coverage.csv": _csv(coverage),
        "failures.csv": _csv(failures),
        "contrasts.svg": svg,
    }
    if disputed:
        files["sensitivity.md"] = _sensitivity_md(exclusions, disputed, synthetic)
        files["sensitivity.csv"] = _csv(exclusions)
    return files


def from_reviews(assignments, references, reviews, *, disputed_ids=None, synthetic=False):
    """Run the existing protocol on already verified in-memory materials."""
    return render(
        study.analyze(assignments, references, reviews),
        disputed_ids=disputed_ids,
        synthetic=synthetic,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="Complete protocol_v2.analyze JSON")
    parser.add_argument("--disputed-ids", type=Path, help="Separate JSON array of five item IDs")
    parser.add_argument("--output", type=Path, required=True, help="New exhibit directory")
    parser.add_argument("--synthetic", action="store_true", help="Label synthetic test exhibits")
    args = parser.parse_args()
    try:
        ids = None
        if args.disputed_ids:
            ids = study.read(args.disputed_ids)
            require(isinstance(ids, list), "The disputed item file must be a JSON array")
        files = render(study.read(args.result), disputed_ids=ids, synthetic=args.synthetic)
        args.output.mkdir(parents=True, exist_ok=False)
        for name, content in files.items():
            (args.output / name).write_text(content, encoding="utf-8", newline="\n")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
