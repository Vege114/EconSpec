"""Draft finite policy menus from explicit terms. Never run a simulation here."""

from __future__ import annotations

import re

from . import data_compute as dc
from . import instruments as im
from .model import SpecError, rational

_PRODUCTION, _INNOVATION, _DATA = im.SUBSIDIES
_INSTITUTIONS = ("data_income_tax", "household_data_share", "public_rent_share")
_LABELS = {
    _PRODUCTION: "生产算力补贴率",
    _INNOVATION: "创新算力补贴率",
    _DATA: "数据采购补贴率",
    "data_income_tax": "数据所得税率",
    "household_data_share": "家庭持有的数据收益权份额",
    "public_rent_share": "政府取得的许可证租金份额",
    "capacities": "创新算力上限",
    "budget": "财政上限",
    "budget_basis": "预算口径",
    "mode": "补贴比较方式",
    "neutral": "列入无政策对照",
}
_DEFAULTS = {
    **dict.fromkeys(im.SUBSIDIES, 0.0),
    "data_income_tax": 0.0,
    "household_data_share": 1.0,
    "public_rent_share": 0.0,
    "budget": None,
    "budget_basis": "gross",
    "mode": "combined",
    "neutral": True,
}
_WIDTH = str.maketrans("０１２３４５６７８９．％＝：－＋／", "0123456789.%=:-+/")
_NUMBER = r"[+-]?(?:[0-9]+\s*/\s*[0-9]+|(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:e[+-]?[0-9]+)?)"
_PERCENT = r"%|percent(?![a-z])"
_VALUE = rf"(?P<number>{_NUMBER})(?P<unit>\s*(?:{_PERCENT}))?"
_IS = r"(?:=|:|为|是|设为|取|占|比例为|of|is|at|by|set to)?"
_LIMIT = r"(?:不超过|至多|最多|上限为?|<=|≤|up to|at most|capped at)"


def _subsidy(cn, en):
    return (
        rf"(?:{cn})(?:的)?(?:支出|费用)?补[贴助](?:率|比例)?|补[贴助](?:{cn})|"
        rf"(?:{en})[- ]subsid(?:y|ies)(?: rate)?|subsid(?:y (?:on|for|to)|i[sz]e) (?:{en})"
    )


_COMPUTE_CN = r"(?:部门|企业|端)?(?:使用|采购|购买)?的?(?:算力|计算资源)"
_COMPUTE_EN = r"(?:[- ]sector)?[- ]comput(?:e|ing)"
_RIGHTS = r"(?:原始)?数据(?:销售)?(?:收益权|产权|所有权|收入|收益)"
_RENT = r"(?:算力)?许可证租金"
_TARGETS = {
    _PRODUCTION: ("生产" + _COMPUTE_CN, "production" + _COMPUTE_EN),
    _INNOVATION: ("(?:创新|研发)" + _COMPUTE_CN, "(?:innovation|r&d)" + _COMPUTE_EN),
    _DATA: (r"数据(?:采购|购买|购入)", r"data[- ](?:purchases?|procurement|acquisition)"),
}
_FIELDS = {
    **{key: _subsidy(cn, en) for key, (cn, en) in _TARGETS.items()},
    "data_income_tax": r"数据(?:所得|收入)税率?|data[- ]income tax(?: rate)?|tax(?: rate)? on data income",
    "household_data_share": (
        rf"家庭(?:持有|拥有|取得|享有|获得)?的?{_RIGHTS}(?:占比|份额|比例)?|{_RIGHTS}归家庭|"
        r"household data (?:income|revenue|ownership|rights) share|household data ownership|"
        r"household share of (?:raw )?data (?:income|revenue|rights)"
    ),
    "public_rent_share": (
        rf"政府(?:持有|取得|享有|获得)?的?{_RENT}(?:占比|份额|比例)?|{_RENT}归政府|"
        r"政府(?:持有)?许可证(?:占比|份额|比例)|(?:public|government) (?:permit )?rent share|"
        r"(?:public|government) share of permit rents?"
    ),
    "capacities": (
        r"(?:创新|研发)(?:部门)?的?(?:算力(?:容量上限|上限|容量|限额)|容量(?:上限)?)|"
        r"innovation (?:comput(?:e|ing) )?(?:capacity(?: limit| cap)?|cap|limit)|"
        r"cap on innovation comput(?:e|ing)"
    ),
    "gross": (
        r"(?:财政)?(?:总额预算|预算总额|总预算|补贴总(?:额|支出)上限)|"
        r"gross (?:fiscal )?(?:budget|subsidy cap|spending limit)"
    ),
    "net": (
        r"(?:财政)?(?:净额预算|预算净额|净(?:财政)?预算|净支出上限|净融资上限)|"
        r"net (?:fiscal )?(?:budget|financing cap|spending limit)"
    ),
}


