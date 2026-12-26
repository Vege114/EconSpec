"""Generate and check the sealed 25-problem head-to-head, without any model access."""

import json
import math
import re
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.compact_design import digest
from tools.compact_summary import need
from tools.protocol_v2 import ABSOLUTE, RELATIVE, SYSTEMS

ROOT = Path(__file__).resolve().parents[1] / "docs/evidence/fresh25"
TOPICS = ("households", "markets", "industry", "dynamic", "public")
ARMS = ("A", "B")
PREFIXES = ("base_", "alt_")
FIELDS = {"title", "prompt", "fields", "claims", "truth", "values", "criteria", "reasoning"}
FOOTER = (
    "\n按 fields 中的字段名返回两档各四个数值。base_ 对应基准，alt_ 对应另一情景。"
    "比较时保留计算精度，按 claims 的顺序逐条判断。"
)


def text(value):
    return isinstance(value, str) and value.strip()


def check_solution(names, answer):
    values = answer["values"]
    need(isinstance(values, dict) and set(names) == values.keys(), "Wrong numerical fields")
    need(all(type(v) in (int, float) and math.isfinite(v) for v in values.values()), "Not finite")
    truth = answer["truth"]
    need(
        type(truth) is list
        and len(truth) == 2
        and all(type(v) is bool for v in truth)
        and sum(truth) == 1,
        "Expected one true and one false proposition",
    )


def compare(names, item, replica):
    for candidate in [item, replica]:
        check_solution(names, candidate)
    need(item["truth"] == replica["truth"], "Independent judgments disagree")
    for k in names:
        need(
            math.isclose(
                item["values"][k], replica["values"][k], abs_tol=ABSOLUTE, rel_tol=RELATIVE
            ),
            "Independent solutions disagree on " + k,
        )


def names_for(item):
    names = item["fields"]
    need(
        type(names) is list
        and len(set(names)) == len(names) == 4
        and all(re.fullmatch("[a-zA-Z][a-zA-Z_0-9]*", name) for name in names),
        "Invalid fields",
    )
    return [prefix + name for prefix in PREFIXES for name in names]


def question(item, uid):
    need(
        set(item) == FIELDS and all(text(item[k]) for k in ["title", "prompt", "reasoning"]),
        "Incomplete problem",
    )
    for k, n in (("claims", 2), ("criteria", 3)):
        entries = item[k]
        need(
            type(entries) is list
            and len(set(entries)) == len(entries) == n
            and all(map(text, entries)),
            "Invalid " + k,
        )
    names = names_for(item)
    check_solution(names, item)
    return {"id": uid, "prompt": item["prompt"] + FOOTER, "fields": names, "claims": item["claims"]}


def allocate(ids, seed):
    """Complement first-arm order across systems, then shuffle the 50 paired blocks."""
    need(len(set(ids)) == len(ids) == 25 and re.fullmatch("[0-9a-f]{64}", seed), "Bad draw")
    ordered = sorted(ids, key=lambda uid: digest([seed, "item", uid]))
    blocks = {}
    for index, uid in enumerate(ordered):
        for j, system in enumerate(SYSTEMS):
            order = ARMS if (index + j) % 2 == 0 else ARMS[::-1]
            blocks[digest([seed, "block", uid, system])] = [
                {
                    "phase": "holdout",
                    "id": uid,
                    "system": system,
                    "arm": arm,
                    "run": digest([seed, "session", uid, system, arm]),
                }
                for arm in order
            ]
    rows = [row for label in sorted(blocks) for row in blocks[label]]
    need(len(rows) == len({row["run"] for row in rows}) == 100, "Allocation collision")
    return rows


def make_plan(items, replicas, seed):
    """Require independent solutions on *every* item before assigning any participant."""
    questions, key = {}, {}
    need(set(items) == set(replicas) == set(TOPICS), "Missing topic")
    for i, topic in enumerate(TOPICS):
        need(len(items[topic]) == len(replicas[topic]) == 5, "Incomplete topic")
        need(sum(item["truth"][0] for item in items[topic]) in (2, 3), "Claim order imbalance")
        for j, (item, other) in enumerate(zip(items[topic], replicas[topic], strict=True)):
            uid = "H" + digest([seed, "name", topic, j])[:16]
            q = question(item, uid)
            compare(q["fields"], item, other)
            questions[uid] = q
            key[uid] = {
                "id": uid,
                "status": "solved",
                "stratum": "complete",
                "eligible": False,
                "family": f"f{i * 5 + j + 1:02d}",
                "domain": topic,
                "title": item["title"],
                "assumptions": item["criteria"],
                "claims": item["truth"],
                "values": item["values"],
                "reasoning": item["reasoning"],
            }
    need(len({q["prompt"] for q in questions.values()}) == 25, "Repeated prompt")
    return {"questions": questions, "key": key, "schedule": allocate(list(questions), seed)}


def manifest(plan):
    return {
        "items": 25,
        "sessions": 100,
        "strata": {"complete": 25},
        "eligible_items": 0,
        "ids_sha256": digest(sorted(plan["questions"])),
        **{k + "_sha256": digest(plan[k]) for k in ("questions", "key", "schedule")},
    }


def read(name, folder=ROOT):
    return json.loads((folder / (name + ".json")).read_bytes())


def build(folder=ROOT):
    """Open the committed data. No question, solver, or participant code is executed."""
    registration = read("registration", folder)
    plan = {k: read(k, folder) for k in ("questions", "key", "schedule")}
    seed = read("seed", folder)
    need(digest(seed) == registration["seed_sha256"], "Wrong seed")
    need(manifest(plan) == registration["meta"]["holdout"], "Wrong opening")
    need(plan["schedule"] == allocate(list(plan["questions"]), seed), "Wrong allocation")
    return plan


if __name__ == "__main__":
    print(json.dumps(manifest(build()), indent=2))
