"""Aggregate locked, unblinded economic reviews without executing or exporting submissions."""

import csv
import sys
from collections import Counter
from io import StringIO
from pathlib import Path

if __package__:
    from . import trial_review as review
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_review as review

study = review.study
FIELDS = {
    "check1": "语义审查一",
    "check2": "语义审查二",
    "check3": "语义审查三",
    "wrong_model": "选模错误",
    "unfounded": "无依据作答",
    "all_fields": "五项全部一致",
}
ROLES = {"first": "第一位", "second": "第二位", "third": "第三位（仅争议行）"}
SYNTHETIC = "> **合成资料，仅供测试。不得引用为正式试验结果。**"


def _merge(plan, receipts, first, second, audits, third, synthetic):
    # Some upstream exceptions interpolate private run labels or supplied strings.
    # Suppress them at this public reporting boundary.
    stage = "allocation"
    try:
        n = sum(study.COUNTS.values())
        review.require(
            isinstance(plan, list) and len(plan) == n * len(study.SYSTEMS) * len(study.ARMS),
            "Incomplete allocation",
        )
        if synthetic:
            ids = {row["id"] for row in plan}
            review.require(len(ids) == n and all(map(review.text, ids)), "Invalid item set")
        else:
            ids = study.item_ids(study.read(study.PUBLIC))
        mapping = review.registry(plan, ids)
        stage = "receipts, reviews, adjudication or audits"
        return review.merge(mapping, receipts, first, second, audits, third)
    except (KeyError, TypeError, ValueError, AttributeError, OSError, OverflowError):
        raise ValueError(f"Invalid or incomplete {stage}") from None


def _coverage(receipts, merged, report):
    counts = Counter(r["receipt_status"] for r in receipts)
    return {
        "scheduled": len(receipts),
        **{status: counts[status] for status in review.STATUSES},
        "excluded_from_review": report["missing"],
        "abstain": sum(
            r["answer"] is not None and r["answer"]["status"] == "abstain" for r in merged
        ),
        "noncompliant": sum(not r["compliant"] for r in merged),
        "edited_runs": sum(r["edits"] > 0 for r in merged),
    }


def _agreement(first, second, merged, report):
    left = {r["run"]: review._votes(r) for r in first["rows"]}
    right = {r["run"]: review._votes(r) for r in second["rows"]}
    # Use the *merged* votes. A third reviewer also fills consensus fields,
    # but the agreed values of those fields must never be overwritten.
    disputed = [
        (left[r["run"]], right[r["run"]], review._votes(r))
        for r in merged
        if r["run"] in report["disagreements"]
    ]

    def counts(field, original, votes):
        single = field != "all_fields"
        return {
            "field": field,
            "agree": original["agree"],
            "n": original["n"],
            "rate": original["rate"],
            "disagree": len(votes),
            "changed_from_first": sum(c != a for a, b, c in votes),
            "changed_from_second": sum(c != b for a, b, c in votes),
            "disputed_true": sum(c is True for a, b, c in votes) if single else None,
            "disputed_false": sum(c is False for a, b, c in votes) if single else None,
        }

    for i, key in enumerate(review.FIELDS):
        votes = [(a[i], b[i], c[i]) for a, b, c in disputed if a[i] != b[i]]
        yield counts(key, report["by_field"][key], votes)
    yield counts("all_fields", report["all_fields"], disputed)


def _guesses(plan, first, second, third):
    arms = {r["run"]: r["arm"] for r in plan}
    for role, form in (("first", first), ("second", second), ("third", third)):
        rows = [] if form is None else [r for r in form["rows"] if r["status"] != "missing"]
        counts = Counter(r["guess"] for r in rows)
        valid = len(rows) - counts[None]
        hits = sum(r["guess"] == arms[r["run"]] for r in rows)
        yield {
            "reviewer": role,
            "n": len(rows),
            **{arm: counts[arm] for arm in study.ARMS},
            "null": counts[None],
            "valid": valid,
            "hits": hits,
            "hit_rate": hits / valid if valid else None,
        }


def _csv(rows, synthetic):
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=["synthetic", *rows[0]], lineterminator="\n")
    writer.writeheader()
    writer.writerows({"synthetic": int(synthetic), **row} for row in rows)
    return stream.getvalue()