def _assignments():
    # Support both "5% X, 10% Y" and "X 5%, Y 10%".
    for key, label in _FIELDS.items():
        link = rf"(?:{_LIMIT}|{_IS})" if key in ("capacities", "gross", "net") else _IS
        yield key, rf"(?:{label})\s*{link}\s*{_VALUE}(?![a-z0-9_/]|\.[0-9])"
        yield key, rf"(?<![0-9./+-]){_VALUE}\s*的?(?:{label})(?![a-z])"
    for key, (cn, _) in _TARGETS.items():
        yield key, rf"(?:{cn})(?:给予|提供)?\s*{_VALUE}\s*的?补[贴助]"
    yield "household_data_share", rf"家庭(?:持有|拥有|取得|享有|获得)\s*{_VALUE}\s*的?{_RIGHTS}"
    yield "public_rent_share", rf"政府(?:取得|获得|享有)\s*{_VALUE}\s*的?{_RENT}"
    yield "public_rent_share", rf"政府持有\s*{_VALUE}\s*的?(?:算力)?许可证(?:租金)?"
    yield (
        "household_data_share",
        (
            rf"households? (?:own|receive|hold)s?\s+{_VALUE}\s+of (?:raw )?data (?:rights|income|revenue)"
        ),
    )
    yield "public_rent_share", rf"government (?:takes|gets|receives)\s+{_VALUE}\s+of permit rents?"


_PATTERNS = tuple(
    (key, re.compile(rf"(?<![a-z_]){pattern}", re.IGNORECASE)) for key, pattern in _assignments()
)
_MODES = {
    "separate": r"(?:分别|单独|逐项)(?:实施|施行|比较)?|separately|individually|one at a time",
    "combined": r"(?:政策)?组合(?:政策)?|联合(?:实施)?|同时实施|combined?|jointly|together|package",
    "neutral": r"无政策|无干预|不干预|no[- ](?:policy|intervention)|neutral",
    "baseline": r"无补贴|零补贴|no[- ]subsid(?:y|ies)|zero[- ]subsid(?:y|ies)",
}
_UNSUPPORTED = (
    (
        "unsupported_financing",
        r"国债|债券|借债|举债|发债|借款|贷款|赤字|债务|融资|debt|bonds?|borrow|loan|deficit|financ",
        "不支持国债或自选融资方式。扣除专项收入后的净支出由家庭当期定额税平衡。",
    ),
    (
        "unsupported_tax",
        r"增值税|所得税|消费税|工资税|碳税|税|tax|(?<![a-z])vat(?![a-z])|tariff",
        "可指定的税种仅为数据所得税，请写明税率，如“数据所得税20%”。",
    ),
    (
        "household_model",
        (
            r"多家庭|家庭间|异质家庭|不同家庭|两类家庭|家庭分配|家庭异质性|高收入|低收入|贫富|"
            r"不平等|收入分配|heterogeneous|inequality|multiple households|household distribution"
        ),
        "此模板只有代表性家庭。考察家庭差异请查看 examples/households.json 中的模型。",
    ),
    (
        "region_analysis",
        r"参数扫描|敏感性|二维|三维|区域|网格|sensitivity|regions?|grid|scan",
        "此模板只生成一个参数点。考察参数区域请使用 regions。",
    ),
    (
        "ambiguous_budget",
        r"预算|budget",
        "请指明金额和预算口径，如“总额预算0.6”或“净额预算0.6”。",
    ),
    (
        "ambiguous_percentage",
        rf"(?:{_NUMBER}\s*)?(?:{_PERCENT})|百分之|百分点",
        "请将每个百分比紧邻对应的政策名称，如“生产算力补贴5%”。",
    ),
    (
        "unspecified_policy",
        r"补贴|补助|产权|收益权|租金|上限|subsid|ownership|rent|capacity",
        "每项政策请写明对象和一个数值，如“创新算力补贴25%”或“家庭数据收益权80%”。",
    ),
)
# The remaining text must be inert. Leaving negations, unassigned numbers,
# currencies, alternative policies or new assumptions in the sentence blocks it.
_CONNECTORS = re.compile(
    r"[\s,，、。.；;？?!！:()（）\x00]+|"
    r"请|政府|比较|对比|考虑|实施|设置|采用|实行|设定|政策|方案|以及|和|与|及|并|下|时|在|对|"
    r"的|影响|如何|能否|是否|数据共享|社会福利|福利|(?:改善|提高)(?=数据共享|社会福利|福利)|"
    r"变化|哪种|哪个|更好|最大|可以|效果|有什么|"
    r"(?<![a-z])(?:please|compare|comparing|versus|vs|and|the|a|an|with|under|to|for|on|of|in|"
    r"apply|set|policies|policy|effects?|impact|welfare|data sharing|can|does|"
    r"(?:improve|increase)(?= (?:welfare|data sharing)))(?![a-z])",
    re.IGNORECASE,
)


