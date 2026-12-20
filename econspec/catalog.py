"""Local discovery of reviewed economic examples. Search never invokes a solver."""

from __future__ import annotations

import json
import re
import unicodedata
from copy import deepcopy
from pathlib import Path

from .model import SpecError, fields
from .resources import bundled_dir

_CATALOG = json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf-8"))
_LABELS = _CATALOG["facets"]
_INLINE = "econspec/catalog.json"
_QUERY_LIMIT = 200
_COMMANDS = {
    "solve_equilibrium": "solve",
    "export_certificate": "certificate",
    "counterfactual": "call counterfactual",
    "test_proposition": "claim",
    "scan_data_compute": "call scan_data_compute",
    "solve_extension": "call solve_extension",
    "run_research": "research",
    "scan_regions": "regions",
    "certify_box": "enclose",
    "export_cover": "cover",
    "choose_policy": "choose",
    "compare_portfolio": "portfolio",
    "finance_policy": "finance",
    "estimate_moments": "estimate",
}


def _item(entry):
    item = {k: v for k, v in entry.items() if k != "inline"}
    item["proof"] = "lean" if item.get("lean_scope") else "none"
    item.setdefault("lean_scope", "该案例没有直接对应的 Lean 证明。")
    path, tool = item["example_file"], item["mcp"]
    cli = "python3 -m econspec"
    if path == _INLINE:
        item["command"] = f"{cli} library --id {item['id']} --arguments | {cli} call {tool} -"
    else:
        item["command"] = f"{cli} {_COMMANDS[tool]} {path}"
    return item


_ENTRIES = {entry["id"]: entry for entry in _CATALOG["entries"]}
_ITEMS = {key: _item(entry) for key, entry in _ENTRIES.items()}
SCHEMA = {
    "type": "object",
    "properties": {
        "query": {
            "type": "string",
            "maxLength": _QUERY_LIMIT,
            "description": "Chinese or English keywords. Multiple concepts are intersected.",
        },
        "id": {
            "type": "string",
            "enum": list(_ENTRIES),
            "description": "Look up one bundled example and its runnable MCP arguments.",
        },
        **{key: {"type": "string", "enum": list(labels)} for key, labels in _LABELS.items()},
    },
    "required": [],
    "additionalProperties": False,
}


def _example(entry):
    """Only a trusted catalog row can select an input. Never interpret user text as a path."""
    path = entry["example_file"]
    if path == _INLINE:
        return deepcopy(entry["inline"])
    match = re.fullmatch(r"examples/([a-z][a-z0-9_]*\.json)", path)
    if not match:
        raise SpecError("invalid_catalog", "example_file", "Invalid bundled example name.")
    root = bundled_dir("examples").resolve()
    file = root / match[1]
    if not file.is_file() or file.is_symlink():
        raise SpecError("missing_example", "example_file", "The bundled example is unavailable.")
    return json.loads(file.read_text(encoding="utf-8"))


def _arguments(tool, sample):
    value = deepcopy(sample)
    if tool == "solve_equilibrium" or (tool == "export_certificate" and "kind" in value):
        return {"model": value}
    if tool == "export_cover":
        return {"spec": value}
    if tool == "run_research":
        return {"plan": value}
    return value


# The analyzer uses a small bilingual vocabulary. Unknown words remain required,
# so an unfamiliar restriction cannot silently broaden a query.
_ALIASES = {
    "算力": "compute",
    "计算资源": "compute",
    "创新": "innovation",
    "研发": "innovation",
    "补贴": "subsidy",
    "补助": "subsidy",
    "福利": "welfare",
    "预算": "budget",
    "预算约束": "budget",
    "贸易": "trade",
    "国际贸易": "trade",
    "均衡价格": "价格",
    "数据": "data",
    "分享": "共享",
    "隐私": "privacy",
    "产权": "ownership",
    "税收": "tax",
    "生产网络": "network",
    "投入产出": "network",
    "产能约束": "capacity",
    "容量限制": "capacity",
    "再分配": "redistribution",
    "纯交换": "exchange",
    "有理数": "有理数",
    "最优化": "optimization",
    "政策组合": "组合",
    "组合政策": "组合",
    "论文复现": "复现",
    "证明": "proof",
    "形式化证明": "lean",
    "subsidies": "subsidy",
    "taxes": "tax",
    "prices": "price",
    "constraints": "constraint",
    "costs": "cost",
    "tariffs": "tariff",
    "households": "household",
    "computing": "compute",
    "varieties": "variety",
    "proofs": "proof",
    "policies": "policy",
    "models": "model",
    "experiments": "experiment",
}
_STOP_WORDS = """
请问 请帮我 帮我 给我看 我想 查找 寻找 搜索 检索 关于 有关 哪些 哪个 有哪些 有没有 可以 能否 如何
怎样 是否 考察 研究 分析 比较 提高 改善 影响 结果 检验 什么条件 会不会 找 有 的 对 与 和 在 下 了 吗
求解 带有 给我
a an the is are do does how what which can i find show me for of about under with have
to in and on effect effects affect affects impact improve compare using mechanism
"""
_IGNORE = frozenset(_STOP_WORDS.split())
_GENERIC = {"model", "模型", "案例", "实验", "experiment"}
_CONCEPTS = {
    "exchange": "pure exchange price equilibrium",
    "trade": "international trade",
    "data": "data sharing",
    "entry": "entry cost variety",
    "ownership": "property rights",
    "privacy": "privacy cost",
    "incidence": "household distribution",
    "capacity": "capacity constraint",
    "budget": "fiscal budget",
    "network": "input output network",
    "labor": "labor labour",
}
_ZH = re.compile(
    "("
    + "|".join(
        sorted(
            (w for w in (*_IGNORE, *_ALIASES, *_GENERIC) if not w.isascii()),
            key=lambda w: (-len(w), w),
        )
    )
    + ")"
)
_WORD = re.compile(r"[a-z0-9]+|[一-鿿]+|[^\W_]+")


