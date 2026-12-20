"""Local question intake and explicit, replayable review of modelling assumptions."""

from __future__ import annotations

import json
import re
import unicodedata
from copy import deepcopy

from . import catalog, growth_plan, olg, policy_plan, research, system
from .controls import lifetime
from .model import SpecError, fields, rational

QUESTION = {"type": "string", "minLength": 1, "maxLength": 1500}
ASSUMPTIONS = {
    "financing": "pay_as_you_go",
    "start": 0,
    "permanent": True,
    "welfare": "consumption_equivalent",
}
CONFIRM = {
    "financing": "是否采用现收现付，缴费当期全额转给退休者？",
    "start": "改革从第 0 期开始，初始资本和初代退休者既有资产相同吗？",
    "permanent": "是否在两套制度中均采用永久不变的缴费率与完全预见？",
    "welfare": "是否用消费等价变化衡量受益，初代老人只比较剩余消费？",
}
REVIEW = system._object(
    ("model", "assumptions", "confirmed"),
    model=olg.MODEL_SCHEMA,
    assumptions=system._object(
        tuple(ASSUMPTIONS), **{k: {"const": v} for k, v in ASSUMPTIONS.items()}
    ),
    confirmed={"const": True},
)
_RATE = r"(?<![\d./+-])(?:\d+\s*/\s*\d+|(?:\d+(?:\.\d+)?|\.\d+)(?:\s*%|\s*percent\b)?)(?!\d|[./]\d)"
_PAIR = re.compile(
    r"(?:(?:从|由|from)\s*)?("
    + _RATE
    + r")\s*(?:永久|permanently)?\s*(?:提[高升]至?|提高到|降(?:低)?到|降至|调高(?:到|至)?|上调(?:到|至)?|下调(?:到|至)?|改(?:为|成)|升(?:到|至)|至|到|→|->|to\b|升为|降为)\s*("
    + _RATE
    + r")",
    re.IGNORECASE,
)
_PENSION = re.compile(
    r"养老金|养老保险|现收现付|缴费率|交费率|pensions?|social security|payroll tax|pay[- ]as[- ]you[- ]go|\bpayg\b",
    re.IGNORECASE,
)
_UNSUPPORTED = (
    (
        r"分(?:阶[段]|步|期|年|批)|逐(?:年|期|步)|渐进|过渡(?:期|方案)|phas(?:e|ed|ing)[ -]?(?:in|out)?|gradual|staggered|in stages",
        "分阶段改变缴费率需要带政策日历的代际模型。",
    ),
    (
        r"发(?:行)?(?:政府|国)?债|举债|政府借款|债务融资|借债|赤字|bonds?|debt|borrowing|deficit",
        "发债筹资需要政府跨期预算与偿债规则。",
    ),
    (
        r"基金积累|完全积累|个人账户|资本化|fully[ -]funded|individual accounts?",
        "积累制需要养老金资产账户和资产回报规则。",
    ),
    (
        r"临时|暂时|持续\s*(?:\d+|[一二三四五六七八九十两]+)\s*期|仅实施|退出|恢复原|temporar|for\s+\d+\s+(?:periods?|years?)|sunset",
        "临时改革需要明确退出后的缴费与给付路径。",
    ),
    (
        r"延迟退休|退休年龄|寿命|生存概率|retirement age|survival probability|longevity|劳动供给|工时|labor supply",
        "现有两期模型固定劳动供给和退休年龄，不包含寿命风险。",
    ),
    (
        r"社会总福利|代际加权|social welfare|aggregate welfare",
        "比较社会总福利还需指定代际权重和社会福利函数。",
    ),
)
_DEFERRAL = re.compile(
    r"(?:第\s*([\d一二三四五六七八九十两]+)\s*期\s*(?:起|开始|生效|实施|推行)|(?:延后|推迟|等到)\s*(\d+)|(?:start(?:ing|s)?|effective|beginning|from(?=\s+(?:period|t\s*=)))\s+(?:in\s+|at\s+)?(?:period\s+|t\s*=\s*)?(\d+)(?![\d.%/]))",
    re.IGNORECASE,
)


