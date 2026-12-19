"""A scoped, confirmation-first research workflow for innovation compute subsidies."""

from __future__ import annotations

import re
from dataclasses import replace
from itertools import pairwise

from . import data_compute as dc
from . import policy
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


def _specified(question: str) -> tuple[str, float | None, dict]:
    """Extract explicit coordinates without reusing a parameter as a subsidy."""
    question = _question(question)
    remaining = question.casefold()
    overrides = {}
    rates = []
    for key, label in _LABELS.items():
        pattern = re.compile(
            rf"(?<![a-z0-9_])(?:{label})\s*(?:=|＝|为|是|取|设为|is)\s*"
            rf"({_NUMBER})(?![a-z0-9_./]|\s*/)(?:\s*([%％]))?"
        )
        for match in pattern.finditer(remaining):
            value = rational(re.sub(r"\s+", "", match[1]), "question", digits=400)
            if match[2]:
                value /= 100
            if key == "rate":
                rates.append(value)
            elif key in overrides:
                raise SpecError(
                    "ambiguous_parameter", "question", f"{key} 有多项取值，请在研究计划中分别列出。"
                )
            else:
                overrides[key] = value
        remaining = pattern.sub(" ", remaining)

    # Disallow unknown or broken assignments instead of guessing which
    # parameter they refer to, and never take just the denominator of a fraction.
    if re.search(r"[=＝]", remaining):
        raise SpecError("unsupported_parameter", "question", "请用模型参数名和完整数值指定参数。")
    percent = re.compile(rf"(?<![a-z0-9_./+-])({_NUMBER})\s*[%％]")
    for match in percent.finditer(remaining):
        rates.append(rational(re.sub(r"\s+", "", match[1]), "question", digits=400) / 100)
    if len(rates) > 1 or re.search(r"[%％]", percent.sub("", remaining)):
        raise SpecError(
            "ambiguous_rate", "question", "请只指定一个关注补贴率，其余取值在计划的 rates 中设置。"
        )
    focus = policy.policy_rate(rates[0]) if rates else None
    if focus == 0:
        raise SpecError("invalid_rate", "question", "关注补贴率必须为正。无政策基准已自动包含。")
    if overrides:
        parsed = dc.Parameters(**overrides)
        overrides = {k: getattr(parsed, k) for k in overrides}
    return question, focus, overrides


def plan_research(question: str) -> dict:
    question, specified_rate, overrides = _specified(question)
    focus = 0.25 if specified_rate is None else specified_rate
    base = dc.Parameters(**overrides)
    alternatives = [
        {"eta1": a, "eta2": b}
        for a, b in ((0.2, 0.8), (0.9, 0.1))
        if (a, b) != (base.eta1, base.eta2)
    ]
    assumptions = dict(ASSUMPTIONS)
    if re.search(
        r"(增加|提高|提升|扩大|促进)(数据)?共享(量|规模)|more data|increase data sharing",
        question.casefold(),
    ):
        assumptions["sharing"] = "higher_quantity"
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
        "plan": {
            "question": question,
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


def _validate(plan: dict):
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
    _, requested, overrides = _specified(plan["question"])
    validate_assumptions(plan["assumptions"])
    if plan["confirmed"] is not True:
        raise SpecError(
            "confirmation_required", "plan.confirmed", "请先核对补贴、税收、福利和参照假设并确认。"
        )
    base = dc.parse_spec(plan["model"])
    focus = policy.policy_rate(plan["focus_rate"])
    if requested is not None and requested != focus:
        raise SpecError(
            "question_mismatch",
            "plan.focus_rate",
            "关注补贴率与问题中写明的百分比不同，请同步修改问题或参数。",
        )
    for key, value in overrides.items():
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


def run(plan: dict) -> dict:
    cases, rates, focus = _validate(plan)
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