def _normalize(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("r&d", "innovation")


def _terms(text):
    tokens = []
    for word in _WORD.findall(text):
        for part in _ZH.split(word):
            if part and part not in _IGNORE:
                tokens.append(_ALIASES.get(part, part))
    # "Find a model for trade" describes the topic. The explicit category
    # filter can further restrict the hits to executable equilibrium models.
    topics = set(tokens).difference(_GENERIC)
    return topics or set(tokens)


def _document(item):
    parts = [
        item["id"],
        item["title"],
        item["summary"],
        item.get("kind", ""),
        item["mcp"],
        item["source"],
        item["numeric_scope"],
        *item["keywords"],
        *item["mechanisms"],
        *(_LABELS["mechanism"][slug] for slug in item["mechanisms"]),
        *(_CONCEPTS.get(slug, "") for slug in item["mechanisms"]),
    ]
    for key in ("category", "paper", "solver"):
        parts.extend((item[key], _LABELS[key][item[key]]))
    if item["proof"] == "lean":
        parts.extend(("lean proof", item["lean_scope"]))
    if item["paper"] != "econspec":
        parts.append("paper 论文")
    body = _normalize(" ".join(parts))
    words = set(_WORD.findall(body))
    return body, words.union(_ALIASES.get(w, w) for w in words)


_DOCUMENTS = {key: _document(item) for key, item in _ITEMS.items()}


def _matches(item, filters, terms):
    for key, value in filters.items():
        if key == "mechanism":
            if value not in item["mechanisms"]:
                return False
        elif item[key] != value:
            return False
    body, words = _DOCUMENTS[item["id"]]
    return all(term in (words if term.isascii() else body) for term in terms)


def _facets(items):
    result = {}
    for key, labels in _LABELS.items():
        counts = dict.fromkeys(labels, 0)
        for item in items:
            for value in item["mechanisms"] if key == "mechanism" else [item[key]]:
                counts[value] += 1
        result[key] = [
            {"value": value, "label": label, "count": counts[value]}
            for value, label in labels.items()
        ]
    return result


def search(spec: dict) -> dict:
    """Filter a fixed library. Only an explicit matching id returns runnable input."""
    fields(spec, "library", (), tuple(SCHEMA["properties"]))
    query = spec.get("query", "")
    if (
        not isinstance(query, str)
        or len(query) > _QUERY_LIMIT
        or (query and not query.isprintable())
    ):
        raise SpecError("invalid_query", "query", "Use up to 200 printable characters.")
    filters = {key: value for key, value in spec.items() if key != "query"}
    for key, value in filters.items():
        if not isinstance(value, str) or value not in SCHEMA["properties"][key]["enum"]:
            code = "unknown_id" if key == "id" else "invalid_filter"
            raise SpecError(code, key, "Choose a value listed by the model library.")
    text = _normalize(query.strip())
    terms = _terms(text)
    items = [item for item in _ITEMS.values() if _matches(item, filters, terms)]
    if text:
        if not terms:
            items = []
        items.sort(
            key=lambda item: (
                text != item["id"],
                text not in _normalize(item["title"]),
                text not in _normalize(item["summary"]),
            )
        )
    example = arguments = None
    if "id" in filters and items:
        item = items[0]
        example = _example(_ENTRIES[item["id"]])
        arguments = _arguments(item["mcp"], example)
    return {
        "total": len(_ITEMS),
        "count": len(items),
        "items": deepcopy(items),
        "facets": _facets(items),
        "example": example,
        "arguments": arguments,
    }
