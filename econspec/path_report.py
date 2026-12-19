"""Export auditable time series and comparisons from verified dynamic models."""

from __future__ import annotations

from decimal import Context, Decimal, localcontext
from html import escape
from math import isclose

from . import knowledge_growth, olg, ramsey
from .analysis_report import csv_text, number, page, table
from .model import SpecError

KINDS = (ramsey.KIND, olg.KIND, knowledge_growth.KIND)
_DISPLAY = Context(prec=40)


def _percent(value, *, digits=4, signed=False):
    """Format the published decimal without overflowing or losing a strict margin."""
    if value is None:
        return "—"
    if isinstance(value, str):
        # The pension model keeps an exact fraction when a JSON number would lose it.
        return value
    sign = "+" if signed else ""
    with localcontext(_DISPLAY):
        percent = Decimal(str(value or 0)).scaleb(2)
        if digits is None:
            # Input rates must stay distinguishable, even very close to 0 or 1.
            return f"{percent.normalize():f}%"
        step = Decimal(1).scaleb(-digits)
        if 0 < abs(percent) < step or abs(percent) >= 10**8:
            return f"{percent:{sign}.{digits}e}%"
        rounded = percent.quantize(step)
        if abs(rounded) == 100 and abs(percent) != 100:
            rounded = percent.normalize()
        return f"{rounded:{sign}f}%"


def _chart(name, reference, series, *, tolerance=ramsey.TOLERANCE):
    """Two labeled lines on one scale. The text table also works without SVG."""
    n = len(series)
    if n < 2 or reference is None:
        return ""
    low, high = min(reference + series), max(reference + series)
    if not high > low:
        return ""
    title = escape(name)
    if isclose(low, high, rel_tol=tolerance):
        return f"<p class='note'>{title}的变化未超过数值核验的相对容差，图表省略。完整数据见 paths.csv。</p>"
    # Keep both endpoints readable on a narrow range and reserve room for the labels.
    for digits in range(4, 18):
        top, bottom = (number(v, f".{digits}g") for v in (high, low))
        if top != bottom:
            break
    extra = 10 * max(0, len(top) - 8, len(bottom) - 8)

    def x(t):
        return 94 + 632 * t / (n - 1)

    def y(v):
        return 214 - 186 * ((v - low) / (high - low))

    lines = []
    for i, values in enumerate((reference, series)):
        color = ("#526977", "#08735a")[i]
        dash = 'stroke-dasharray="6 5"' if not i else ""
        points = " ".join(f"{x(t):.2f},{y(v):.2f}" for t, v in enumerate(values))
        lines.append(
            f'<polyline fill="none" stroke="{color}" stroke-width="3" {dash} points="{points}"/>'
        )
    labels = "".join(
        f'<text x="{x(t):.2f}" y="239" text-anchor="middle">{t}</text>'
        for t in sorted({round(i * (n - 1) / 6) for i in range(7)})
    )
    return f"""<figure><svg role="img" aria-label="{title}，第 0 到 {n - 1} 期" viewBox="{-extra} 0 {754 + extra} 248" width="100%">
<title>{title}</title>
<g fill="#355954" font-size="14"><text x="82" text-anchor="end" y="32">{top}</text>
<text x="82" text-anchor="end" y="218">{bottom}</text>{labels}</g>
<path d="M94 28 H726 M94 121 H726 M94 214 H726" stroke="#c8d8d0" fill="none"/>
{"".join(lines)}</svg><figcaption>{title}。横轴为期数，绿色实线为本次设定，灰色虚线为基准。纵轴按两条路径的取值范围显示。</figcaption></figure>"""


def _csv(rows):
    names = list(dict.fromkeys(k for row in rows for k in row))
    return csv_text(names, ([row.get(k) for k in names] for row in rows))