def _table(header, rows):
    def line(values):
        return "| " + " | ".join("—" if x is None else str(x) for x in values) + " |"

    return "\n".join([line(header), line(["---"] * len(header)), *(line(r) for r in rows)])


def _rate(value):
    return f"{value:.2%}" if value is not None else None


def _markdown(coverage, agreement, guesses, synthetic):
    c = coverage
    parts = [
        "# 盲审一致率、裁决与分组猜测",
        SYNTHETIC if synthetic else "",
        (
            f"排定 {c['scheduled']:,} 个会话，两位评审可评 {c['submitted']:,} 行，"
            f"其中主动弃答 {c['abstain']} 行。共有 {agreement[-1]['disagree']} 行"
            "在至少一项判定上存在分歧。"
        ),
        "## 收件与分母",
        (
            f"缺交 {c['missing']} 行，超时 {c['timeout']} 行，格式无效 {c['invalid']} 行，"
            f"故障 {c['error']} 行。合计 {c['excluded_from_review']} 行无可评答卷，"
            "留在首次通过率分母内，排除在一致率和分组猜测之外。主动弃答仍须盲评。"
        ),
        "## 两位评审的原始一致率（裁决前）",
        _table(
            (
                "判定",
                "一致",
                "可评",
                "一致率",
                "争议",
                "较第一位改变",
                "较第二位改变",
                "裁为真",
                "裁为假",
            ),
            (
                (
                    FIELDS[r["field"]],
                    r["agree"],
                    r["n"],
                    _rate(r["rate"]),
                    r["disagree"],
                    r["changed_from_first"],
                    r["changed_from_second"],
                    r["disputed_true"],
                    r["disputed_false"],
                )
                for r in agreement
            ),
        ),
        (
            "整行一致要求五项布尔判定全部相同。第三位只裁决争议字段，原已一致的字段保留原判。"
            "改变数按最终判定与各自原判比较。同一行多项有争议时，最终结果可能与两位各有不同，"
            "整行改变数不可相加。裁为真、假只计有争议的单项，后两项判真表示发现问题。"
        ),
        "## 揭盲后核对分组猜测",
        _table(
            ("评审", "可猜", "A", "B", "C", "未猜", "有效", "命中", "命中率"),
            (
                (
                    ROLES[r["reviewer"]],
                    r["n"],
                    r["A"],
                    r["B"],
                    r["C"],
                    r["null"],
                    r["valid"],
                    r["hits"],
                    _rate(r["hit_rate"]),
                )
                for r in guesses
            ),
        ),
        (
            "评审可在判定后自愿猜测。未猜（null）不计入命中率分母，"
            "命中率为猜中实际组别数除以有效猜测数。无争议时无需第三位。"
            "分母为零或不适用的格子用 — 表示。"
        ),
        "## 偏离与盲法局限",
        (
            f"复算记录中不合规 {c['noncompliant']} 行，评分方改动过 {c['edited_runs']} 行，"
            "两项可能重叠。若出现泄露、人员重叠、摘录与原件冲突或复算失败等情况，"
            "应对照独立偏离日志逐项披露。本表不据此剔除记录。"
        ),
        (
            "匿名摘录仍可能保留方法线索，代号不同无法证明人员独立。自愿猜测可能有选择性，"
            "第三位只看争议行。命中率仅供描述，无法据此确认或排除泄露，也不能推断方法优劣。"
        ),
        (
            "下载 [收件汇总](review-coverage.csv)、[原始一致与裁决](review-agreement.csv) 和"
            " [分组猜测](review-guesses.csv)。\n"
        ),
    ]
    return "\n\n".join(filter(None, parts))


def render(plan, receipts, first, second, audits, third=None, *, synthetic=False) -> dict[str, str]:
    """Revalidate a complete allocation and the original merge inputs, then return UTF-8 text."""
    review.require(type(synthetic) is bool, "Expected a boolean synthetic flag")
    merged, report = _merge(plan, receipts, first, second, audits, third, synthetic)
    coverage = _coverage(receipts, merged, report)
    agreement = list(_agreement(first, second, merged, report))
    guesses = list(_guesses(plan, first, second, third))
    return {
        "review.md": _markdown(coverage, agreement, guesses, synthetic),
        "review-coverage.csv": _csv([coverage], synthetic),
        "review-agreement.csv": _csv(agreement, synthetic),
        "review-guesses.csv": _csv(guesses, synthetic),
    }