def _templates(text):
    """Yield non-overlapping assignments, preferring the longest at a given start."""
    matches = [
        (match.start(), -match.end(), key, match)
        for key, pattern in _PATTERNS
        for match in pattern.finditer(text)
    ]
    end = 0
    for start, _, key, match in sorted(matches, key=lambda item: item[:3]):
        if start >= end:
            yield key, match
            end = match.end()


def _unrecognized(question, text):
    """Quote an unconsumed span verbatim, including its original decimal points."""
    mask = _CONNECTORS.sub(lambda match: " " * len(match[0]), text)
    return question[len(mask) - len(mask.lstrip()) : len(mask.rstrip())]


def _value(key, match):
    x = rational(match["number"].replace(" ", ""), "question", digits=400)
    if key in ("capacities", "budget"):
        if match["unit"]:
            raise SpecError(
                "invalid_unit", "question", "预算和实物上限须填写数量，不能使用百分比。"
            )
        n = dc.number(x, "question")
        if not 0 <= n <= 1e308 or (key == "capacities" and not n):
            raise SpecError("invalid_limit", "question", "创新算力上限必须为正，财政上限须非负。")
        return [n] if key == "capacities" else n
    if match["unit"]:
        x /= 100
    # Keep exact fractions until the instrument model has checked both the
    # domain and binary64 rounding. That check never solves the model.
    if key in im.SUBSIDIES:
        return getattr(im.Subsidies(**{key: x}), key)
    return getattr(im.Mix(dc.Parameters(), **{key: x}), key)


def _menu(values, include_baseline):
    rates = {key: values[key] for key in im.SUBSIDIES}
    institution = {k: values[k] for k in _INSTITUTIONS}
    model = im.Mix(dc.Parameters(), im.Subsidies(**rates), **institution)
    policies = [{"id": "neutral"}]
    active = [key for key in rates if rates[key]]
    if (not active or include_baseline) and model.baseline() != model.neutral():
        policies.append(
            {"id": "institution", **institution, "subsidies": dict.fromkeys(rates, 0.0)}
        )
    if len(active) > 1 and values["mode"] != "separate":
        policies.append({"id": "mix", **institution, "subsidies": rates})
    if len(active) == 1 or values["mode"] != "combined":
        for key in active:
            only = {k: rates[k] if k == key else 0.0 for k in rates}
            policies.append({"id": key.split("_")[0], **institution, "subsidies": only})
    return {
        "base": {"kind": dc.KIND, "parameters": {}},
        "policies": policies,
        "capacities": values["capacities"].copy(),
        "shocks": [],
        "budget": values["budget"],
        "budget_basis": values["budget_basis"],
    }


def _questions(spec):
    names = "、".join(p["id"] for p in spec["policies"])
    basis = "三项补贴总额" if spec["budget_basis"] == "gross" else "扣除专项收入后的净支出"
    budget = "无财政上限" if spec["budget"] is None else f"{basis}上限为 {spec['budget']}"
    return [
        {
            "key": "policies",
            "label": "比较哪些方案？",
            "proposal": f"比较 {names}。单项实施时只拆分补贴，保留指定的税率和产权。",
        },
        {
            "key": "reference",
            "label": "共同参照是什么？",
            "proposal": "无补贴和数据所得税，家庭享有全部数据收益权和许可证租金。所有方案面临同一实物上限。",
        },
        {
            "key": "budget",
            "label": "财政如何平衡？",
            "proposal": f"{budget}。净支出由家庭当期定额税平衡，盈余返还家庭。",
        },
        {
            "key": "scope",
            "label": "使用哪些参数？",
            "proposal": "采用表 1 参数，不加外生冲击。仅在所列方案中按共同参照的福利增益排序。",
        },
    ]