def _growth(compiled, s):
    names = {
        "candidate": "本次设定",
        "baseline": "无补贴",
        "temporary": "立即临时",
        "announced": "预告后永久",
        "permanent": "立即永久",
        "corrective": "矫正外部性",
    }
    branch = {"active": "投资", "idle": "停投"}
    cases, summary, paths, errors = [], [], [], []
    z = s["candidate"]
    base = s["baseline"]
    tail = z["tail"]["start"]
    initial = z["path"][0]
    lines = [
        f"第 0 期消费 {initial['consumption']:.6g}，研发算力投入 {initial['innovation_compute']:.6g}，当期定额税 {initial['tax']:.6g}。",
        f"从第 {tail} 期起进入平衡增长路径，每期净增长率为 {_percent(z['long_run_growth'])}。",
    ]
    if base is not None:
        lines.append(
            f"第 {tail} 期的知识存量为 {z['path'][tail]['knowledge']:.6g}，无补贴时为 {base['path'][tail]['knowledge']:.6g}。无补贴的长期增长率为 {_percent(base['long_run_growth'])}。"
        )
    for k, label in names.items():
        row = s[k]
        if row is None:
            error = s["reference_errors"][k]["code"]
            errors.append(f"{label}无法求解（{error}）。")
            summary.append({"case": k, "error": error})
            continue
        for observation in row["path"]:
            paths.append({"case": k, **observation})
        if k == "baseline":
            gain = 0
        else:
            comparison = s["comparison"]["vs_baseline" if k == "candidate" else k + "_vs_baseline"]
            gain = comparison["equivalent_gain"] if comparison else None
        summary.append(
            {
                "case": k,
                "tail_start": row["tail"]["start"],
                "tail_rate": row["tail"]["rate"],
                "tail_branch": row["tail"]["branch"],
                "long_run_growth": row["long_run_growth"],
                "W": row["W"],
                "equivalent_consumption": row["equivalent_consumption"],
                "equivalent_gain": gain,
            }
        )
        cases.append(
            [
                label,
                number(row["path"][0]["consumption"]),
                row["tail"]["start"],
                branch[row["tail"]["branch"]],
                _percent(row["long_run_growth"]),
                number(row["W"]),
                _percent(gain, signed=True),
            ]
        )
    clauses = {
        "announced_temporary": "提前公布的临时补贴",
        "temporary": "立即生效的临时补贴",
        "announced": "提前公布的永久补贴",
        "permanent": "立即生效的永久补贴",
    }
    policy = compiled["policy"]
    start = policy["delay"] if policy["timing"].startswith("announced") else 0
    end = (
        f"到第 {start + policy['duration'] - 1} 期"
        if policy["timing"].endswith("temporary")
        else "起永久实施"
    )
    lines.insert(
        0, f"本次设定为{clauses[policy['timing']]}，第 {start} 期{end}，补贴率为 {policy['rate']}。"
    )
    if s["permanent"] is not None and policy["timing"].endswith("temporary"):
        lines.append(
            f"若从第 0 期起永久采用这一补贴率，长期增长率为 {_percent(s['permanent']['long_run_growth'])}。"
        )
    if s["comparison_status"] == "partial":
        errors.append(
            "部分情景或比较未完成。完整原因见记录的 reference_errors 和 comparison_errors。"
        )
    lines.extend(errors)
    body = "<h2>改变补贴的时间</h2><p>所有情景都在第 0 期公布，按相同初始知识、偏好和技术分别求解。政府当期用定额税支付补贴。等价消费变化以无补贴为基准。横线表示无法比较。</p>"
    body += table(
        ("情景", "首期消费", "尾期起点", "尾期研发", "长期增长率", "终身效用", "等价消费变化"),
        cases,
    )
    body += _chart(
        "期初知识存量",
        [p["knowledge"] for p in base["path"]] if base else None,
        [p["knowledge"] for p in z["path"]],
        tolerance=float(knowledge_growth.TOL),
    )
    body += "<h2>本次设定的逐期资源流向</h2>"
    body += table(
        ("期", "补贴率", "研发", "期初知识", "产出", "消费", "创新算力", "专利价格", "定额税"),
        (
            [
                p["t"],
                _percent(p["rate"]),
                branch[p["branch"]],
                *(
                    number(p[k])
                    for k in (
                        "knowledge",
                        "output",
                        "consumption",
                        "innovation_compute",
                        "asset_price",
                        "tax",
                    )
                ),
            ]
            for p in z["path"]
        ),
    )
    body += "<p>展示期结束后按平衡增长条件延续。终身效用含全部未来消费。增长依赖知识外部性、专利租金、线性研发技术和定额税融资。静态模型中的数据共享与隐私成本未纳入。</p>"
    return "创新算力补贴怎样改变知识水平和增长率？", lines, body, paths, summary


