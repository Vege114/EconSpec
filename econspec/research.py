"""A scoped, confirmation-first research workflow for innovation compute subsidies."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import pairwise

from . import data_compute as dc
from . import growth_plan, policy
from .model import SpecError, fields, rational

QUESTION = "政府只补贴创新部门使用的算力，能否改善数据共享并提高福利？"
ASSUMPTIONS = {
    "target": "innovation_compute",
    "financing": "lump_sum",
    "welfare": "log_consumption_less_privacy",
    "comparison": "zero_subsidy",
    "sharing": "closer_to_planner",
}
QUESTIONS = {
    "target": ("补贴给谁？", "仅补贴创新部门采购的算力，生产部门按全价购买。"),
    "financing": ("财政如何平衡？", "向代表性家庭征收当期定额税，税额等于补贴支出。"),
    "welfare": ("如何衡量福利？", "用对数消费扣除隐私成本，不重复扣税。"),
    "comparison": ("与什么情形比较？", "同一组参数下的无补贴市场，社会最优作为共享参照。"),
    "sharing": ("什么算共享改善？", "缩小共享量与社会最优之间的绝对差距。"),
}
SHARING = ("closer_to_planner", "higher_quantity")
MAX_RATES = 51
MAX_ALTERNATIVES = 5
SIGN_TOL = 1e-10
ROOT_WIDTH = 1e-9


def _question(text: str) -> str:
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 500 or not text.isprintable():
        raise SpecError("invalid_question", "question", "请用 1–500 个可打印字符描述问题。")
    value = text.casefold()
    if not all(
        re.search(pattern, value)
        for pattern in (
            "创新|研发|innovation|r&d|research",
            "算力|计算资源|comput(e|ing)",
            "补贴|补助|subsid",
        )
    ):
        raise SpecError(
            "unsupported_question",
            "question",
            "当前研究模板支持创新部门的算力补贴。请说明补贴对象与投入。",
        )
    if re.search(
        r"生产[与和、及]创新|创新[与和、及]生产|同时补贴|仅补贴生产|补贴生产部门|所得税|增值税|举债|借款融资|赤字融资|补贴数据|不补贴创新|"
        r"debt.financ|income tax|both sectors|subsidiz\w* production",
        value,
    ):
        raise SpecError(
            "unsupported_policy",
            "question",
            "该模板限于创新算力补贴和当期定额税，不支持所述政策组合。",
        )
    return text.strip()


_NUMBER = r"[+-]?(?:[0-9]+\s*/\s*[0-9]+|(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:e[+-]?[0-9]+)?)"
_LABELS = {
    "eta1": r"eta_?1|η[₁1]|生产(?:部门)?(?:的)?数据弹性",
    "eta2": r"eta_?2|η[₂2]|创新(?:部门)?(?:的)?数据弹性",
    "phi": r"phi|[φϕ]|隐私成本(?:系数)?",
    "chi_s": r"chi_s|χ_?s",
    "chi_c": r"chi_c|χ_?c",
    "gamma": r"gamma|γ",
    "theta": r"theta|θ",
    "N": r"n",
    "rate": r"(?:subsidy\s+)?rate|tau|τ|补贴率|补贴比例",
}


# Keep the v1.0 grammar above for replay only. New plans also accept a named
# coordinate next to its value, e.g. “生产数据弹性20%” without an equals sign.
_PLAN_LABELS = {
    **_LABELS,
    "eta1": _LABELS["eta1"] + r"|production(?:[- ]sector)?[- ]data[- ]elasticity",
    "eta2": _LABELS["eta2"]
    + r"|研发(?:部门)?(?:的)?数据弹性|innovation(?:[- ]sector)?[- ]data[- ]elasticity",
    "phi": _LABELS["phi"] + r"|privacy cost(?: coefficient)?",
    "rate": r"subsidy\s+rate|(?:^|(?<=[,，；;]))\s*rate(?=\s*=)|tau|τ|补[贴助](?:率|比例)",
}
_PARAMETER_NAMES = {
    "eta1": "生产数据弹性",
    "eta2": "创新数据弹性",
    "phi": "隐私成本系数",
    "chi_s": "存储成本",
    "chi_c": "算力成本",
    "gamma": "替代弹性",
    "N": "初始品种数",
    "theta": "知识溢出参数",
}
_LUMP_SUM = re.compile(
    r"(?:当期\s*(?:征收的?\s*)?)?(?:定额税|总额税|一次总付税)|"
    r"lump[- ]sum\s+(?:tax(?:es|ation)?|levy)",
    re.IGNORECASE,
)
_SHARING = {
    "higher_quantity": (
        r"(?:增加|提高|提升|扩大|促进)(?:数据)?共享(?:量|规模)|"
        r"more data|increase data sharing|higher sharing quantity"
    ),
    "closer_to_planner": (
        r"(?:更|更加)?接近(?:社会)?最优|缩小共享差距|closer to (?:the )?(?:social optimum|planner)"
    ),
}


def _assumption_evidence(question: str) -> tuple[str | None, dict]:
    """Reject unsupported instruments before proposing any financing default."""
    financing = _LUMP_SUM.search(question)
    other = _LUMP_SUM.sub("\x00", question)
    if re.search(
        r"国债|债券|发债|借债|负债|债务|借款|贷款|借贷|赤字|印钞|税|财政拨款|一般公共预算|"
        r"(?:不|非|无需|免征|取消|未来|下期)[^，,。？?；;]{0,8}\x00|"
        r"\b(?:without|not|instead of|no|next period)\s+(?:(?:a|the|using|any)\s+)*\x00|"
        r"\b(?:debts?|bonds?|borrow(?:ing|ed)?|loans?|deficits?|tax(?:es|ation)?|vat|levy)\b|"
        r"生产(?:部门|企业|行业)(?:和|与|及|、)?(?:创新|研发|算力补贴)|"
        r"(?:创新|研发)(?:部门|企业|行业)(?:和|与|及|、)生产|"
        r"补[贴助](?:给)?(?:生产|两(?:个)?部门)|生产部门也(?:获得|享受)补贴|"
        r"production (?:compute|computing|and innovation|and research|subsid)|innovation and production",
        other,
        re.IGNORECASE,
    ):
        raise SpecError(
            "unsupported_policy",
            "question",
            "仅支持创新算力补贴和家庭当期定额税，请核对补贴对象与筹资方式。",
        )
    if not financing and re.search(
        r"融资|筹资|资金来源|财政来源|谁出钱|谁买单|\b(?:financ|fund)(?:e[ds]?|ing|ed|s)?\b",
        question,
        re.IGNORECASE,
    ):
        raise SpecError(
            "ambiguous_financing",
            "question",
            "请明确是否向家庭征收当期定额税。其他筹资方式需另建模型。",
        )
    evidence = {}
    for key, pattern in {
        "target": r"(?:创新|研发)[^，。？,?]{0,20}?(?:算力|计算资源)|(?:innovation|r&d|research).{0,32}?comput(?:e|ing)",
        "financing": _LUMP_SUM.pattern,
        "comparison": r"无政策市场|无补贴市场|零补贴(?:市场)?|zero[- ]subsidy|no subsidy",
        "welfare": r"(?:对数消费|消费的对数)(?:减去?|扣除)隐私成本|log consumption (?:less|minus) privacy cost",
    }.items():
        if match := re.search(pattern, question, re.IGNORECASE):
            evidence[key] = match[0]
    sharing = None
    for criterion, pattern in _SHARING.items():
        if match := re.search(pattern, question, re.IGNORECASE):
            if sharing:
                raise SpecError(
                    "ambiguous_sharing",
                    "question",
                    "请指定一个共享标准，选择共享量增加或更接近社会最优。",
                )
            sharing = criterion
            evidence["sharing"] = match[0]
    return sharing, evidence


def _rate_evidence(text: str, match: re.Match) -> str:
    """A percentage needs an adjacent subsidy phrase, not just one in the question."""
    left, right = text[: match.start()], text[match.end() :]
    prefix = re.search(
        r"(?:补[贴助](?:给)?(?:(?:创新|研发)(?:部门|企业|行业)?)?(?:使用|购买|采购)?的?"
        r"(?:算力|计算资源)?(?:采购|使用)?(?:支出|费用|成本|账单|投入)?(?:的|为|是|占)?|"
        r"\bsubsid(?:y|ies|i[sz](?:e|es|ing))(?:\s+(?:of|at|is))?)\s*$",
        left,
        re.IGNORECASE,
    )
    if prefix and not growth_plan.ambiguous_rate_prefix(left[: prefix.start()]):
        return prefix[0] + match[0]
    suffix = re.match(
        r"\s*(?:的?(?:(?:创新|研发)(?:部门)?)?(?:算力|计算资源)?(?:支出|成本|费用)?"
        r"(?:给予|提供)?(?:财政)?补[贴助]|(?:(?:innovation|r&d)\s+)?(?:comput(?:e|ing)\s+)?subsid(?:y|ies)\b)",
        right,
        re.IGNORECASE,
    )
    if suffix and not growth_plan.ambiguous_rate_prefix(left):
        return match[0] + suffix[0]
    raise SpecError(
        "ambiguous_rate", "question", f"无法确定“{match[0]}”对应的量。请写明补贴率或模型参数名。"
    )


@dataclass(frozen=True)
class _Intent:
    question: str
    rate: float | None
    parameters: dict
    sharing: str | None
    evidence: dict


def _specified(question: str, *, legacy: bool = False) -> _Intent:
    """Extract explicit coordinates without reusing a parameter as a subsidy."""
    question = _question(question)
    if not legacy and (
        # A contemporaneous lump-sum tax alone does not date the subsidy.
        growth_plan.mentions_schedule(_LUMP_SUM.sub(" ", question))
        or re.search(
            r"长期|短期|知识积累|增长率|跨期|预告|第\s*\d+\s*期|"
            r"\b(?:(?:long|short)[- ](?:run|term)|knowledge accumulation|growth rate|"
            r"temporary|temporarily|period\s+\d+|\d+\s+periods?)\b",
            question,
            flags=re.IGNORECASE,
        )
    ):
        raise SpecError(
            "dynamic_question",
            "question",
            "该问题涉及政策时序或增长。请用 plan-growth 拟定时间表，或在 /paths 查看知识积累模型。",
        )
    remaining = question.casefold() if legacy else question
    sharing, evidence = (None, {}) if legacy else _assumption_evidence(question)
    assign = r"(?:=|＝|为|是|取|设为|is)" if legacy else r"(?:=|＝|为|是|取|设为|is|of|at|:|：)?"
    unit = r"[%％]" if legacy else r"[%％]|percent(?![a-z])"
    end = r"(?![a-z0-9_./]|\s*/)" if legacy else r"(?![a-z0-9_/]|\.[0-9]|\s*/)"
    flags = 0 if legacy else re.IGNORECASE
    overrides = {}
    rates = []
    for key, label in (_LABELS if legacy else _PLAN_LABELS).items():
        pattern = re.compile(
            rf"(?<![a-z0-9_])(?:{label})\s*{assign}\s*({_NUMBER}){end}(?:\s*({unit}))?",
            flags,
        )
        for match in pattern.finditer(remaining):
            value = rational(re.sub(r"\s+", "", match[1]), "question", digits=400)
            if match[2]:
                value /= 100
            if key == "rate":
                if not legacy and growth_plan.ambiguous_rate_prefix(remaining[: match.start()]):
                    raise SpecError(
                        "ambiguous_rate",
                        "question",
                        "请指定补贴率水平，避免将政策变动或目标增幅当作补贴率。",
                    )
                rates.append(value)
            elif key in overrides:
                raise SpecError(
                    "ambiguous_parameter", "question", f"{key} 有多项取值，请在研究计划中分别列出。"
                )
            else:
                overrides[key] = value
            evidence[key] = match[0]
        # Do not let the words on either side of a consumed assignment meet.
        remaining = pattern.sub(" " if legacy else "\x00", remaining)

    # Disallow unknown or broken assignments instead of guessing which
    # parameter they refer to, and never take just the denominator of a fraction.
    if re.search(r"[=＝]", remaining):
        raise SpecError("unsupported_parameter", "question", "请用模型参数名和完整数值指定参数。")
    percent = re.compile(rf"(?<![a-z0-9_./+-])({_NUMBER})\s*(?:{unit})", flags)
    for match in percent.finditer(remaining):
        if not legacy:
            evidence["rate"] = _rate_evidence(remaining, match)
        rates.append(rational(re.sub(r"\s+", "", match[1]), "question", digits=400) / 100)
    rest = percent.sub("", remaining)
    if len(rates) > 1 or re.search(unit, rest, flags):
        raise SpecError(
            "ambiguous_rate", "question", "请只指定一个关注补贴率，其余取值在计划的 rates 中设置。"
        )
    if not legacy and re.search(
        r"(?:补[贴助](?:率|比例)?|subsidy(?: rate)?)\s*(?:为|是|of|at)?\s*\.?[0-9]",
        rest,
        re.IGNORECASE,
    ):
        raise SpecError("ambiguous_rate", "question", "请写明补贴率，例如 25% 或补贴率=0.25。")
    focus = policy.policy_rate(rates[0]) if rates else None
    if focus == 0:
        raise SpecError("invalid_rate", "question", "关注补贴率必须为正。无政策基准已自动包含。")
    if overrides:
        parsed = dc.Parameters(**overrides)
        overrides = {k: getattr(parsed, k) for k in overrides}
    return _Intent(question, focus, overrides, sharing, evidence)


def _provenance(intent: _Intent, assumptions: dict, base: dc.Parameters, focus: float) -> list:
    def field(path, key, label, value):
        evidence = intent.evidence.get(key, "")
        return {
            "path": path,
            "label": label,
            "value": value,
            "source": "explicit" if evidence else "default",
            "evidence": evidence,
        }

    return [
        field("focus_rate", "rate", "关注补贴率", focus),
        *(field(f"assumptions.{k}", k, QUESTIONS[k][0], v) for k, v in assumptions.items()),
        *(
            field(f"model.parameters.{k}", k, name, getattr(base, k))
            for k, name in _PARAMETER_NAMES.items()
        ),
    ]


def plan_research(question: str) -> dict:
    intent = _specified(question)
    focus = 0.25 if intent.rate is None else intent.rate
    base = dc.Parameters(**intent.parameters)
    alternatives = [
        {"eta1": a, "eta2": b}
        for a, b in ((0.2, 0.8), (0.9, 0.1))
        if (a, b) != (base.eta1, base.eta2)
    ]
    assumptions = dict(ASSUMPTIONS)
    if intent.sharing:
        assumptions["sharing"] = intent.sharing
    questions = [
        {
            "key": k,
            "label": label,
            "proposal": (
                "共享量高于无政策市场。"
                if k == "sharing" and assumptions[k] == "higher_quantity"
                else proposal
            ),
        }
        for k, (label, proposal) in QUESTIONS.items()
    ]
    return {
        "status": "needs_confirmation",
        "questions": questions,
        "provenance": _provenance(intent, assumptions, base, focus),
        "plan": {
            "question": intent.question,
            "assumptions": assumptions,
            "confirmed": False,
            "model": base.to_dict(),
            "focus_rate": focus,
            "rates": sorted({*(i / 20 for i in range(20)), focus}),
            "alternative_elasticities": alternatives,
        },
    }


def validate_assumptions(raw: dict, path="plan.assumptions"):
    fields(raw, path, tuple(ASSUMPTIONS))
    for k, v in ASSUMPTIONS.items():
        allowed = SHARING if k == "sharing" else (v,)
        if raw[k] not in allowed:
            raise SpecError("unsupported_assumption", f"{path}.{k}", f"Choose from {allowed}.")


def _validate(plan: dict, *, legacy: bool = False):
    fields(
        plan,
        "plan",
        (
            "question",
            "assumptions",
            "confirmed",
            "model",
            "focus_rate",
            "rates",
            "alternative_elasticities",
        ),
    )
    intent = _specified(plan["question"], legacy=legacy)
    validate_assumptions(plan["assumptions"])
    if plan["confirmed"] is not True:
        raise SpecError(
            "confirmation_required", "plan.confirmed", "请先核对补贴、税收、福利和参照假设并确认。"
        )
    base = dc.parse_spec(plan["model"])
    focus = policy.policy_rate(plan["focus_rate"])
    if intent.sharing and intent.sharing != plan["assumptions"]["sharing"]:
        raise SpecError(
            "question_mismatch",
            "plan.assumptions.sharing",
            "共享标准与问题中明确指定的口径不同，请同步修改问题或标准。",
        )
    if intent.rate is not None and intent.rate != focus:
        raise SpecError(
            "question_mismatch",
            "plan.focus_rate",
            "关注补贴率与问题中写明的百分比不同，请同步修改问题或参数。",
        )
    for key, value in intent.parameters.items():
        if getattr(base, key) != value:
            raise SpecError(
                "question_mismatch",
                f"plan.model.parameters.{key}",
                "参数与问题中的数值不同，请同步修改问题或参数。",
            )
    raw = plan["rates"]
    if not isinstance(raw, list) or not 2 <= len(raw) <= MAX_RATES:
        raise SpecError("invalid_grid", "plan.rates", f"Supply 2–{MAX_RATES} rates.")
    rates = []
    for i, item in enumerate(raw):
        value = dc.number(item, f"plan.rates[{i}]")
        if not 0 <= value < 1 or (i == 0 and value != 0) or (rates and value <= rates[-1]):
            raise SpecError(
                "invalid_rate", f"plan.rates[{i}]", "Begin at 0 and strictly increase below 1."
            )
        rates.append(value)
    if not focus or focus not in rates:
        raise SpecError("invalid_rate", "plan.focus_rate", "Choose a positive rate on the grid.")
    alternatives = plan["alternative_elasticities"]
    if not isinstance(alternatives, list) or len(alternatives) > MAX_ALTERNATIVES:
        raise SpecError(
            "invalid_grid",
            "plan.alternative_elasticities",
            f"Allow at most {MAX_ALTERNATIVES} pairs.",
        )
    cases = [base]
    for i, pair in enumerate(alternatives):
        path = f"plan.alternative_elasticities[{i}]"
        fields(pair, path, ("eta1", "eta2"))
        for k in pair:
            if not 0 < dc.number(pair[k], path + "." + k) < 1:
                raise SpecError(
                    "invalid_parameter", path + "." + k, "Elasticities must be in (0,1)."
                )
        case = replace(base, **pair)
        if case in cases:
            raise SpecError("duplicate_scenario", path, "Each elasticity pair must be distinct.")
        cases.append(case)
    return cases, rates, focus


def model_file(p: dc.Parameters, rate: float, assumptions: dict) -> dict:
    return {
        "kind": policy.KIND,
        "base": p.to_dict(),
        "rate": rate,
        "assumptions": dict(assumptions),
    }


def solve_model(model: dict, action: str, candidate=None) -> dict:
    fields(model, "model", ("kind", "base", "rate", "assumptions"))
    if model["kind"] != policy.KIND:
        raise SpecError(
            "unsupported_kind", "model.kind", "Use an innovation compute subsidy model."
        )
    validate_assumptions(model["assumptions"], "model.assumptions")
    p = dc.parse_spec(model["base"])
    rate = policy.policy_rate(model["rate"])
    if action == "validate_model":
        return {"valid": True, "model": model_file(p, rate, model["assumptions"])}
    if action == "compile_model":
        return {**policy.compile_policy(p, rate), "criteria": model["assumptions"]}
    if action == "verify_policy":
        return policy.verify(p, rate, candidate)
    row = policy.solve(p, rate)
    return {"candidate": row, "checks": policy.verify(p, rate, row)}


def _point(p, rate, base, planner, definition):
    row = policy.solve(p, rate)
    d, W = row["d"], row["W"]
    gap_gain = abs(base["d"] - planner["d"]) - abs(d - planner["d"])
    dd, dw = d - base["d"], W - base["W"]
    gain = gap_gain if definition == "closer_to_planner" else dd
    joint = False if min(gain, dw) < -SIGN_TOL else True if min(gain, dw) > SIGN_TOL else None
    r = row["delta_N"] / (p.N + row["delta_N"])
    # This index gives the sign of the derivative, not its magnitude.
    slope = (1 - rate) * p.eta2 * (1 - r) * p.chi_c * row["K_c1"] - row["L_s"]
    return {
        "status": "verified",
        "solution": row,
        "delta_d": dd,
        "delta_W": dw,
        "gap_gain": gap_gain,
        "sharing_slope": slope,
        "joint": joint,
        "branch": "interior",
        **{
            k: row[k]
            for k in (
                "rate",
                "d",
                "W",
                "tax",
                "subsidy",
                "government_balance",
                "residual",
                "kappa",
                "K_c2",
            )
        },
    }


def _crossings(points, evaluate):
    boundaries, unresolved = [], []
    for metric in ("delta_W", "delta_d", "gap_gain", "sharing_slope"):
        last = None
        for point in points:
            if point["status"] != "verified":
                last = None
                continue
            if abs(point[metric]) <= SIGN_TOL:
                continue
            if last and (last[metric] > 0) != (point[metric] > 0):
                lo, hi = last, point
                try:
                    while hi["rate"] - lo["rate"] > ROOT_WIDTH:
                        mid = evaluate((lo["rate"] + hi["rate"]) / 2)
                        if mid[metric] == 0:
                            lo = hi = mid
                            break
                        if (mid[metric] > 0) == (lo[metric] > 0):
                            lo = mid
                        else:
                            hi = mid
                    boundaries.append(
                        {
                            "metric": metric,
                            "estimate": (lo["rate"] + hi["rate"]) / 2,
                            "lower": lo["rate"],
                            "upper": hi["rate"],
                            "width": hi["rate"] - lo["rate"],
                            "from_sign": 1 if last[metric] > 0 else -1,
                        }
                    )
                except SpecError as exc:
                    unresolved.append(
                        {
                            "metric": metric,
                            "lower": lo["rate"],
                            "upper": hi["rate"],
                            "error": exc.to_dict(),
                        }
                    )
            last = point
    return boundaries, unresolved


def _branch_checks(points):
    """Measure proximity to admissible boundaries without bridging failed solves."""
    observed, minima, switches, gaps = [], {}, [], []
    for item in points:
        if item["status"] != "verified":
            continue
        if item["branch"] not in observed:
            observed.append(item["branch"])
        z = item["solution"]
        margins = {
            "storage_labor_share": z["L_s"],
            "compute_labor_share": z["L_c"],
            "production_compute_share": z["K_c1"] / z["K_c"],
            "innovation_compute_share": z["K_c2"] / z["K_c"],
            "innovation_net_price_ratio": z["p_Kc2"] / z["p_Kc"],
        }
        for k, margin in margins.items():
            if k not in minima or margin < minima[k]["value"]:
                minima[k] = {"value": margin, "rate": item["rate"]}
    for left, right in pairwise(points):
        interval = {"lower": left["rate"], "upper": right["rate"]}
        if left["status"] != "verified" or right["status"] != "verified":
            gaps.append(interval)
        elif left["branch"] != right["branch"]:
            switches.append({**interval, "from": left["branch"], "to": right["branch"]})
    return {
        "observed": observed,
        "minimum_margins": minima,
        "switches": switches,
        "unresolved_intervals": gaps,
        "scope": "Verified grid points only. No exogenous capacity. Full subsidy is outside this model.",
    }


def _series(p, rates, definition):
    meta = {"eta1": p.eta1, "eta2": p.eta2, "model": p.to_dict()}
    try:
        base = dc.solve(p, "market")
        planner = dc.solve(p, "planner")
        zero = policy.solve(p, 0)
    except SpecError as exc:
        # Comparisons require both the planner and the unchanged market.
        # An unresolved control should not erase other elasticity pairs.
        error = exc.to_dict()
        points = [{"rate": r, "status": "unsolved", "error": error} for r in rates]
        return {
            **meta,
            "baseline": None,
            "planner": None,
            "zero_recovery": {"valid": False, "error": error},
            "points": points,
            "crossings": [],
            "unresolved_intervals": [],
            "branch_checks": _branch_checks(points),
        }
    differences = {k: abs(zero[k] - base[k]) for k in (*dc.QUANTITIES, *dc.PRICES)}
    valid = all(
        gap <= dc.TOL * max(float(k in ("log_c", "W")), abs(base[k]), abs(zero[k]))
        for k, gap in differences.items()
    )
    if not valid or zero["subsidy"] or zero["tax"]:
        raise SpecError(
            "zero_policy_mismatch",
            "plan.model",
            "Zero subsidy did not recover the original market.",
        )

    def evaluate(rate):
        return _point(p, rate, zero, planner, definition)

    points = []
    for rate in rates:
        try:
            points.append(evaluate(rate))
        except SpecError as exc:
            points.append({"rate": rate, "status": "unsolved", "error": exc.to_dict()})
    crossings, unresolved = _crossings(points, evaluate)
    return {
        **meta,
        "baseline": base,
        "planner": planner,
        "zero_recovery": {
            "valid": valid,
            "max_difference": max(differences.values()),
            "differences": differences,
        },
        "points": points,
        "crossings": crossings,
        "unresolved_intervals": unresolved,
        "branch_checks": _branch_checks(points),
    }


def _witness(p, series, row):
    return {
        "model": p.to_dict(),
        "rate": row["rate"],
        "baseline": series["baseline"],
        "planner": series["planner"],
        "policy": row["solution"],
        "checks": {
            "policy": policy.verify(p, row["rate"], row["solution"]),
            "baseline": dc.verify(p, "market", series["baseline"]),
            "planner": dc.verify(p, "planner", series["planner"]),
        },
    }


def _focus_answer(series: list, index: int) -> dict:
    """Compare a single rate across cases, independently of the rest of the grid."""
    points = [case["points"][index] for case in series]
    paths = [f"series[{i}].points[{index}]" for i in range(len(points))]
    main = points[0]
    rate = main["rate"]
    percent = format((Decimal(str(rate)) * 100).normalize(), "f")
    joint = main.get("joint")
    status, verdict = {
        True: ("improved", "共享和福利同时改善"),
        False: ("not_improved", "共享和福利未同时改善"),
        None: (
            "undetermined",
            "该点未求解，结论待定" if main["status"] == "unsolved" else "变化接近容差，结论待定",
        ),
    }[joint]
    primary = f"补贴率为 {percent}% 时，主设定下{verdict}。"
    improved = sum(p.get("joint") is True for p in points)
    rejected = sum(p.get("joint") is False for p in points)
    unknown = len(points) - improved - rejected
    scenarios = (
        f"同一补贴率下共 {len(points)} 组弹性，{improved} 组同时改善，"
        f"{rejected} 组未同时改善，{unknown} 组待定。"
    )
    return {
        "rate": rate,
        "text": primary + scenarios,
        "primary": {"status": status, "joint": joint, "text": primary, "based_on": paths[0]},
        "scenarios": {
            "total": len(points),
            "improved": improved,
            "not_improved": rejected,
            "undetermined": unknown,
            "text": scenarios,
            "based_on": paths,
        },
    }


def run(plan: dict, *, legacy: bool = False) -> dict:
    cases, rates, focus = _validate(plan, legacy=legacy)
    definition = plan["assumptions"]["sharing"]
    series = []
    findings = []
    example = counterexample = None
    verified = improvements = rejected = 0
    for index, p in enumerate(cases):
        result = _series(p, rates, definition)
        series.append(result)
        for i, row in enumerate(result["points"]):
            if row["status"] != "verified":
                if row["rate"] == focus:
                    findings.append(
                        {
                            "text": f"弹性 ({p.eta1:g}, {p.eta2:g}) 的关注点未求解，请检查参数尺度。",
                            "based_on": f"series[{index}].points[{i}]",
                            "assumptions": list(ASSUMPTIONS),
                            "evidence": "undetermined",
                        }
                    )
                continue
            verified += 1
            if not row["rate"]:
                continue
            if row["joint"] is True:
                improvements += 1
                if example is None:
                    example = _witness(p, result, row)
            if row["joint"] is False:
                rejected += 1
                if counterexample is None:
                    counterexample = _witness(p, result, row)
            if row["rate"] == focus:
                verdict = {
                    True: "两项目标同时改善",
                    False: "未能同时改善",
                    None: "变化接近容差，结论未定",
                }[row["joint"]]
                text = (
                    f"弹性 ({p.eta1:g}, {p.eta2:g})，补贴率为 {focus * 100:.6g}% 时，"
                    f"共享量变化 {row['delta_d']:+.6f}，与最优值的距离变化 {-row['gap_gain']:+.6f}，"
                    f"福利变化 {row['delta_W']:+.6f}。{verdict}。"
                )
                findings.append(
                    {
                        "text": text,
                        "based_on": f"series[{index}].points[{i}]",
                        "assumptions": list(ASSUMPTIONS),
                        "evidence": "numerically_verified",
                    }
                )
        for j, change in enumerate(result["crossings"]):
            if change["metric"] == "delta_W":
                findings.append(
                    {
                        "text": f"弹性 ({p.eta1:g}, {p.eta2:g}) 的福利差在补贴率 {change['estimate']:.4%} 附近变号。",
                        "based_on": f"series[{index}].crossings[{j}]",
                        "assumptions": list(ASSUMPTIONS),
                        "evidence": "bracketed",
                    }
                )
    total = len(cases) * len(rates)
    positive = total - len(cases)
    if example and counterexample:
        answer = "有些设定能同时改善共享和福利，也有设定不能。"
    elif example:
        answer = "找到同时改善共享和福利的设定。"
    elif rejected == positive:
        answer = "本次扫描的正补贴率中，没有同时改善共享和福利的设定。"
    else:
        answer = "尚未找到同时改善的设定，仍有未求解或接近容差的样本。"
    model = model_file(cases[0], focus, plan["assumptions"])
    return {
        "question": plan["question"],
        "focus_rate": focus,
        **({} if legacy else {"focus_answer": _focus_answer(series, rates.index(focus))}),
        "assumptions": dict(plan["assumptions"]),
        "model": model,
        "compiled": solve_model(model, "compile_model"),
        "summary": {
            "attempted": total,
            "verified": verified,
            "joint_improvements": improvements,
            "positive_rates": positive,
            "joint_rejections": rejected,
            "undetermined_positive": positive - improvements - rejected,
            "unsolved": total - verified,
            "scope": "finite_grid",
            "sign_tolerance": SIGN_TOL,
            "root_width": ROOT_WIDTH,
        },
        "series": series,
        "answer": {
            "text": answer,
            "quantifier": "exists_positive_grid_rate",
            "status": "witness"
            if example
            else "no_witness_in_grid"
            if rejected == positive
            else "undetermined",
            "assumptions": list(ASSUMPTIONS),
            "based_on": ["series", "witness", "counterexample"],
        },
        "claim": {
            "quantifier": "forall_positive_grid_rates",
            "comparison": "same_parameters_zero_subsidy",
            "sharing": definition,
            "welfare": "delta_W > 0",
            "status": "counterexample"
            if counterexample
            else "no_counterexample_in_grid"
            if improvements == total - len(cases)
            else "undetermined",
        },
        "findings": findings,
        "witness": example,
        "counterexample": counterexample,
        "open_questions": [
            "福利交点是否唯一？网格之间是否还有其他符号变化？",
            "若改用扭曲性税收、允许转售或存在容量上限，结论如何变化？",
            "各弹性取值能否得到独立的经验支持？",
        ],
    }
