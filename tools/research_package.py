"""Build and reproduce an offline study with a separately installed EconSpec.

Run this trusted file outside the study directory. The sole executable operation
selected here is EconSpec's built-in model experiment, never a package-supplied
command, module, file name, URL or replay tool.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import stat
import sys
from decimal import Decimal, InvalidOperation
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

import econspec
from econspec.jsonio import encode_json
from econspec.model import SpecError, fields, rational

FORMAT = "econspec.study.v1"
LOGS = ("interventions", "extra_programming", "limitations")
_SLUG = r"[a-z][a-z0-9_-]{0,47}"
_FIXED = {"study.json", "results.json", "claims.csv", "index.html", "manifest.json"}
_DIRS = {"models", "records"}
_CANDIDATE_KINDS = {"economy.system", "dynamic.system"}
_DIRECT_KINDS = {"exchange.cobb_douglas", "static.competitive"}
_LABELS = {
    "first_order_candidate": "仅一阶候选",
    "numerically_verified": "数值核验通过",
    "profitable_deviation": "存在获利偏离",
    "multiple_candidates": "多组候选，未选解",
    "failed": "求解或核验失败",
    "supported": "数值支持",
    "refuted": "数值反驳",
    "candidate_supported": "候选值支持",
    "candidate_refuted": "候选值反驳",
    "undetermined": "未判定",
    "confirmed": "已确认",
    "pending": "待确认",
    "declined": "未接受",
    "sufficient_if_exact": "精确满足条件时充分",
    "unresolved": "最优性未判定",
}


def _require(ok, path, message):
    if not ok:
        raise SpecError("invalid_study", str(path), message)


def _text(value, path):
    _require(isinstance(value, str) and value.strip(), path, "Provide nonempty text.")
    _require(
        all(ch.isprintable() or ch.isspace() for ch in value),
        path,
        "Remove control or non-printing characters.",
    )
    return value


def _list(value, path, *, allow_empty=False):
    _require(isinstance(value, list) and (allow_empty or value), path, "Expected a list.")
    return value


def _ident(value, path):
    _require(
        isinstance(value, str)
        and re.fullmatch(_SLUG, value)
        and not re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", value),
        path,
        "Use a portable identifier of up to 48 lower-case ASCII letters, digits, _ or -.",
    )


def _items(study, key, required):
    indexed = {}
    for i, row in enumerate(_list(study[key], key)):
        path = f"{key}[{i}]"
        fields(row, path, ("id", *required))
        _ident(row["id"], path + ".id")
        _require(row["id"] not in indexed, path, "Repeated id.")
        indexed[row["id"]] = row
    return indexed


def _refs(keys, known, path):
    seen = set()
    for key in _list(keys, path):
        _require(
            isinstance(key, str) and key in known and key not in seen,
            path,
            "Unknown or repeated id.",
        )
        seen.add(key)


def _operand(value, scenarios, label):
    if isinstance(value, dict) and "value" in value:
        fields(value, label, ("value",))
        rational(value["value"], label + ".value", digits=400)
        return None
    fields(value, label, ("scenario", "path"))
    name = _text(value["scenario"], label + ".scenario")
    _require(name in scenarios, label, "Unknown scenario.")
    for part in _list(value["path"], label + ".path"):
        if type(part) is int:
            _require(part >= 0, label, "Array indices must be non-negative.")
        else:
            _text(part, label + ".path")
    return name


def _validate(study):
    fields(
        study,
        "study",
        (
            "title",
            "question",
            "roles",
            "sources",
            "assumptions",
            "confirmations",
            *LOGS,
            "scenarios",
            "claims",
        ),
    )
    for key in ("title", "question"):
        _text(study[key], key)
    roles = study["roles"]
    _require(isinstance(roles, dict) and roles, "roles", "Identify each role and actor.")
    for role, actor in roles.items():
        _text(role, "roles")
        _text(actor, "roles." + role)
    for key in LOGS:
        for note in _list(study[key], key, allow_empty=True):
            _text(note, key)
    sources = _items(study, "sources", ("citation", "text"))
    for row in sources.values():
        _text(row["citation"], "sources.citation")
        _text(row["text"], "sources.text")
    assumptions = _items(study, "assumptions", ("statement", "sources"))
    for row in assumptions.values():
        _text(row["statement"], "assumptions.statement")
        _refs(row["sources"], sources, "assumptions.sources")
    decisions = dict.fromkeys(assumptions, "pending")
    for i, row in enumerate(_list(study["confirmations"], "confirmations", allow_empty=True)):
        path = f"confirmations[{i}]"
        fields(row, path, ("by", "assumptions", "status", "note"))
        _require(_text(row["by"], path) in roles, path, "Identify the role in roles.")
        _require(row["status"] in ("confirmed", "pending", "declined"), path, "Unknown decision.")
        _text(row["note"], path + ".note")
        _refs(row["assumptions"], assumptions, path + ".assumptions")
        for key in row["assumptions"]:
            decisions[key] = row["status"]
    scenarios = _items(study, "scenarios", ("label", "assumptions", "model"))
    for row in scenarios.values():
        _text(row["label"], "scenarios.label")
        _refs(row["assumptions"], assumptions, "scenarios.assumptions")
        _require(
            isinstance(row["model"], dict), "scenarios.model", "Embed the entire model object."
        )
        _text(row["model"].get("kind"), "scenarios.model.kind")
    claims = _items(
        study,
        "claims",
        ("statement", "left", "op", "right", "tolerance", "assumptions", "equations"),
    )
    for key, row in claims.items():
        path = "claims." + key
        _text(row["statement"], path + ".statement")
        _refs(row["assumptions"], assumptions, path + ".assumptions")
        _require(row["op"] in ("gt", "lt", "eq"), path, "Use gt, lt or eq.")
        _require(
            rational(row["tolerance"], path + ".tolerance", digits=400) >= 0,
            path,
            "Negative tolerance.",
        )
        names = [_operand(row[side], scenarios, path + "." + side) for side in ("left", "right")]
        used = tuple(dict.fromkeys(name for name in names if name is not None))
        _require(used, path, "Compare at least one scenario quantity.")
        fields(row["equations"], path + ".equations", used)
        for name in used:
            for ref in _list(row["equations"][name], path + ".equations." + name):
                if isinstance(ref, str):
                    _text(ref, path + ".equations")
                else:
                    fields(ref, path + ".equations", ("id", "node"))
                    _text(ref["id"], path + ".equations.id")
                    _require(type(ref["node"]) is int and ref["node"] >= 0, path, "Invalid node.")
    return decisions


def _literal(value):
    """Keep numeric tokens lossless, including input decimals beyond binary64."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list):
        return "[" + ",".join(map(_literal, value)) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(_literal(k) + ":" + _literal(v) for k, v in value.items()) + "}"
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _json(value):
    return (encode_json(value, pretty=True) + "\n").encode("utf-8")