def _ramsey(compiled, s):
    a, b = s["candidate"], s["baseline"]
    comp = s["comparison"]
    t = comp["first_change"]
    timing = f"第 {t} 期首次出现生产率差异。" if t is not None else "两条生产率路径相同。"
    lines = [
        timing + "家庭从第 0 期就知道未来的生产率。",
        f"首期消费从 {b['consumption'][0]:.6g} 变为 {a['consumption'][0]:.6g}，储蓄率从 {_percent(b['saving_rate'][0], digits=3)} 变为 {_percent(a['saving_rate'][0], digits=3)}。",
        f"终端资本为 {a['capital'][-1]:.6g}，基准为 {b['capital'][-1]:.6g}。含终端偏好的效用变化为 {comp['delta_W']:+.6g}。",
    ]
    paths, summary = [], []
    for case, values in (("baseline", b), ("candidate", a)):
        schedule = compiled["model"][
            "baseline_productivity" if case == "baseline" else "productivity"
        ]
        for j, productivity in enumerate(schedule):
            paths.append(
                {
                    "case": case,
                    "t": j,
                    "productivity": productivity,
                    **{
                        key: values[key][j]
                        for key in (
                            "capital",
                            "consumption",
                            "output",
                            "investment",
                            "saving_rate",
                            "wage",
                            "rental",
                            "gross_return",
                        )
                    },
                    "next_capital": values["capital"][j + 1],
                }
            )
        ref = s["steady_state"][case]
        summary.append(
            {
                "case": case,
                "W": values["W"],
                "terminal_capital": values["capital"][-1],
                "delta_W": comp["delta_W"] if case == "candidate" else 0,
                "stationary_available": ref["available"],
                "stationary_capital": ref.get("capital"),
            }
        )
    body = "<h2>消费如何提前响应</h2>" + _chart(
        "每期消费", b["consumption"], a["consumption"], tolerance=ramsey.TOLERANCE
    )
    body += table(
        (
            "期",
            "基准生产率",
            "本次生产率",
            "基准消费",
            "本次消费",
            "基准储蓄率",
            "本次储蓄率",
            "本次期末资本",
        ),
        (
            [
                j,
                compiled["model"]["baseline_productivity"][j],
                compiled["model"]["productivity"][j],
                number(b["consumption"][j]),
                number(a["consumption"][j]),
                _percent(b["saving_rate"][j]),
                _percent(a["saving_rate"][j]),
                number(a["capital"][j + 1]),
            ]
            for j in range(s["periods"])
        ),
    )
    body += "<p>有限期解的终端资本由遗赠偏好决定。负储蓄率表示投资为负，允许把已安装资本转回消费品。另算的稳态只在最终生产率永久不变时有意义。</p>"
    return "生产率改变前，家庭如何安排消费？", lines, body, paths, summary


def _generations(compiled, s):
    z = s["candidate"]
    x, y = z["baseline"], z["policy"]
    comparison = z["comparison"]
    old = comparison["initial_old"]
    cohorts = comparison["cohorts"]
    steady = comparison["steady"]

    lines = [
        f"工资缴费率从 {_percent(x['tax_rate'], digits=None)} 调整为 {_percent(y['tax_rate'], digits=None)}。当期缴费全部转给退休者。",
        f"初期退休者剩余消费的变化为 {_percent(old['consumption_equivalent'], signed=True)}。第 0 期出生的一代终身消费等价变化为 {_percent(cohorts[0]['consumption_equivalent'], signed=True)}。",
        f"两个稳态中代表性一代的消费等价变化为 {_percent(steady['consumption_equivalent'], signed=True)}。",
    ]
    summary = [
        {"group": "initial_old", **old},
        *({"group": "cohort", **c} for c in cohorts),
        {"group": "steady", **steady},
    ]
    paths = [
        {"case": case, "tax_rate": z[case]["tax_rate"], **row}
        for case in ("baseline", "policy")
        for row in z[case]["path"]
    ]
    body = "<h2>按出生期比较福利</h2><p>年轻时缴费，下一期退休领取。消费等价表示在基准制度下把一生的消费同时调整多少可以达到新制度的效用。初代老人只计剩余消费。各行没有加总为社会福利。</p>"
    body += table(
        ("人群", "效用变化", "消费等价变化"),
        (
            [
                str(row["birth"]) + " 期出生"
                if "birth" in row
                else "初期退休者"
                if row["group"] == "initial_old"
                else "稳态代表代",
                number(row["delta_W"], "+.7g"),
                _percent(row["consumption_equivalent"], signed=True),
            ]
            for row in summary
        ),
    )
    body += _chart(
        "每名劳动者的期初资本",
        *[[p["capital"] for p in v["path"]] for v in (x, y)],
        tolerance=olg.TOLERANCE,
    )
    body += "<h2>改革后的消费与养老金</h2>"
    body += table(
        ("期", "工资", "缴费", "储蓄", "年轻人消费", "当期老人消费", "本期年轻人退休时消费"),
        (
            [
                p["t"],
                *(
                    number(p[k])
                    for k in (
                        "wage",
                        "contribution",
                        "saving",
                        "young_consumption",
                        "old_consumption",
                        "retirement_consumption",
                    )
                ),
            ]
            for p in y["path"]
        ),
    )
    return "现收现付养老金对哪一代有利？", lines, body, paths, summary


def render(data, *, brief=False):
    compiled = data["compiled"]
    kind = compiled.get("kind", compiled.get("model", {}).get("kind"))
    renderer = {ramsey.KIND: _ramsey, olg.KIND: _generations, knowledge_growth.KIND: _growth}.get(
        kind
    )
    if not renderer:
        raise SpecError("unsupported_report", "model.kind", "Expected a dynamic model.")
    title, lines, body, paths, summary = renderer(compiled, data["solution"])
    if brief:
        return "\n".join([title, *lines])
    intro = "".join(f"<p>{escape(line)}</p>" for line in lines)
    note = "<p class='note'>均衡条件经数值核验。解释限于输入模型中的假设。所有增长率按模型期计算，完整方程和核验结果在记录中。</p>"
    return {
        "index.html": page(title, intro + body + note, ("paths.csv", "comparison.csv")),
        "paths.csv": _csv(paths),
        "comparison.csv": _csv(summary),
    }
