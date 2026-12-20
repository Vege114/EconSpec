"""Describe post-unblinding technical checks for the locked EconSpec v2 trial.

Read two verified files. Print Markdown, or inert, fixed-field CSV with --rows.
No submitted source, archive member or external software is ever run or imported.
"""

import argparse
import ast
import csv
import hashlib
import io
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

BUNDLE = "c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959"
SESSIONS = "d10b06526609b0f5030d95e3dcd26a413fbe45f4dd57afe23159d512e1c02937"
IMPORT = re.compile(r"(?m)^[ \t]*(?:from|import)[ \t]+econspec\b")
# Order follows trial_reproduction._attempt and trial_submission.parse_replay_output.
# This is the set of observed errors among accepted solved answers to complete tasks.
STAGES = {
    "worker_error": "sandbox",
    "invalid_json": "output",
    "missing_engine_record": "output",
    "eligibility_mismatch": "output",
    "replay_value_mismatch": "output",
    "replay_claim_mismatch": "output",
    "disallowed_record_tool": "record",
    "record_fields": "record",
    "unsupported_proof": "kernel",
    "automatic_pass": "complete",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pinned(path, expected):
    data = path.read_bytes()
    require(sha(data) == expected, f"Digest mismatch for {path.name}")
    return data


def checked_index(rows):
    result = {row["run"]: row for row in rows}
    require(len(result) == len(rows) == 2160, "Unexpected run count or duplicate identifier")
    return result


# Error strings are hashed as JSON strings by trial_review.digest, including quotes.
ERRORS = {sha(json.dumps(k).encode()): k for k in STAGES if k != "automatic_pass"}
ERRORS[None] = "automatic_pass"


def observed_stop(log, program):
    attempts = log["attempts"]
    require([a["index"] for a in attempts] == [1, 2, 3], "Incomplete attempt sequence")
    require(
        {a["program_sha256"] for a in attempts} == {log["program_sha256"]} == {sha(program.encode())},
        "Program digest mismatch",
    )
    observed = {(a["stage"], a.get("error_sha256"), a["stdout_sha256"]) for a in attempts}
    require(len(observed) == 1, "Different stages, errors or stdout across attempts")
    stage, code, _ = observed.pop()
    require(code == log["failure_reason_sha256"] and code in ERRORS, "Unknown failure")
    stop = ERRORS[code]
    require(stage == STAGES[stop], "Unexpected stage")
    require((stop == "automatic_pass") == (log["status"] == "automatic_pass"), "Wrong status")
    for field in ("outputs_replayed", "proved"):
        require(log["automatic"][field] == all(a[field] for a in attempts), "Inconsistent flags")
    return stop


def string(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def resolve_name(tree, expr):
    """Follow a direct name to its last preceding simple assignment in source order."""
    if not isinstance(expr, ast.Name):
        return expr
    assignments = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and node.lineno <= expr.lineno
        and any(isinstance(t, ast.Name) and t.id == expr.id for t in node.targets)
    ]
    require(assignments, "Unresolved name")
    return max(assignments, key=lambda node: node.lineno).value


def key_values(node):
    require(isinstance(node, ast.Dict), "Expected a literal dictionary")
    keys = list(map(string, node.keys))
    require(None not in keys and len(keys) == len(set(keys)), "Ambiguous keys")
    return dict(zip(keys, node.values, strict=True))


def record_shape(tree):
    """Classify the syntax of print(json.dumps(...)) for missing_engine_record only."""
    calls = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"
    ]
    require(len(calls) == 1 and len(calls[0].args) == 1, "Expected one print argument")
    dump = calls[0].args[0]
    require(
        isinstance(dump, ast.Call) and isinstance(dump.func, ast.Attribute)
        and dump.func.attr == "dumps" and isinstance(dump.func.value, ast.Name)
        and dump.func.value.id == "json" and len(dump.args) == 1,
        "Unexpected serialization",
    )
    envelope = key_values(resolve_name(tree, dump.args[0]))
    require({"values", "claims"} <= envelope.keys(), "Unexpected outer dictionary")
    if "record" not in envelope:
        return "absent"
    expr = envelope["record"]
    node = resolve_name(tree, expr)
    if isinstance(node, (ast.List, ast.ListComp)):
        return "list"
    if isinstance(node, ast.DictComp):
        return "mapping"
    fields = key_values(node)
    if not fields and isinstance(expr, ast.Name):
        require(
            any(
                isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store)
                and isinstance(n.value, ast.Name) and n.value.id == expr.id
                and node.lineno < n.lineno < expr.lineno
                for n in ast.walk(tree)
            ),
            "Missing indexed assignment",
        )
        return "mapping"
    if set(fields) in ({"base", "alt"}, {"base", "alternative"}, {"baseline", "alternative"}):
        return "mapping"
    require(
        set(fields) == {"tool", "arguments", "result"}
        and string(fields["tool"]) == "lean" and string(fields["result"]) is not None,
        "Unexpected record structure",
    )
    return "lean_text_result"