def _decode(data):
    """Keep the engine's strict decimal semantics for multi-experiment archives."""

    def unique(pairs):
        item = {}
        for key, value in pairs:
            _require(key not in item, key, "Repeated JSON key.")
            item[key] = value
        return item

    def invalid(token):
        raise SpecError("invalid_number", "json", f"Invalid JSON number {token}.")

    obj = json.loads(
        data.decode("utf-8-sig"),
        object_pairs_hook=unique,
        parse_float=Decimal,
        parse_constant=invalid,
    )
    _require(isinstance(obj, dict), "json", "Expected a JSON object.")
    return obj


def _write(root, name, payload):
    with (root / name).open("xb") as stream:
        stream.write(payload)


def _evidence(kind, solution):
    checks = solution.get("checks", {})
    if solution.get("status") == "multiple_candidates":
        return "multiple_candidates"
    if checks.get("valid") is not True or solution.get("converged") is False:
        return "failed"
    if checks.get("optimality", {}).get("status") == "profitable_deviation":
        return "profitable_deviation"
    if not isinstance(solution.get("candidate"), dict) and kind not in _DIRECT_KINDS:
        return "failed"
    if kind in _CANDIDATE_KINDS or solution.get("status") == "candidate":
        return "first_order_candidate"
    return "numerically_verified"