def plan(question: str) -> dict:
    """Return a reviewable portfolio input or clarification issues, never results."""
    if (
        not isinstance(question, str)
        or len(question) > 500
        or not question.strip()
        or not question.isprintable()
    ):
        raise SpecError("invalid_question", "question", "请用 1–500 个可打印字符描述问题。")
    question = question.strip()
    text = question.translate(_WIDTH)
    values = {**_DEFAULTS, "capacities": [None]}
    evidence, issues = {}, []

    def issue(code, fragment, message):
        issues.append({"code": code, "path": "question", "evidence": fragment, "message": message})

    def consume(match):
        nonlocal text
        start, end = match.span()
        text = text[:start] + "\x00" * (end - start) + text[end:]
        return question[start:end]

    for label, match in _templates(text):
        key = "budget" if label in ("gross", "net") else label
        fragment = consume(match)
        if key in evidence:
            issue(
                "duplicate_field",
                fragment,
                f"{_LABELS[key]}只能指定一次。比较不同数值请直接编辑 portfolio。",
            )
            continue
        try:
            values[key] = _value(key, match)
        except SpecError as exc:
            issue(exc.code, fragment, f"{_LABELS[key]}无效。{exc.message}")
            continue
        evidence[key] = fragment
        if key == "budget":
            values["budget_basis"], evidence["budget_basis"] = label, fragment

    modes, baseline = {}, None
    for mode, pattern in _MODES.items():
        for match in re.finditer(rf"(?<![a-z])(?:{pattern})(?![a-z])", text, re.IGNORECASE):
            fragment = consume(match)
            if mode == "neutral":
                evidence["neutral"] = fragment
            elif mode == "baseline":
                baseline = fragment
            else:
                modes[mode] = fragment
    if baseline and all(values[k] == _DEFAULTS[k] for k in _INSTITUTIONS):
        evidence.setdefault("neutral", baseline)
    comparing = re.search(
        r"比较|对比|哪种|哪个|compare|comparing|versus|\bvs\b", text, re.IGNORECASE
    )
    multiple = sum(key in evidence for key in im.SUBSIDIES) > 1
    if not modes and multiple and comparing:
        modes["separate"] = comparing[0]
    if not multiple and (
        "separate" in modes
        or (
            not modes
            and comparing
            and not baseline
            and "neutral" not in evidence
            and (
                sum(key in evidence for key in (*im.SUBSIDIES, *_INSTITUTIONS)) > 1
                or re.search(r"versus|\bvs\b", text, re.IGNORECASE)
            )
        )
    ):
        issue(
            "ambiguous_comparison",
            question,
            "分别实施须给出至少两项补贴率。税率和产权不同的方案请直接编辑 portfolio。",
        )
    if modes:
        values["mode"] = "both" if len(modes) == 2 else next(iter(modes))
        evidence["mode"] = "、".join(modes.values())

    for code, pattern, message in _UNSUPPORTED:
        if match := re.search(pattern, text, re.IGNORECASE):
            issue(code, question[match.start() : match.end()], message)
    if not issues and (fragment := _unrecognized(question, text)):
        issue(
            "unsupported_text",
            fragment,
            "未识别这部分条件。请按“政策名称＋数值”逐项列出，复杂设定可编辑 portfolio。",
        )
    if not issues and not set(evidence).difference({"mode", "budget", "budget_basis"}):
        issue(
            "missing_policy",
            question,
            "请指定政策及数值，如“创新算力补贴25%”，或明确写出“无政策”。",
        )
    spec = None
    if not issues:
        try:
            zero_arm = "separate" in modes and any(
                k in evidence and not values[k] for k in im.SUBSIDIES
            )
            spec = _menu(values, include_baseline=bool(baseline) or zero_arm)
        except SpecError as exc:
            issue(exc.code, question, exc.message)
    return {
        "question": question,
        "status": "needs_clarification" if issues else "needs_confirmation",
        "ready": not issues,
        "spec": spec,
        "mode": values["mode"],
        "provenance": [
            {
                "path": f"subsidies.{key}" if key in im.SUBSIDIES else key,
                "label": label,
                "value": values[key],
                "source": "explicit" if key in evidence else "default",
                "evidence": evidence.get(key, ""),
            }
            for key, label in _LABELS.items()
        ],
        "questions": _questions(spec) if spec else [],
        "issues": issues,
    }