def tool_label(tree):
    """Report only fixed labels from programs stopped at disallowed_record_tool."""
    labels = [
        string(value) for n in ast.walk(tree) if isinstance(n, ast.Dict)
        for key, value in zip(n.keys, n.values, strict=True)
        if string(key) == "tool" and string(value) is not None
    ]
    require(len(labels) == 1, "Ambiguous literal tool label")
    return labels[0] if labels[0] in {"python", "offline_python", "lean"} else "other"


def reported_calls(audit):
    """Use only the call-count object in the technical audit's tools_budget text."""
    trace = json.loads(audit["evidence"].split(" | ", 2)[2])["trace"]
    count = re.findall(r"本地(\d+)/32", trace["tools_budget"])
    items = re.findall(r"调用(\{[^{}]+\})", trace["tools_budget"])
    require(len(count) == len(items) == 1, "Unknown call-count layout")
    tools = json.loads(items[0])
    require(
        set(tools) == {"manual", "python", "lean"}
        and all(type(n) is int and n >= 0 for n in tools.values())
        and sum(tools.values()) == int(count[0]) <= 32,
        "Inconsistent tool counts",
    )
    return {key + "_calls": tools[key] for key in ("manual", "python", "lean")}


def read_rows(bundle, directory):
    data = pinned(directory / "sessions.csv", SESSIONS).decode("utf-8")
    sessions = checked_index(list(csv.DictReader(io.StringIO(data, newline=""))))
    with zipfile.ZipFile(io.BytesIO(pinned(bundle, BUNDLE))) as z:
        deliveries = json.loads(z.read("deliveries.json"))
        logs = checked_index(json.loads(z.read("replays.json"))["rows"])
        audits = checked_index(json.loads(z.read("audits.json")))
        eligible = json.loads(z.read("eligible.json"))
        questions = {r["id"] for r in sessions.values() if r["stratum"] == "complete"}
        require(len(questions) == 240, "Incomplete question coverage")
        for item in questions:
            question = json.loads(z.read(f"opening/questions/{item}.json"))
            require(
                question["id"] == item
                and all(any(k.startswith(p) for k in question["fields"]) for p in ("base_", "alt_")),
                "Unexpected scenario fields",
            )
    require(sessions.keys() == logs.keys() == deliveries.keys() == audits.keys(), "Run mismatch")
    rows = []
    for run, session in sessions.items():
        log, audit = logs[run], audits[run]
        require(
            session["arm"] == log["arm"] and session["receipt"] == log["receipt_status"]
            and session["action"] == (log["answer_status"] or "missing")
            and log["eligible"] == eligible[session["id"]] == audit["eligible"],
            "Inconsistent session",
        )
        for field in ("compliant", "independent", "edits", "eligible", "reproduced", "proved"):
            require(int(session[field]) == audit[field], "CSV and audit differ")
        if session["stratum"] != "complete":
            continue
        delivery = deliveries[run]
        row = {k: session[k] for k in ("run", "id", "system", "arm", "family_no", "receipt", "action")}
        row.update(
            missing_materials=0, stage="", stop="", explicit_import="", record_shape="", tool_label="",
            manual_calls="", python_calls="", lean_calls="",
            values_match="", compliant=int(audit["compliant"]), eligible=int(audit["eligible"]),
            outputs_replayed=int(log["automatic"]["outputs_replayed"]),
            technical_veto=0, reproduced=int(audit["reproduced"]), proved=int(audit["proved"]),
            first_failed_check=session["first_failed_check"], passed=int(session["passed"]),
        )
        if delivery["error"] == "missing_program_or_steps":
            answer = json.loads(delivery["raw_submission"])
            require(
                row["receipt"] == "invalid" and answer["status"] == "solved"
                and answer["program"] == answer["replay_instructions"] == "",
                "Unexpected malformed receipt",
            )
            row["missing_materials"] = 1
        if session["action"] == "solved":
            raw = delivery["raw_submission"]
            require(sha(raw.encode()) == log["submission_sha256"], "Submission digest mismatch")
            answer = json.loads(raw)
            require(answer["id"] == session["id"] and answer["status"] == "solved", "Wrong answer")
            program = answer["program"]
            stop = observed_stop(log, program)
            row.update(reported_calls(audit))
            row.update(
                stage=STAGES[stop], stop=stop, explicit_import=int(bool(IMPORT.search(program))),
                values_match=int(session["mismatched_values"] == "0"),
                technical_veto=int(row["outputs_replayed"] and not log["finding"]["outputs_supported"]),
            )
            require(row["outputs_replayed"] - row["technical_veto"] == row["reproduced"], "Veto mismatch")
            if stop == "missing_engine_record":
                row["record_shape"] = record_shape(ast.parse(program))
            elif stop == "disallowed_record_tool":
                row["tool_label"] = tool_label(ast.parse(program))
        else:
            require(log["attempts"] == [], "Unexpected execution")
        rows.append(row)
    require(len(rows) == 1440, "Unexpected denominator")
    return sorted(rows, key=lambda r: (r["id"], r["system"], r["arm"]))