def _rate(token):
    t = re.sub(r"\s+", "", token.lower()).replace("percent", "%")
    q = rational(t.removesuffix("%"), "question")
    if t.endswith("%"):
        q /= 100
    if not 0 <= q < 1:
        raise SpecError(
            "invalid_rate", "question", "Use a percentage such as 10% or a rate in [0,1)."
        )
    return str(q)


def _sample(name):
    return catalog.search({"id": name})["example"]


def _pension(question, text):
    example = _sample("generations")
    model = deepcopy(example)
    params = model["parameters"]
    recommendations = {
        "id": "generations",
        "title": "Diamond 两期代际交叠模型",
        "reason": "比较初代退休者、改革后各出生队列和稳态代表代。劳动者当期缴费、退休后领取下一期给付，储蓄会改变未来工资与回报。",
    }
    scope = re.sub(
        r"(?:不|无须|无需|不通过|不靠|不采用|不考虑|不涉及)(?:发债(?:筹资)?|分阶段|延迟退休)|without (?:debt|bonds|borrowing)",
        "",
        text,
    )
    limits = [note for pattern, note in _UNSUPPORTED if re.search(pattern, scope)]
    if any(
        next(x for x in m.groups() if x is not None) != "0" for m in _DEFERRAL.finditer(text)
    ) or re.search(
        r"(?:次期|下期|明年|\d+\s*(?:期|年)后|[12]\d{3}年(?:起|实施)|next period|next year|delayed)",
        text,
    ):
        limits.append("当前养老金模板只支持从第 0 期起实施。")
    pair = [
        m
        for m in _PAIR.finditer(text)
        if any(re.search(r"%|percent|/|\.", value) for value in m.groups())
        and not re.search(
            r"(?:弹性|alpha|折旧率|人口增长率|利率)\s*(?:从|由|=)?\s*$", text[: m.start()]
        )
    ]
    params["baseline_tax"] = params["payroll_tax"] = None
    provenance = []
    if len(pair) > 1:
        limits.append("识别到多个变化区间，请拆分为一次永久改革。")
    elif pair:
        for k, s in zip(("baseline_tax", "payroll_tax"), pair[0].groups(), strict=True):
            if not re.search(r"%|percent|/|\.", s, re.IGNORECASE) and s != "0":
                continue
            params[k] = _rate(s)
            provenance.append(
                {"field": "parameters." + k, "source": "question", "token": s, "value": params[k]}
            )
    else:
        for k, pattern in (
            (
                "baseline_tax",
                r"(?:基准|原(?:来)?|当前|baseline|original)(?:政策|缴费率| rate)?\s*(?:是|为|=|is|of)?\s*",
            ),
            (
                "payroll_tax",
                r"(?:改革后|提(?:高|升)[到至]|上调[到至]|降至|new rate|reform rate|increase to|raise to)\s*(?:缴费率)?\s*(?:是|为|=|is|of)?\s*",
            ),
        ):
            if match := re.search(pattern + "(" + _RATE + ")", text):
                params[k] = _rate(match[1])
                provenance.append(
                    {
                        "field": "parameters." + k,
                        "source": "question",
                        "token": match[1],
                        "value": params[k],
                    }
                )
    if re.search(r"个百分点|percentage points?", text):
        limits.append("百分点是变化量，请把问题写成基准和改革后两个缴费率水平。")
    for key, word in (
        ("alpha", "α|alpha|资本产出弹性"),
        ("beta", "β|beta|贴现因子"),
        ("initial_capital", "k_?0|初始资本|initial capital"),
        ("productivity", "生产率|productivity"),
        ("population_growth", "人口增长率|population growth"),
        ("depreciation", "折旧率|depreciation"),
    ):
        if hit := re.search(
            r"(?:"
            + word
            + r")\s*(?:设为|为|是|=|is|of)\s*([+-]?(?:\d+/\d+|(?:\d+(?:\.\d+)?|\.\d+)\s*%?))",
            text,
        ):
            tok = hit[1].strip()
            q = rational(tok.removesuffix("%").strip(), "question")
            params[key] = str(q / 100 if tok.endswith("%") else q)
            provenance.append(
                {
                    "field": "parameters." + key,
                    "source": "question",
                    "token": tok,
                    "value": params[key],
                }
            )
    questions = [
        {"field": "parameters." + k, "text": label}
        for k, label in (
            ("baseline_tax", "基准缴费率是多少？"),
            ("payroll_tax", "改革后的缴费率是多少？"),
        )
        if params[k] is None
    ]
    status = "unsupported" if limits else ("needs_input" if questions else "needs_confirmation")
    questions.extend({"field": k, "text": v} for k, v in CONFIRM.items())
    return {
        "status": status,
        "question": question,
        "recommendation": recommendations,
        "questions": questions,
        "assumptions": dict(ASSUMPTIONS),
        "limitations": limits,
        "model": model,
        "provenance": provenance,
        "defaults": {
            "model": example,
            "assumptions": dict(ASSUMPTIONS),
            "source": "examples/generations.json",
        },
        "notes": ["未从问题提取的参数采用教学示例值，需核对后使用。模型期代表生命阶段。"],
    }


