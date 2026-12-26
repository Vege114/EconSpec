"""从公开记录复算新题盲测。只核对重放记录和评审票，不执行答卷程序。"""

import csv
import hashlib
import json
import math
import statistics
from collections import Counter
from itertools import product
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"重复键或运行编号 {key}")
        result[key] = value
    return result


def digest(value):
    data = json.dumps(
        value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def economic(review):
    votes = [opinion["bits"] for opinion in review["opinions"]]
    require(
        len(votes) in (2, 3) and all(len(bits) == 5 and set(bits) <= {"0", "1"} for bits in votes),
        f"{review['run']} 经济评审票缺失或格式错误",
    )
    a, b = votes[:2]
    require(a == b or len(votes) == 3, f"{review['run']} 缺少裁决票")
    # 只在首两票有分歧的位上采用第三票。
    final = "".join(x if x == y else votes[2][i] for i, (x, y) in enumerate(zip(a, b)))
    return final == "11100"


def first_stop(answer, review, key):
    if answer["receipt"] != "submitted":
        return "receipt"
    if answer["action"] != "solved":
        return "action"
    values, target = answer["values"], key["values"]
    if values.keys() != target.keys() or not all(
        type(x) in (int, float)
        and math.isfinite(x)
        and math.isclose(x, target[k], abs_tol=1e-9, rel_tol=1e-8)
        for k, x in values.items()
    ):
        return "numbers"
    # 两组均按三次公开重放判定。B 的重放判定还涵盖模型记录和取值路径。
    repeats = answer["repeats"]
    if len(repeats) != 3 or not all(r["replayed"] is True for r in repeats):
        return "replay"
    if not repeats[0]["source"] or len({r["source"] for r in repeats}) != 1:
        return "replay"
    if (review["technical"] or {}).get("source") != "ok":
        return "source"
    if not economic(review):
        return "economic"
    return "passed"


def summarize(scores, ids, systems):
    # 每个 d 是同一题两系统 B−A 之和，即题差的两倍。全程用整数比较尾部。
    cells = Counter()
    doubled = {}
    for q in ids:
        doubled[q] = 0
        for s in systems:
            a, b = scores[q, s, "A"], scores[q, s, "B"]
            cells[a, b] += 1
            doubled[q] += b - a

    n = len(ids)
    total = sum(doubled.values())
    delta = total / (2 * n)
    se = statistics.stdev(doubled.values()) / (2 * math.sqrt(n))
    margin = 2.06389856 * se
    omit = {q: (total - d) / (2 * (n - 1)) for q, d in doubled.items()}

    # 每题独立选一个正负号。同一总和的组合合并计数，零题差也保留两种选择。
    ways = Counter({0: 1})
    for d in doubled.values():
        new = Counter()
        for t, count in ways.items():
            new[t + d] += count
            new[t - d] += count
        ways = new
    tail = sum(count for t, count in ways.items() if abs(t) >= abs(total))
    require(sum(ways.values()) == 2**n, "符号组合数不符")
    return {
        "pairs": 2 * n,
        "cells": {
            "B_only": cells[0, 1],
            "A_only": cells[1, 0],
            "both_pass": cells[1, 1],
            "both_fail": cells[0, 0],
        },
        "B_minus_A": delta,
        "se": se,
        "ci95": [delta - margin, delta + margin],
        "leave_one_out": omit,
        "leave_one_out_range": [min(omit.values()), max(omit.values())],
        "sign_flip_tail": tail,
        "sign_flip_total": 2**n,
        "sign_flip_p": tail / 2**n,
    }


def check(folder: Path):
    folder = Path(folder)

    def read(name):
        return json.loads(
            (folder / f"{name}.json").read_text(encoding="utf-8"), object_pairs_hook=unique
        )

    reg = read("registration")
    meta = reg["meta"]["holdout"]
    require(reg["phase"] == "holdout" and reg["repetitions"] == 3, "阶段或重放次数不符")
    questions, keys, schedule = read("questions"), read("key"), read("schedule")
    for name, obj in (("questions", questions), ("key", keys), ("schedule", schedule)):
        require(digest(obj) == meta[name + "_sha256"], f"{name} 与预注册摘要不符")
    require(reg["schedule"] == meta["schedule_sha256"], "预注册的两处排程摘要不符")

    ids, systems = sorted(questions), sorted(reg["models"])
    require(len(ids) == meta["items"] == 25 and questions.keys() == keys.keys(), "题号不符")
    require(
        systems == ["S1", "S2"] and len(schedule) == meta["sessions"] == 100, "系统或会话数不符"
    )
    for q in ids:
        item, key = questions[q], keys[q]
        require(
            item["id"] == key["id"] == q
            and key["status"] == "solved"
            and len(item["fields"]) == len(key["values"]) == 8
            and set(item["fields"]) == set(key["values"])
            and len(item["claims"]) == len(key["claims"]) == 2
            and all(type(x) is bool for x in key["claims"]),
            f"{q} 题面与评分键不符",
        )

    runs = unique((r["run"], r) for r in schedule)
    answers = unique((r["run"], r) for r in read("holdout"))
    reviews = unique((r["run"], r) for r in read("reviews"))
    require(runs.keys() == answers.keys() == reviews.keys(), "排程、答卷和评审的运行编号不符")
    scores, strict_counts, expected = {}, Counter(), {}
    for run, row in runs.items():
        q, s, arm = row["id"], row["system"], row["arm"]
        require(row["phase"] == "holdout", f"{run} 阶段不符")
        answer = answers[run]
        stop = first_stop(answer, reviews[run], keys[q])
        passed = int(stop == "passed")
        claims = answer["claims"]
        strict = int(
            passed and len(claims) == 2 and all(x is y for x, y in zip(claims, keys[q]["claims"]))
        )
        scores[q, s, arm] = passed
        strict_counts[arm] += strict
        expected[run] = {
            "id": q,
            "system": s,
            "arm": arm,
            "passed": str(passed),
            "first_stop": stop,
            "strict": str(strict),
        }
    require(set(scores) == set(product(ids, systems, "AB")), "同题同系统配对不全")

    # 先独立算出全部判定，再按运行编号对照公开表。汇总不读取表中结果。
    with (folder / "sessions.csv").open(encoding="utf-8-sig", newline="") as f:
        table = csv.DictReader(f)
        fields = table.fieldnames or []
        require(len(set(fields)) == len(fields) and "run" in fields, "会话表列名异常")
        published = unique((r["run"], r) for r in table)
    require(published.keys() == runs.keys(), "会话表运行编号不符")
    for run, result in expected.items():
        for field, value in result.items():
            got = published[run].get(field)
            require(got == value, f"{run} {field} 复算为 {value}，表中为 {got}")

    return {
        "sessions_checked": len(runs),
        "passed": {a: sum(v for (_, _, arm), v in scores.items() if arm == a) for a in "AB"},
        "strict": dict(strict_counts),
        **summarize(scores, ids, systems),
    }


if __name__ == "__main__":
    print(json.dumps(check(Path(__file__).resolve().parents[1]), ensure_ascii=False, indent=2))