def table(header, body):
    print("| " + " | ".join(header) + " |")
    print("| " + " | ".join(["---"] + ["---:"] * (len(header) - 1)) + " |")
    for values in body:
        print("| " + " | ".join(map(str, values)) + " |")
    print()


def summary(rows):
    groups = {g: [r for r in rows if r["arm"] == g] for g in "ABC"}
    solved = {g: [r for r in values if r["action"] == "solved"] for g, values in groups.items()}
    print("# 完整题的技术复算记录\n")
    print("揭盲后描述。计数单位为会话，每组 480 份。已解指首次收件有效且标为 `solved`。\n")
    print("## 从收件到技术审查\n")
    print("自动复现核对程序输出与首交的一致性，B、C 还须回代一份引擎记录。"
          "技术审查另核对输出来源。参考数值、合规与首次通过按原表分别列计。\n")
    table(
        ["组别", "已解", "参考数值全符", "合规", "自动复现", "技术否决", "审计复现", "首次通过"],
        [[g, len(sub)] + [
            sum(r[key] for r in sub) for key in (
                "values_match", "compliant", "outputs_replayed", "technical_veto", "reproduced", "passed"
            )
        ] for g, sub in solved.items()],
    )
    print("## 已解首件的三次机器复验\n")
    print("每份首件三次的停止阶段、错误码摘要和标准输出摘要均一致。下列各行互斥。"
          "证明环节的失败可以与数值自动复现并存。\n")
    columns = [(g, s) for g in "ABC" for s in ("S1", "S2")]
    counters = [Counter(r["stop"] for r in solved[g] if r["system"] == s) for g, s in columns]
    table(
        ["阶段与结果"] + [g + " " + s for g, s in columns] + list("ABC"),
        [[f"`{stage}` · `{code}`"] + [c[code] for c in counters] + [
            sum(r["stop"] == code for r in solved[g]) for g in "ABC"
        ] for code, stage in STAGES.items()],
    )
    print("## 首交程序中的引擎使用线索\n")
    print("“导入”指程序中出现显式导入语句。查手册和 Lean 预检均取自技术审查所记调用次数，"
          "每个会话至少调用一次即计入。末列统计原文标已解、程序与复算步骤均为空的无效交付，"
          "这些交付未纳入已解数。\n")
    body = []
    for g, s in columns[2:]:
        sub = [r for r in solved[g] if r["system"] == s]
        bad = [r for r in sub if r["stop"] == "disallowed_record_tool"]
        body.append([
            g + " " + s, len(sub), sum(r["manual_calls"] > 0 for r in sub),
            sum(r["lean_calls"] > 0 for r in sub), sum(r["explicit_import"] for r in sub), len(bad),
            sum(r["explicit_import"] for r in bad),
            sum(r["missing_materials"] for r in groups[g] if r["system"] == s),
        ])
    table(["组别与系统", "已解", "查手册", "Lean 预检", "导入", "工具名不合", "其中导入", "程序与步骤均空"], body)
    print("## 记录结构检查未过的首件\n")
    print("仅考察 `missing_engine_record`。记录结构取自首交程序的静态语法。"
          "第二张表的末列直接读取已核验的 `first_failed_check=replay`。\n")
    body = []
    for g in "BC":
        sub = [r for r in solved[g] if r["record_shape"]]
        counts = Counter((r["explicit_import"], r["record_shape"]) for r in sub)
        body.append([
            g, len(sub), counts[1, "list"], counts[1, "mapping"], counts[0, "list"],
            sum(r["record_shape"] == "absent" for r in sub), counts[0, "lean_text_result"],
        ])
    table(["组别", "总数", "导入且列表", "导入且映射", "无导入列表", "无记录键", "Lean 字符串结果"], body)
    body = []
    for g in "BC":
        sub = [r for r in solved[g] if r["explicit_import"] and r["record_shape"] in ("list", "mapping")]
        body.append([g, len(sub), sum(r["values_match"] for r in sub),
                     sum(r["compliant"] for r in sub), sum(r["first_failed_check"] == "replay" for r in sub)])
    table(["导入且为列表或映射", "总数", "参考数值全符", "合规", "首项未过为复算"], body)
    print("## 已通过前序检查而停在复算的首件\n")
    print("前序检查含收件、作答状态、经济设定、程序合规与评分方改动、参考数值。"
          "下表沿用已发布的检查顺序，计数与上表有重叠。\n")
    body = []
    for g in "ABC":
        sub = [r for r in solved[g] if r["first_failed_check"] == "replay"]
        counts = Counter(r["record_shape"] or r["stop"] for r in sub)
        body.append([g, len(sub)] + [
            counts[key] for key in ("list", "mapping", "absent", "record_fields", "worker_error",
                                     "replay_claim_mismatch", "automatic_pass")
        ])
    table(["组别", "总数", "列表", "映射", "无记录键", "记录字段", "运行错误", "断言复述冲突", "自动过后否决"], body)
    target = [r for r in groups["C"] if r["eligible"]]
    print("## 适用证书的 C 组会话\n")
    table(
        ["会话范围", "数量", "已解", "到达证书检查", "证明通过", "审计复现"],
        [[label, len(sub), sum(r["action"] == "solved" for r in sub),
          sum(r["stage"] in ("kernel", "complete") for r in sub),
          sum(r["proved"] for r in sub), sum(r["reproduced"] for r in sub)]
         for label, sub in [
             ("题族 " + f, [r for r in target if r["family_no"] == f])
             for f in sorted({r["family_no"] for r in target}, key=int)
         ] + [("合计", target)]],
    )
    print("证书检查包含模板和前提核对。到达此步不能单凭阶段名认定内核已经运行。"
          "本表按会话计数，一份首交的三次复验只计一次。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="Published replication.zip")
    parser.add_argument("directory", type=Path, help="Verified exhibit directory with sessions.csv")
    parser.add_argument("--rows", action="store_true", help="Emit complete-task rows as CSV")
    args = parser.parse_args()
    rows = read_rows(args.bundle, args.directory)
    if args.rows:
        output = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
        output.writeheader()
        output.writerows(rows)
    else:
        summary(rows)


if __name__ == "__main__":
    # Keep the published Markdown and CSV byte-identical in redirected output.
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    main()