def _custom(question, text):
    # Only the arithmetic subset is translated. Validate it with the existing
    # restricted parser, never run text supplied by the questioner.
    match = re.search(
        r"(?:最大化|maximi[sz]e\b|max\s+)\s*(?:目标(?:函数)?\s*)?([^,，;；。?？]+)",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    expr = match[1].strip()
    tail = text[match.end() :].strip(" ,，;；。?？")
    tail = re.sub(
        r"^(?:约束(?:为|条件)?|满足|subject to|s\.t\.)\s*[:：]?\s*", "", tail, flags=re.IGNORECASE
    )
    constraints = [s.strip() for s in re.split(r"[,，;；]", tail) if s.strip()]
    variables = sorted(
        set(re.findall(r"(?<![\w.])[a-zA-Z][a-zA-Z_0-9]*", expr + " " + " ".join(constraints)))
        - set(system.alg.FUNCTIONS)
    )
    model = {
        "kind": system.KIND,
        "variables": [{"id": k, "initial": 1, "domain": "real"} for k in variables],
        "agents": [
            {
                "id": "decision",
                "controls": variables,
                "objective": expr,
                "constraints": [
                    {"id": f"rule{i}", "expression": s} for i, s in enumerate(constraints)
                ],
            }
        ],
        "equations": [],
        "source": "Translated from the question. Unassigned symbols are treated as private choices.",
    }
    try:
        system.parse(model)
    except SpecError:
        return None
    return model


def _handoff(question, text):
    draft = {
        "status": "handoff",
        "question": question,
        "model": None,
        "assumptions": {},
        "questions": [],
        "limitations": [],
        "recommendation": {
            "id": "unmatched",
            "title": "尚无匹配模板",
            "reason": "请说明决策主体、目标函数、约束、市场和反事实。",
        },
    }
    if model := _custom(question, unicodedata.normalize("NFKC", question)):
        draft.update(
            model=model,
            recommendation={
                "id": "economic_system",
                "title": "自定义决策草案",
                "reason": "已由目标与约束生成可编辑的单主体模型，可交给 compile 和 solve。",
            },
        )
        draft["limitations"].append(
            "请确认符号是控制变量还是参数，补充计价、产权和市场条件。当前草案只描述私人选择。"
        )
        return draft
    if re.search(r"补贴|补助|subsid", text):
        if growth_plan.mentions_schedule(text) or re.search(
            "知识|增长|研发|growth|research and development", text
        ):
            tool, fn = "plan_growth", growth_plan.plan
        elif re.search(r"组合|多个|劳动力|税收|融资|税率|portfolio|funding|labor", text):
            tool, fn = "plan_policies", policy_plan.plan
        else:
            tool, fn = "plan_research", research.plan_research
        try:
            result = fn(question)
        except SpecError as exc:
            draft.update(
                status="needs_input",
                limitations=[exc.message],
                questions=[{"field": exc.path, "text": exc.message}],
            )
            return draft
        draft.update(
            handoff=result,
            model=result.get("model"),
            recommendation={
                "id": tool,
                "title": "补贴政策草案",
                "reason": "请在 " + tool + " 的原工作流中核对目标和筹资条件。",
            },
        )
        return draft
    if len(text) <= 200:
        query = text.strip()
        items = catalog.search({"query": query, "category": "model"})["items"]
        if len(items) > 1:
            # Shared mechanism labels also match extensions of a model. Prefer
            # an unambiguous name or keyword, never the catalogue insertion order.
            exact = [
                i
                for i in items
                if query == i["id"] or query in (word.lower() for word in i["keywords"])
            ]
            named = [i for i in items if query in i["title"].lower()]
            items = exact or named or items
        if len(items) > 1:
            choices = "、".join(i["title"] for i in items[:5])
            draft.update(
                status="needs_input",
                recommendation={
                    "id": "ambiguous",
                    "title": "有多个可选模型",
                    "reason": "这些模型共享部分机制，请先核对政策变化和研究对象。",
                },
                questions=[{"field": "model", "text": f"请说明要用哪个模型，例如{choices}。"}],
            )
            return draft
        if len(items) == 1:
            item = items[0]
            draft.update(
                model=_sample(item["id"]),
                recommendation={
                    "id": item["id"],
                    "title": item["title"],
                    "reason": item["summary"],
                },
            )
            draft["limitations"].append(
                "这是待核对的模型库示例。题中未匹配的参数和机制需手动填写。"
            )
            return draft
    draft["status"] = "unsupported"
    draft["limitations"] = [
        "没有足够信息确定可执行的模型。可给出“最大化 -(x-2)**2，约束 x <= 1”一类显式目标。"
    ]
    return draft


def draft(question):
    if (
        not isinstance(question, str)
        or not question.strip()
        or len(question) > 1500
        or not question.isprintable()
    ):
        raise SpecError(
            "invalid_question",
            "question",
            "Give a single research question up to 1500 printable characters.",
        )
    text = unicodedata.normalize("NFKC", question).lower()
    return _pension(question, text) if _PENSION.search(text) else _handoff(question, text)


def _edits(default, final):
    rows = []
    for key, old, new in [
        ("periods", default["periods"], final["periods"]),
        *[("parameters." + k, default["parameters"][k], v) for k, v in final["parameters"].items()],
    ]:
        if old is None or rational(old, key, digits=400) != rational(new, key, digits=400):
            rows.append({"field": key, "before": old, "after": new})
    return rows


def run(question, review):
    plan = draft(question)
    if (
        plan["status"] not in ("needs_confirmation", "needs_input")
        or plan["recommendation"]["id"] != "generations"
    ):
        raise SpecError(
            "unsupported_question",
            "question",
            "This question has no executable permanent PAYG draft. Review the stated limits.",
        )
    fields(review, "review", ("confirmed", "assumptions", "model"))
    if review["confirmed"] is not True:
        raise SpecError(
            "confirmation_required", "review.confirmed", "Review and confirm all four assumptions."
        )
    actual = fields(review["assumptions"], "review.assumptions", tuple(ASSUMPTIONS))
    for k, value in ASSUMPTIONS.items():
        if type(actual[k]) is not type(value) or actual[k] != value:
            raise SpecError(
                "unsupported_assumption",
                "review.assumptions." + k,
                "This assumption requires a different pension model.",
            )
    raw = fields(review["model"], "review.model", ("kind", "periods", "parameters"))
    fields(raw["parameters"], "review.model.parameters", olg.PARAMETERS)
    for key in ("baseline_tax", "payroll_tax"):
        if raw["parameters"][key] is None:
            raise SpecError(
                "missing_rate",
                "review.model.parameters." + key,
                "Supply both policy levels before confirmation.",
            )
    parsed = olg.parse(raw)
    final = parsed.to_dict()
    edits = _edits(plan["model"], final)
    compiled = olg.compile_problem(parsed)
    solution = olg.solve(parsed)
    control = lifetime.audit(final, solution["candidate"])
    if not control["valid"]:
        raise SpecError(
            "lifetime_mismatch",
            control["condition"],
            "Present-value demands disagree with the reported allocation.",
        )
    diff = solution["candidate"]["comparison"]

    def row(label, res):
        return {
            "label": label,
            "delta_W": res["delta_W"],
            "consumption_equivalent": res["consumption_equivalent"],
        }

    rows = [
        row("初代退休者", diff["initial_old"]),
        *(row(f"第 {x['birth']} 期出生", x) for x in diff["cohorts"]),
        row("稳态代表代", diff["steady"]),
    ]
    return {
        "status": "verified",
        "question": question,
        "recommendation": plan["recommendation"],
        "defaults": plan["defaults"],
        "provenance": plan["provenance"],
        "draft_model": plan["model"],
        "assumptions": actual,
        "confirmed": True,
        "edits": edits,
        "model": final,
        "compiled": compiled,
        "solution": solution,
        "lifetime_check": control,
        "rows": rows,
        "scope": "Numerical equilibrium and lifetime controls. No aggregate welfare, permanent policy only.",
    }


def render(result):
    from html import escape

    from .analysis_report import csv_text, page, table
    from .path_report import render as path_render

    source = result["compiled"]["equations"]
    changes = result["edits"]
    body = f"<p>{escape(result['recommendation']['reason'])}</p><h2>已确认的政策</h2>"
    params = result["model"]["parameters"]
    body += f"<p>工资缴费率从 {escape(str(params['baseline_tax']))} 改为 {escape(str(params['payroll_tax']))}。两种制度均自第 0 期起永久实行，现收现付，家庭完全预见。初代老人的福利仅计剩余消费，其余队列比较整个人生。</p>"
    rows = result["rows"]
    body += "<h2>哪一代受益？</h2>" + table(
        ("人群", "效用变化", "消费等价变化"),
        [
            (x["label"], format(x["delta_W"], "+.7g"), format(x["consumption_equivalent"], "+.5%"))
            for x in rows
        ],
    )
    body += '<p class="note">正值表示受益。各行不可加总为社会福利。数值通过两条均衡路径与家庭一生预算的交叉核对，未做实证校准。</p>'
    body += "<h2>从原话到最终模型</h2>" + table(
        ("原话识别", "原词", "数值"),
        [(x["field"], x["token"], x["value"]) for x in result["provenance"]],
    )
    if changes:
        body += table(
            ("人工修改", "草案", "确认值"), [(x["field"], x["before"], x["after"]) for x in changes]
        )
    else:
        body += "<p>确认时未修改模型数值。</p>"
    body += (
        "<details><summary>方程及出处</summary>"
        + table(("编号", "方程", "出处"), [(x["id"], x["expression"], x["source"]) for x in source])
        + "</details>"
    )

    def dump(x):
        return json.dumps(x, ensure_ascii=False, indent=2, allow_nan=False) + "\n"

    meta = {
        k: result[k]
        for k in (
            "question",
            "recommendation",
            "defaults",
            "provenance",
            "draft_model",
            "assumptions",
            "confirmed",
            "edits",
            "scope",
        )
    }
    files = {
        "model.json": dump(result["model"]),
        "review.json": dump(meta),
        "equations.json": dump(source),
        "paths.csv": path_render(result)["paths.csv"],
        "welfare.csv": csv_text(
            ("group", "delta_W", "consumption_equivalent"),
            [[r["label"], r["delta_W"], r["consumption_equivalent"]] for r in rows],
        ),
    }
    return {"index.html": page(result["question"], body, tuple(files)), **files}