def _scenario(root, row):
    name, model = row["id"], row["model"]
    entry = {
        "id": name,
        "label": row["label"],
        "kind": model["kind"],
        "assumptions": row["assumptions"],
        "model": f"models/{name}.json",
        "record": None,
        "formal_proof": False,
    }
    _write(root, entry["model"], (_literal(model) + "\n").encode("utf-8"))
    try:
        record = econspec.call_tool("export_experiment", {"model": model})
    except SpecError as exc:
        entry.update(status="error", evidence="failed", error=exc.to_dict())
        return entry, None
    payload = _json(record)
    entry["record"] = f"records/{name}.json"
    _write(root, entry["record"], payload)
    solution = record["result"]["solution"]
    checks = solution.get("checks", {})
    entry.update(
        status=solution.get("status", "checked"),
        evidence=_evidence(model["kind"], solution),
        optimality=checks.get("optimality", {}).get("status"),
        residual=checks.get("residual", checks.get("max_residual")),
        reason=checks.get("reason"),
        candidates=[
            {
                "index": i,
                "evidence": _evidence(model["kind"], point),
                "optimality": point["checks"].get("optimality", {}).get("status"),
            }
            for i, point in enumerate(solution.get("candidates", []))
        ],
    )
    return entry, record["result"]


def _locations(compiled, ref):
    """Return paths relative to compiled, preserving repeated history-specific ids."""
    key = ref if isinstance(ref, str) else ref["id"]
    node = None if isinstance(ref, str) else ref["node"]
    rows = compiled.get("equations")
    if isinstance(rows, list):
        return [
            ["equations", i]
            for i, row in enumerate(rows)
            if isinstance(row, dict)
            and row.get("id") == key
            and (node is None or node == row.get("node"))
        ]
    if node is None:
        if isinstance(rows, dict) and key in rows:
            return [["equations", key]]
        # Older compilers publish named equation blocks rather than row ids.
        if (
            rows is None
            and key in {"matrix", "rhs", "stationarity", "constraints", "recovery", "verification"}
            and key in compiled
        ):
            return [[key]]
    return []


def _select(obj, path):
    for key in path:
        if (
            type(key) is int
            and isinstance(obj, list)
            and 0 <= key < len(obj)
            or isinstance(key, str)
            and isinstance(obj, dict)
            and key in obj
        ):
            obj = obj[key]
        else:
            raise KeyError(key)
    return obj


def _read_side(operand, cases, runs, reasons):
    if "value" in operand:
        return {"value": str(operand["value"]), "root": "constant"}
    name, path = operand["scenario"], operand["path"]
    direct = cases[name]["kind"] in _DIRECT_KINDS
    side = {**operand, "root": "solution" if direct else "solution.candidate", "value": None}
    if cases[name]["evidence"] in ("failed", "multiple_candidates"):
        return side
    try:
        solution = runs[name]["solution"]
        if direct and path[0] not in ("prices", "allocations", "incomes", "firms"):
            raise KeyError(path[0])
        selected = _select(solution if direct else solution["candidate"], path)
        rational(selected, "quantity", digits=400)
        side["value"] = str(selected)
    except (KeyError, SpecError):
        reasons.append(f"{name} 中的 {_literal(path)} 未指向可比较的数值。")
    return side


def _test(left, op, right, tolerance):
    if left["value"] is None or right["value"] is None:
        return "undetermined", None
    gap = rational(left["value"], "left", digits=400) - rational(
        right["value"], "right", digits=400
    )
    bound = rational(tolerance, "tolerance", digits=400)
    if op == "eq":
        status = "supported" if abs(gap) <= bound else "refuted"
    elif abs(gap) <= bound:
        status = "undetermined"
    else:
        status = "supported" if (gap > 0) == (op == "gt") else "refuted"
    return status, str(gap)


def _claim(row, cases, runs, decisions):
    reasons = []
    evidence = "numerically_verified"
    order = [
        "numerically_verified",
        "first_order_candidate",
        "profitable_deviation",
        "multiple_candidates",
        "failed",
    ]
    required = dict.fromkeys(row["assumptions"])
    equations = []
    for name, refs in row["equations"].items():
        case = cases[name]
        required.update(dict.fromkeys(case["assumptions"]))
        level = case["evidence"]
        if order.index(level) > order.index(evidence):
            evidence = level
        if level in ("profitable_deviation", "multiple_candidates", "failed"):
            reasons.append(f"{name} 的证据为{_LABELS[level]}。")
        compiled = runs[name]["compiled"] if runs[name] is not None else {}
        for ref in refs:
            paths = _locations(compiled, ref)
            if not paths:
                reasons.append(f"{name} 缺少编译方程 {_literal(ref)}。")
            equations.append({"scenario": name, "reference": ref, "locations": paths})
    for key in required:
        if decisions[key] != "confirmed":
            reasons.append(f"假设 {key} {_LABELS[decisions[key]]}。")
    left = _read_side(row["left"], cases, runs, reasons)
    right = _read_side(row["right"], cases, runs, reasons)
    numeric, gap = _test(left, row["op"], right, row["tolerance"])
    if numeric == "undetermined" and gap is not None:
        reasons.append("差值落入容差范围，无法判定严格大小。")
    status = "undetermined" if reasons else numeric
    if status != "undetermined" and evidence == "first_order_candidate":
        status = "candidate_" + status
    return {
        "id": row["id"],
        "statement": row["statement"],
        "left": left,
        "op": row["op"],
        "right": right,
        "tolerance": str(row["tolerance"]),
        "difference": gap,
        "numeric_status": numeric,
        "status": status,
        "evidence": evidence,
        "formal_proof": False,
        "assumptions": list(required),
        "equations": equations,
        "reasons": reasons,
    }


def _coordinate(side):
    if side["root"] == "constant":
        return "常量"
    return side["scenario"] + " / " + side["root"] + " / " + _literal(side["path"])


def _csv(claims):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(
        [
            "id",
            "statement",
            "status",
            "evidence",
            "numeric_status",
            "left",
            "left_value",
            "op",
            "right",
            "right_value",
            "tolerance",
            "difference",
            "assumptions",
            "equations",
            "reasons",
            "formal_proof",
        ]
    )
    for row in claims:
        # Keep free-form text from becoming a spreadsheet formula on import.
        statement = row["statement"]
        if statement.lstrip().startswith(("=", "+", "-", "@")):
            statement = "'" + statement
        writer.writerow(
            [
                row["id"],
                statement,
                row["status"],
                row["evidence"],
                row["numeric_status"],
                _coordinate(row["left"]),
                row["left"]["value"],
                row["op"],
                _coordinate(row["right"]),
                row["right"]["value"],
                row["tolerance"],
                row["difference"],
                _literal(row["assumptions"]),
                _literal(row["equations"]),
                " ".join(row["reasons"]),
                "false",
            ]
        )
    return stream.getvalue().encode("utf-8")


_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f8f8f4;color:#172e34;font:16px/1.7 system-ui,sans-serif}
main{max-width:990px;margin:auto;padding:2rem 5% 5rem;overflow-wrap:anywhere}
header,article{border-bottom:1px solid #cdd6d3;padding:1rem 0}
nav,a{color:#006557}nav{display:flex;gap:1rem;flex-wrap:wrap}h1{line-height:1.3}
h2{margin-top:2rem}h3{margin:0 0 .6rem}p{white-space:pre-wrap;margin:.5rem 0}
code{font-size:.93em;white-space:pre-wrap}summary{cursor:pointer;color:#006557}
details{margin:.5rem 0}b{color:#175c53}.warning{color:#903f1c}
section{background:white;padding:1rem 1.3rem;border-left:4px solid #175c53;margin:1.1rem 0}
@media print{body,section{background:white}main{padding:0}section{break-inside:avoid}}
"""


def _h(value):
    return escape(str(value), quote=True)


def _links(keys, prefix):
    return "、".join(f'<a href="#{prefix}-{_h(key)}">{_h(key)}</a>' for key in keys)


def _equation_html(line, path):
    label = "compiled / " + _literal(path)
    if isinstance(line, dict) and "expression" in line:
        if "node" in line:
            label += "　节点 " + str(line["node"])
        source = " · ".join(str(line[k]) for k in ("source", "field") if k in line)
        return f"<p><small>{_h(label)}</small><br><code>{_h(line['expression'])}</code><br>{_h(source)}</p>"
    return f"<p><small>{_h(label)}</small><br><code>{_h(_literal(line))}</code></p>"


def _html(study, result, runs):
    out = [
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">""",
        f"<title>{_h(study['title'])}</title><style>{_STYLE}</style><main><header>",
        f'<nav>EconSpec {_h(econspec.__version__)} · 离线研究包 <a href="study.json">原件</a>',
        '<a href="results.json">结果 JSON</a><a href="claims.csv">命题 CSV</a>',
        '<a href="manifest.json">文件校验表</a></nav>',
        f"<h1>{_h(study['title'])}</h1><p>{_h(study['question'])}</p></header>",
        (
            "<h2>命题与证据</h2><p>只比较给定场景中的指定数值。一阶候选仍需检查最优性。"
            "数值核验不能证明唯一性。此包未进行形式证明。</p>"
        ),
    ]
    for row in result["claims"]:
        label = _LABELS[row["status"]]
        out.append(f"<section><h3>{_h(row['id'])} · {_h(row['statement'])}</h3>")
        out.append(f"<b>{label}</b> · {_LABELS[row['evidence']]}")
        sides = []
        for key in ("left", "right"):
            side = row[key]
            sides.append(_h(side["value"] if side["value"] is not None else "未取得"))
        op = {"gt": "&gt;", "lt": "&lt;", "eq": "≈"}[row["op"]]
        out.append(
            f"<p>检验 <code>{sides[0]} {op} {sides[1]}</code>　绝对容差 {_h(row['tolerance'])}"
            f"　原始数值比较为{_LABELS[row['numeric_status']]}。</p>"
        )
        for key, side_name in (("left", "左项"), ("right", "右项")):
            out.append(f"<p>{side_name}　<code>{_h(_coordinate(row[key]))}</code></p>")
        for note in row["reasons"]:
            out.append(f'<p class="warning">{_h(note)}</p>')
        out.append(f"<p>依赖假设　{_links(row['assumptions'], 'a')}</p>")
        out.append("<details><summary>场景、编译方程与来源</summary>")
        for ref in row["equations"]:
            name = ref["scenario"]
            out.append(
                f"<p>{_links([name], 's')} · <code>{_h(_literal(ref['reference']))}</code>"
                f"　匹配 {len(ref['locations'])} 行</p>"
            )
            for path in ref["locations"]:
                line = _select(runs[name]["compiled"], path)
                out.append(_equation_html(line, path))
        out.append("</details></section>")
    out.append("<h2>场景与存档</h2>")
    for case in result["scenarios"]:
        name = case["id"]
        out.append(f'<article id="s-{_h(name)}"><h3>{_h(name)} · {_h(case["label"])}</h3>')
        out.append(
            f"<p>{_h(case['kind'])} · {_h(case['status'])} · {_LABELS[case['evidence']]}</p>"
        )
        out.append(f"<p>假设　{_links(case['assumptions'], 'a')}</p>")
        out.append(f'<a href="{_h(case["model"])}">模型原始输入</a>')
        if case["record"]:
            out.append(f'　<a href="{_h(case["record"])}">编译、求解与核验记录</a>')
        for key, label in (
            ("optimality", "主体最优性"),
            ("residual", "残差"),
            ("reason", "诊断"),
            ("error", "失败原因"),
            ("candidates", "各候选判断"),
        ):
            val = case.get(key)
            if val is not None and val != []:
                value = _LABELS.get(val, val) if isinstance(val, str) else _literal(val)
                out.append(f"<p>{label}　{_h(value)}</p>")
        out.append("</article>")
    out.append("<h2>假设、来源与确认</h2>")
    for assumption in study["assumptions"]:
        key = assumption["id"]
        state = _LABELS[result["decisions"][key]]
        out.append(
            f'<p id="a-{_h(key)}"><b>{_h(key)} · {state}</b>　{_h(assumption["statement"])}'
            f"　来源 {_links(assumption['sources'], 'src')}</p>"
        )
    for source in study["sources"]:
        out.append(
            f'<article id="src-{_h(source["id"])}"><b>{_h(source["id"])}</b>　'
            f"{_h(source['citation'])}<p>{_h(source['text'])}</p></article>"
        )
    out.append("<h2>角色与过程记录</h2>")
    for role, actor in study["roles"].items():
        out.append(f"<p>{_h(role)}　{_h(actor)}</p>")
    out.append("<h3>确认记录</h3>")
    if not study["confirmations"]:
        out.append("<p>未记录确认。</p>")
    for note in study["confirmations"]:
        out.append(
            f"<p>{_h(note['by'])} · {_LABELS[note['status']]}　"
            f"{_links(note['assumptions'], 'a')}　{_h(note['note'])}</p>"
        )
    for key, title in zip(LOGS, ("人工干预", "额外编程", "局限与未解决问题")):
        out.append(f"<h3>{title}</h3>")
        out.extend(f"<p>{_h(note)}</p>" for note in study[key] or ["无记录。"])
    out.append("</main></html>\n")
    return "\n".join(out).encode("utf-8")


def _path(raw):
    path = Path(raw)
    _require(".." not in path.parts and not path.is_symlink(), path, "Do not use .. or a symlink.")
    return path


def _read(path):
    info = path.lstat()
    _require(
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
        path,
        "Expected a regular, unlinked file.",
    )
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    with os.fdopen(fd, "rb") as stream:
        _require(os.path.samestat(info, os.fstat(fd)), path, "File changed while reading.")
        return stream.read()


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _manifest(root):
    # Enumerate only the fixed, two-level layout. Never open a path from a manifest.
    paths = []
    for item in root.iterdir():
        if item.name in _DIRS:
            _require(stat.S_ISDIR(item.lstat().st_mode), item, "Expected a real directory.")
            for child in item.iterdir():
                _require(re.fullmatch(_SLUG + r"\.json", child.name), child, "Unexpected member.")
                paths.append(child)
        else:
            _require(item.name in _FIXED, item, "Unexpected member.")
            if item.name != "manifest.json":
                paths.append(item)
    _require(all((root / d).is_dir() for d in _DIRS), root, "Missing models or records directory.")
    files = {}
    for path in sorted(paths, key=lambda p: p.relative_to(root).as_posix()):
        content = _read(path)
        files[path.relative_to(root).as_posix()] = {
            "bytes": len(content),
            "sha256": _digest(content),
        }
    return _json(
        {
            "format": FORMAT,
            "econspec_version": econspec.__version__,
            "tool_sha256": _digest(Path(__file__).read_bytes()),
            "files": files,
        }
    )


def _generate(original, root):
    study = _decode(original)
    decisions = _validate(study)
    for directory in _DIRS:
        (root / directory).mkdir()
    _write(root, "study.json", original)
    cases, runs = {}, {}
    for row in study["scenarios"]:
        cases[row["id"]], runs[row["id"]] = _scenario(root, row)
    claims = [_claim(row, cases, runs, decisions) for row in study["claims"]]
    result = {
        "econspec_version": econspec.__version__,
        "study_sha256": _digest(original),
        "decisions": decisions,
        "scenarios": list(cases.values()),
        "claims": claims,
        "formal_proof": False,
    }
    _write(root, "results.json", _json(result))
    _write(root, "claims.csv", _csv(claims))
    _write(root, "index.html", _html(study, result, runs))
    manifest = _manifest(root)
    _write(root, "manifest.json", manifest)
    return {
        "econspec_version": econspec.__version__,
        "manifest_sha256": _digest(manifest),
        "scenarios": len(cases),
        "records": sum(case["record"] is not None for case in cases.values()),
        "failed_scenarios": [k for k, case in cases.items() if case["evidence"] == "failed"],
        "claims": len(claims),
        "undetermined": [row["id"] for row in claims if row["status"] == "undetermined"],
    }


def build(study, output):
    """Create a new package. Never merge with an existing folder."""
    source, destination = _path(study), _path(output)
    _require(not os.path.lexists(destination), destination, "Select a new output directory.")
    original = _read(source)
    with TemporaryDirectory(prefix="econspec-build-", dir=destination.parent) as tmp:
        summary = _generate(original, Path(tmp))
        shutil.copytree(tmp, destination, dirs_exist_ok=False)
    return {"status": "built", **summary}


def verify(directory, *, manifest_sha256=None):
    """Rebuild from the original, replay the saved records and compare all bytes."""
    root = _path(directory)
    _require(root.is_dir(), root, "Expected a study directory.")
    manifest = _read(root / "manifest.json")
    if manifest_sha256 is not None:
        _require(_digest(manifest) == manifest_sha256, "manifest.json", "Pinned manifest differs.")
    header = _decode(manifest)
    _require(
        header.get("econspec_version") == econspec.__version__,
        "manifest.json",
        "Use the frozen EconSpec version.",
    )
    _require(
        header.get("tool_sha256") == _digest(Path(__file__).read_bytes()),
        "manifest.json",
        "Use the frozen external tool.",
    )
    _require(manifest == _manifest(root), "manifest.json", "Unexpected inventory or file digest.")
    with TemporaryDirectory(prefix="econspec-rebuild-") as tmp:
        rebuilt = Path(tmp)
        summary = _generate(_read(root / "study.json"), rebuilt)
        replays = 0
        # The trusted rebuild determines both names and the only allowed replay operation.
        for expected in sorted((rebuilt / "records").iterdir()):
            path = root / "records" / expected.name
            data = _read(path)
            _require(data == _read(expected), path, "Archived experiment differs from the rebuild.")
            record = _decode(data)
            _require(record.get("tool") == "run_model", path, "Expected an EconSpec model record.")
            check = econspec.replay(record)
            _require(check["status"] == "reproduced", path, "Experiment replay failed.")
            replays += 1
        _require(replays == summary["records"], "records", "Incomplete replay.")
        _require(
            _read(rebuilt / "manifest.json") == manifest,
            "manifest.json",
            "Rebuilt evidence differs.",
        )
        _require(
            _read(root / "manifest.json") == manifest == _manifest(root),
            "manifest.json",
            "Package changed during verification.",
        )
    return {"status": "reproduced", "records_replayed": replays, **summary}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("build", help="Build from an editable study.json.")
    create.add_argument("study", type=Path)
    create.add_argument("--output", type=Path, required=True)
    audit = commands.add_parser("verify", help="Reproduce all archived experiments offline.")
    audit.add_argument("directory", type=Path)
    audit.add_argument("--manifest-sha256", help="Compare with a digest kept outside the package.")
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            report = build(args.study, args.output)
        else:
            report = verify(args.directory, manifest_sha256=args.manifest_sha256)
    except (SpecError, OSError, ValueError, RecursionError, InvalidOperation) as exc:
        error = exc.to_dict() if isinstance(exc, SpecError) else {"message": str(exc)}
        print(encode_json({"status": "failed", "error": error}), file=sys.stderr)
        return 2
    print(encode_json(report, pretty=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
