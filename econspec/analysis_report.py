"""Deterministic, offline analysis reports. No downloaded HTML or code is trusted."""

from __future__ import annotations

import csv
import io
import json
from fractions import Fraction
from html import escape
from pathlib import Path

from .jsonio import MAX_INPUT, decode_json, encode_json
from .model import SpecError
from .replay import replay

_STYLE = """
*{box-sizing:border-box}body{margin:0;color:#153634;background:#f6f8f5;font:16px/1.65 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{width:min(1120px,92%);margin:auto;padding:28px 0 50px}header,footer{display:flex;align-items:center;flex-wrap:wrap;gap:16px;padding:14px 0;border-bottom:1px solid #b6cec2}
header span{color:#496b62}header b{font:600 24px Georgia,serif}h1{font-size:clamp(24px,4vw,36px);line-height:1.3;margin:26px 0 14px}
h2{font-size:21px;margin:30px 0 10px}h3{font-size:16px;margin-top:20px}p,li{max-width:70ch}
a{color:#086650}code{overflow-wrap:anywhere}footer{border:0;margin-top:28px}small{color:#4f695e}
.scroll{overflow:auto;max-width:100%;background:#fff}table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:14px}
td,th{padding:9px 12px;text-align:right;border-bottom:1px solid #dce6de}th{font-weight:550;background:#e7efea}
td:first-child,th:first-child{text-align:left}strong{color:#0a6958}
.matrix{border-collapse:separate;border-spacing:2px;font-size:13px}.matrix td,.matrix th{border:0;text-align:center;padding:4px;min-width:27px}
.matrix td{background:#edf1f0}.matrix .yes{background:#137764;color:white}.matrix .less{background:#355a91;color:white}
.matrix .lost{background:#f9dfcd;color:#863913}.matrix .unknown{background:#f6edc9;color:#775518}.matrix .over{background:#ecdff7;color:#513166}
details{margin:18px 0}summary{cursor:pointer;font-weight:600;color:#0a6958}.note{font-size:14px;color:#445f58}
@media print{body{background:white;font-size:11pt}main{width:100%}table{font-size:9pt}td,th{padding:3px}
h2,h3{break-after:avoid}.matrix td,.matrix th{min-width:0;padding:1px}tr{break-inside:avoid}}
"""


def page(title: str, body: str, files: tuple[str, ...] = ("points.csv",)) -> str:
    links = "".join(f'<a href="{name}">{name}</a>' for name in files)
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape(title)} · EconSpec</title><style>{_STYLE}</style></head>
<body><main><header><b>EconSpec</b><span>离线分析报告</span></header>
<h1>{escape(title)}</h1>{body}
<footer><a href="record.json">完整记录</a>{links}</footer>
<small>在上级目录运行 <code>python3 -m econspec verify-report 报告目录</code> 可重新计算并核对全部文件。</small>
</main></body></html>"""


def number(value, fmt=".7g"):
    return "—" if value is None else format(value, fmt)


def table(headers, rows):
    headings = "".join(f'<th scope="col">{escape(str(t))}</th>' for t in headers)
    content = "".join(
        "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row) + "</tr>" for row in rows
    )
    return f'<div class="scroll"><table><thead><tr>{headings}</tr></thead><tbody>{content}</tbody></table></div>'


def csv_text(headers, rows):
    stream = io.StringIO()
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(headers)
    writer.writerows(rows)
    return stream.getvalue()


def _cell(p: dict) -> str:
    if p["status"] != "verified":
        return '<td class="unknown" title="未求解">?</td>'
    if p["within_budget"] is False:
        kind, mark = "over", "超"
    elif p["joint"] is None:
        kind, mark = "unknown", "?"
    elif p["joint"]:
        kind, mark = ("yes", "↑") if p["delta_d"] > 0 else ("less", "↓")
    elif p["delta_W"] < 0:
        kind, mark = "lost", "−"
    else:
        kind, mark = "other", "·"
    text = (
        f"福利变化 {p['delta_W']:+.7g}，共享量变化 {p['delta_d']:+.7g}，补贴额 {p['subsidy']:.7g}"
    )
    return f'<td class="{kind}" title="{text}">{mark}</td>'


def _matrix(r):
    x, y, *others = r["axes"]
    keys = [a["parameter"] for a in r["axes"]]
    cells = {tuple(p["coordinates"][k] for k in keys): p for p in r["points"]}
    sections = []
    for z in others[0]["values"] if others else [None]:
        title = f"{keys[2]} = {z:.6g}" if others else "参数组合"
        headers = "".join(f'<th scope="col">{v:.6g}</th>' for v in x["values"])
        rows = []
        for vy in reversed(y["values"]):
            data = "".join(
                _cell(cells[(vx, vy) if z is None else (vx, vy, z)]) for vx in x["values"]
            )
            rows.append(f'<tr><th scope="row">{vy:.6g}</th>{data}</tr>')
        sections.append(
            f'<h3>{title}</h3><div class="scroll"><table class="matrix"><thead><tr>'
            f"<th>{keys[1]} ＼ {keys[0]}</th>{headers}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        )
    return "".join(sections)


def _regions(r):
    summary = r["summary"]
    names = [axis["parameter"] for axis in r["axes"]]
    values = (
        "rate",
        "status",
        "delta_W",
        "delta_d",
        "gap_gain",
        "sharing_gain",
        "subsidy",
        "budget_slack",
        "within_budget",
        "joint",
        "feasible_joint",
        "residual",
    )
    fields = list(dict.fromkeys([*names, *values]))
    points = csv_text(
        [*fields, "error"],
        (
            [
                *(p["coordinates"].get(k, p.get(k)) for k in fields),
                p.get("error", {}).get("code", ""),
            ]
            for p in r["points"]
        ),
    )
    bounds = r["boundaries"]
    columns = ("parameter", "metric", "lower", "upper", "width", "lower_value", "upper_value")
    intervals = csv_text(
        [*columns, *names, "error"],
        (
            [
                *(b[k] for k in columns),
                *(
                    b.get("coordinates", {}).get(
                        k,
                        r["points"][b["edge"][0]]["coordinates"][k]
                        if k != b["parameter"]
                        else None,
                    )
                    for k in names
                ),
                b.get("error", {}).get("code", ""),
            ]
            for b in [*bounds, *r["unresolved_intervals"]]
        ),
    )
    revision = r["revised_claim"]
    contour = r["contours"]
    segments = csv_text(
        [
            "metric",
            "boundary_a",
            "boundary_b",
            *[f"{k}_{side}" for side in ("a", "b") for k in names],
        ],
        (
            [
                seg["metric"],
                *seg["boundaries"],
                *(bounds[n]["coordinates"][k] for n in seg["boundaries"] for k in names),
            ]
            for seg in contour["segments"]
        ),
    )
    criteria = "与社会最优的绝对差距缩小" if r["sharing"] == "closer_to_planner" else "共享量增加"
    cover = r["boundary_coverage"]
    budget = (
        ""
        if r["budget"] is None
        else (
            f"财政上限为 {r['budget']:.7g}，其中 {summary['feasible_improvements']} 组同时满足预算。"
        )
    )
    focus = "补贴率也随网格变化。" if "rate" in names else f"补贴率固定为 {r['rate']:.4%}。"
    text = f"""<p>{focus}以同参数零补贴均衡为参照，同时改善指福利提高且{criteria}。</p>
<p>共 {summary["attempted"]} 组，核验通过 {summary["verified"]} 组，<strong>{summary["joint_improvements"]} 组同时改善</strong>。{budget}
未求解 {summary["unsolved"]} 组，已求解但符号未定 {summary["undetermined"]} 组。</p>
<h2>逐点比较</h2><p class="note">↑ 同时改善且共享量上升　↓ 同时改善且共享量下降　− 福利下降　· 其他未同时改善　? 待定或未求解　超 超出预算</p>
{_matrix(r)}
<h2>从网格提炼的猜想</h2><p>{escape(revision["text"])}</p>"""
    if revision["conditions"]:
        text += table(
            ("参数", "下端", "上端", "取值数"),
            (
                (c["parameter"], number(c["lower"]), number(c["upper"]), c["count"])
                for c in revision["conditions"]
            ),
        )
    text += "<p>猜想只针对双改善，预算可行性单独核对。</p><ul>"
    text += "".join(f"<li>{escape(item)}</li>" for item in revision["proof_obligations"]) + "</ul>"
    text += f"""<h2>变号区间</h2><p>在 {cover["edges"]} 条相邻网格边上记录 {cover["sign_changes"]} 处指标变号。
已定位 {cover["resolved"]} 处，未解决 {cover["unresolved"]} 处，因计算上限省略 {cover["omitted"]} 处。
{cover["unsolved_edges"]} 条边有未求解端点。未排除相切或两端同号时的多次穿越。</p>"""
    if bounds:
        text += table(
            ("指标", "变化参数", "其余坐标", "下端", "上端"),
            (
                (
                    b["metric"],
                    b["parameter"],
                    ", ".join(
                        f"{k}={v:g}" for k, v in b["coordinates"].items() if k != b["parameter"]
                    ),
                    number(b["lower"], ".12g"),
                    number(b["upper"], ".12g"),
                )
                for b in bounds
            ),
        )
    text += f"""<h2>临界曲线</h2><p>逐个切片连接同一指标的两条变号边，得到 {len(contour["segments"])} 段折线。
有未求解端点的单元为 {contour["missing_cells"]} 个。按单元与指标统计，四边变号 {contour["ambiguous_metrics"]} 项，
端点接近零 {contour["near_zero_metrics"]} 项，缺少完整区间 {contour["incomplete_metrics"]} 项，均不连线。
可在 contours.csv 中查看每一段的两端坐标。折线只表示数值近似。</p>"""
    return {
        "points.csv": points,
        "boundaries.csv": intervals,
        "contours.csv": segments,
        "index.html": page(
            "创新算力补贴的有效区域", text, ("points.csv", "boundaries.csv", "contours.csv")
        ),
    }


def _choice(r):
    cols = (
        "rate",
        "status",
        "objective",
        "worst_scenario",
        "max_subsidy",
        "budget_slack",
        "min_sharing_gain",
    )
    scenarios = (("nominal", "主设定"), ("robust", "稳健方案"))
    points = csv_text(
        ["source", "scope", *cols],
        (
            [source, key, *(entry.get(k) for k in cols)]
            for key, _ in scenarios
            for source, entry in [
                ("reference", r["reference"][key]),
                *(("grid", p[key]) for p in r["grid"]),
                ("selected", r[key]["candidate"]),
            ]
            if entry
        ),
    )
    budget = number(r["budget"])
    sharing = "要求共享不恶化" if r["require_sharing"] else "不附加共享约束"
    text = f"""<p>财政支出上限为 {budget}，{sharing}。每组福利变化均相对其自身的无补贴市场。
稳健方案要求在全部 {len(r["scenarios"])} 组设定下可行，并比较其中最小的福利增益。</p>"""
    rows = []
    for k, title in scenarios:
        choice = r[k]
        best = choice["candidate"] or {}
        status = {
            "candidate": "数值候选",
            "undetermined": "有未决区间",
            "no_feasible_sample": "未找到可行样本",
        }[choice["status"]]
        rows.append(
            (
                title,
                status,
                number(best.get("rate"), ".6%"),
                number(best.get("objective"), "+.7g"),
                number(best.get("max_subsidy")),
                number(best.get("min_sharing_gain"), "+.7g"),
            )
        )
    text += table(("方案", "状态", "补贴率", "最小福利增益", "最大财政支出", "最小共享改善"), rows)
    text += "<p class='note'>数值搜索覆盖声明的参数情景与区间。即使所有样本均可解，也未证明连续域的全局最优性。未决区间下列出的候选只代表已验证的可行点。</p>"
    text += "<h2>用同一组扰动复核两种方案</h2>"
    compare = [
        ("参考补贴率", r["reference"]),
        *((title, r["comparison"][key]) for key, title in scenarios),
    ]

    def verdict(point):
        return {"feasible": "可行", "infeasible": "不可行", "undetermined": "待定"}[point["status"]]

    text += table(
        ("比较对象", "补贴率", "主设定", "全部情景", "最差福利增益", "最高支出"),
        (
            (
                label,
                number(item["rate"], ".6%"),
                verdict(item["nominal"]),
                verdict(item["robust"]),
                number(item["robust"]["objective"], "+.7g"),
                number(item["robust"]["max_subsidy"]),
            )
            for label, item in compare
            if item
        ),
    )
    text += "<h2>等距抽样</h2>"
    text += table(
        ("补贴率", "主设定", "主设定福利增益", "全部情景", "最差福利增益", "最高支出"),
        (
            (
                number(p["rate"], ".4%"),
                verdict(p["nominal"]),
                number(p["nominal"]["objective"], "+.7g"),
                verdict(p["robust"]),
                number(p["robust"]["objective"], "+.7g"),
                number(p["robust"]["max_subsidy"]),
            )
            for p in r["grid"]
        ),
    )
    return {"points.csv": points, "index.html": page("财政预算与稳健补贴选择", text)}


def _portfolio(r):
    points, summary, best = r["points"], r["summary"], r["recommendation"]
    criterion = (
        "补贴总额"
        if r["budget_basis"] == "gross"
        else "扣除数据所得税、公共数据收入和政府租金后的净额"
    )
    limit = "未设上限" if r["budget"] is None else number(r["budget"])
    title = "补贴组合、财政与创新算力上限"
    verdicts = {"eligible": "满足条件", "over_budget": "超支", "undetermined": "未决"}
    heading = (
        f"稳健候选为 <strong>{escape(best['policy'])}</strong>，最小福利变化 {number(best['score'], '+.7g')}。"
        if best
        else "没有在所有给定情景和容量下都通过核验并符合预算的方案。"
    )
    body = f"""<p>{heading}限于给定的 {len(r["policies"])} 个方案、{len(r["shocks"])} 组参数和 {len(r["capacities"])} 档容量。
预算按{criterion}计算，上限为 {limit}。政府用当期定额税或返还结清余款。</p>
<h2>同一方案用于所有情景</h2>
<p>在同一容量与技术下，以没有补贴、家庭保留全部数据收入和许可证租金、不对数据征税的市场为共同参照。按最差福利变化排序，同分时优先考虑最高补贴总额更低的方案。</p>"""
    body += table(
        ("方案", "状态", "最差福利变化", "最大总额", "最大净额", "最差样本编号"),
        (
            (
                x["policy"],
                verdicts[x["status"]],
                number(x["score"], "+.7g"),
                number(x["max_gross"]),
                number(x["max_net"]),
                number(x["worst_index"]),
            )
            for x in r["ranking"]
        ),
    )
    body += "<h2>政策参数</h2>"
    body += table(
        (
            "方案",
            "生产算力补贴",
            "创新算力补贴",
            "数据采购补贴",
            "数据所得税",
            "家庭数据收益权",
            "公共租金份额",
        ),
        (
            [
                m["id"],
                *(
                    number(m["subsidies"][k], ".4%")
                    for k in ("production_compute", "innovation_compute", "data_purchase")
                ),
                *(
                    number(m[k], ".4%")
                    for k in ("data_income_tax", "household_data_share", "public_rent_share")
                ),
            ]
            for m in r["policies"]
        ),
    )

    def capacity(x):
        return "不限" if x is None else number(x)

    body += "<h2>知道容量和参数后再选</h2>"
    body += table(
        ("参数组", "创新算力上限", "可行方案数", "候选", "福利变化"),
        (
            (
                x["shock"],
                capacity(x["capacity"]),
                x["eligible"],
                x["policy"] or "—",
                number(x["score"], "+.7g"),
            )
            for x in r["by_cell"]
        ),
    )
    body += f"""<h2>容量从宽松转为绑定</h2><p>已定位 {summary["switches"]} 处，未决区间 {len(r["unresolved_intervals"])} 处。投入受限时，补贴可能转为许可证租金。租金是收支转移，实际资源成本按劳动用量另计。</p>"""
    body += table(
        ("方案", "参数组", "临界容量", "较宽松档", "较紧档"),
        (
            (
                s["policy"],
                s["shock"],
                number(s["capacity"], ".10g"),
                capacity(points[s["upper_index"]]["capacity"]),
                capacity(points[s["lower_index"]]["capacity"]),
            )
            for s in r["switches"]
        ),
    )
    body += f"""<h2>逐项复核</h2><p>{summary["attempted"]} 个样本中，{summary["verified"]} 个通过核验，{summary["unsolved"]} 个未解。
同制度比较只撤销补贴，共同参照还撤销税收和产权调整。共有 {len(r["baseline_reversals"])} 个正补贴样本在同制度下提高福利，与共同参照相比却降低福利。编号从 0 开始。</p>"""
    rows, details, flows = [], [], []
    for p in points:
        z, cash, real = (p.get(k, {}) for k in ("candidate", "cash", "real"))
        base, neutral = (p.get(k, {}).get("delta_W") for k in ("vs_baseline", "vs_neutral"))
        index = [p["index"], p["policy"], p["shock"], p["capacity"]]
        values = [
            base,
            neutral,
            z.get("K_c2"),
            cash.get("capacity_rent"),
            cash.get("gross"),
            cash.get("net"),
            p.get("budget_slack"),
        ]
        verdict = (
            p["error"]["code"]
            if "error" in p
            else "超支"
            if p["within_budget"] is False
            else "通过"
        )
        rows.append(
            [
                *index,
                p["status"],
                *values,
                p.get("within_budget"),
                p.get("error", {}).get("code", ""),
            ]
        )
        details.append([*index[:3], capacity(p["capacity"]), verdict, *(number(x) for x in values)])
        flows.append(
            [
                *index,
                *(
                    cash.get(k)
                    for k in (
                        "production_subsidy",
                        "innovation_subsidy",
                        "data_subsidy",
                        "data_tax",
                        "public_data_revenue",
                        "public_rent",
                        "household_rent",
                        "net",
                    )
                ),
                *(
                    real.get(k)
                    for k in (
                        "storage_labor",
                        "production_labor",
                        "innovation_labor",
                        "consumption",
                        "privacy_loss",
                        "welfare",
                    )
                ),
            ]
        )
    body += table(
        (
            "编号",
            "方案",
            "参数组",
            "容量",
            "核验与预算",
            "同制度 ΔW",
            "共同参照 ΔW",
            "创新算力",
            "总租金",
            "补贴总额",
            "净额",
            "余量",
        ),
        details,
    )
    idx = ["index", "policy", "shock", "capacity"]
    return {
        "index.html": page(title, body, ("points.csv", "accounts.csv")),
        "points.csv": csv_text(
            [
                *idx,
                "status",
                "delta_W_vs_baseline",
                "delta_W_vs_neutral",
                "K_c2",
                "capacity_rent",
                "gross",
                "net",
                "budget_slack",
                "within_budget",
                "error",
            ],
            rows,
        ),
        "accounts.csv": csv_text(
            [
                *idx,
                "production_subsidy",
                "innovation_subsidy",
                "data_subsidy",
                "data_tax",
                "public_data_revenue",
                "public_rent",
                "household_rent",
                "net",
                "storage_labor",
                "production_labor",
                "innovation_labor",
                "consumption",
                "privacy_loss",
                "welfare",
            ],
            flows,
        ),
    }


def _financing(r):
    cols = (
        "rate",
        "status",
        "tax_base",
        "data_tax",
        "revenue",
        "subsidy",
        "gap",
        "relative_gap",
        "W",
        "d",
        "K_c2",
        "capacity_branch",
    )
    samples, rows = [], []
    label = {
        "no_crossing": "未发现平衡点",
        "located": "已定位",
        "already_balanced": "零税已平衡",
        "undetermined": "有未决区间",
    }
    for c in r["cases"]:
        cap = c["capacity"]
        base = (c["reference"] or {}).get("delta_W")
        for sample in c["grid"]:
            samples.append(
                [
                    cap,
                    "grid",
                    *(sample.get(k) for k in cols),
                    sample.get("error", {}).get("code", ""),
                ]
            )
        for choice in c["candidates"] or [None]:
            row = choice or {}
            p = row.get("point", {})
            if choice:
                samples.append([cap, "selected", *(p[k] for k in cols), ""])
            rows.append(
                [
                    "不限" if cap is None else number(cap),
                    label[c["status"]],
                    number(base, "+.7g"),
                    number(p.get("rate"), ".8%"),
                    number(p.get("tax_base")),
                    number(p.get("subsidy")),
                    number(p.get("gap")),
                    number(row.get("delta_W"), "+.7g"),
                ]
            )
    summary = r["summary"]
    body = f"""<p>分别以零数据所得税和内生数据所得税筹资。福利变化与同容量、无补贴、家庭持有全部产权且不征税的市场比较。税基为家庭应税数据收入，随税率和均衡一起变化。</p>
<p>{summary["schedules"]} 档容量下发现 {summary["located"]} 个数值平衡点，{len(summary["reversals"])} 档的福利变化出现由正转负的情形。{summary["unresolved"]} 档有未决问题。</p>"""
    body += table(
        ("创新容量", "状态", "零税 ΔW", "数据所得税率", "税基", "补贴支出", "剩余定额税", "新 ΔW"),
        rows,
    )
    body += f"""<p>其余政府收入含公共数据收入和政府所得的许可证租金。剩余定额税等于补贴总额减去全部这些收入与数据所得税。负数表示向家庭返还。</p>
<h2>搜索范围</h2><p>数据所得税率从 0 到 {r["upper"]:.6%}，初始划分 {r["steps"]} 个区间，只细化有变号证据的区间。数值候选取支出有保障的一侧，实际差额和税率见 CSV。未证明连续域上的存在性或唯一性。零税已平衡时无需再寻找正税率。</p>"""
    return {
        "index.html": page("如何用数据所得税筹集补贴", body),
        "points.csv": csv_text(["capacity", "source", *cols, "error"], samples),
    }


def _boxes(r):
    def interval(pair):
        return "—" if pair is None else f"[{pair[0]}, {pair[1]}]"

    labels = {
        "joint_improvement": "全域同时改善",
        "joint_failure": "全域未同时改善",
        "mixed": "分区结果不同",
        "undetermined": "未决",
    }
    counts = r["counts"]
    goal = "与社会最优的绝对差距缩小" if r["sharing"] == "closer_to_planner" else "共享量增加"
    axes = ("eta1", "eta2", "rate", "phi")
    metrics = ("delta_W", "delta_d", "gap_gain", "sharing_gain")
    names = [f"{k}_{end}" for k in axes + metrics for end in ("lo", "hi")]
    rows, leaves = [], []
    for region in r["regions"]:
        ranges = region["box"]
        bounds = region["bounds"] or {}
        fixed = {"rate": r["rate"], "phi": r["base"]["parameters"]["phi"]}
        rows.append(
            [
                region["id"],
                labels[region["status"]],
                region["counts"]["leaves"],
                region["certified_fraction"],
                *(interval(ranges[k]) if k in ranges else fixed[k] for k in axes),
                *(interval(bounds.get(k)) for k in metrics),
            ]
        )
        for leaf in region["leaves"]:
            values = leaf["box"] | (leaf["bounds"] or {})
            leaves.append(
                [
                    region["id"],
                    "root" + leaf["path"],
                    leaf["status"],
                    leaf.get("reason", ""),
                    leaf.get("limit", ""),
                    *(v for k in axes + metrics for v in values.get(k, (fixed.get(k),) * 2)),
                ]
            )
    body = f"""<p>在 {counts["regions"]} 个闭区域内，分别比较有补贴与无补贴的市场。创新算力补贴由家庭当期定额税筹资。福利提高和{goal}是这里的两个目标。</p>
    <p>总计 {counts["leaves"]} 个子区间，同时改善 {counts["joint_improvement"]} 个，未同时改善 {counts["joint_failure"]} 个，未决 {counts["undetermined"]} 个。子区间大小不等，各区域也可能重叠。</p>"""
    body += table(
        (
            "区域",
            "结论",
            "子区间",
            "已判定体积占比",
            "生产弹性",
            "创新弹性",
            "补贴率",
            "隐私系数",
            "福利变化",
            "共享量变化",
            "差距缩小量",
            "所选共享指标",
        ),
        rows,
    )
    body += """<h2>怎样读这些界</h2><p>上下界包住整个区域内的变化量。两项下界都严格高于 10⁻¹⁰ 才判为同时改善。未决部分不能当作政策失败。详见分区表中的原因和切分限制。</p>
    <p>适用范围为正进入的对称内点。区间运算依赖模型推导和对数外舍入。报告本身未运行 Lean。可另用 <code>python3 -m econspec verify-box record.json --independent</code> 复核完整证书。</p>"""
    return {
        "index.html": page("补贴能否在整个参数区间同时改善两个目标？", body, ("leaves.csv",)),
        "leaves.csv": csv_text(["region", "path", "status", "reason", "limit", *names], leaves),
    }


_SHARES = {
    "labor_share": "劳动份额",
    "depreciation_share": "折旧份额",
    "net_surplus_share": "净营业盈余份额",
}
_COHORTS = {"initial_old": "初始老人", "birth_0": "第 0 期出生者", "steady": "稳态代表代"}
_WINDOWS = {"early": "训练前窗", "late": "训练后窗", "holdout": "留出期"}


def _annual_rows(r):
    for row in r["cleaned"]:
        window = next(
            name
            for name, bounds in r["sample"].items()
            if bounds["first"] <= row["year"] <= bounds["last"]
        )
        yield window, row


def _estimation_csv(r, source):
    # Reattach the six original series by year, including the opening stock.
    raw = {
        (code, int(year)): int(value.replace(",", ""))
        for key in ("nipa", "assets")
        for code, year, value in csv.reader(source[key]["rows"], strict=True)
    }
    flows = ("A455RC", "W325RC", "A460RC", "B456RC", "W326RC")
    stock = "k1pnofi2es00"
    cleaned = ("factor_income", "average_stock", "accounting_gap", "stock_to_income", *_SHARES)
    annual = []
    for window, row in _annual_rows(r):
        y = row["year"]
        annual.append(
            [
                y,
                window,
                *(raw[k, y] for k in flows),
                raw[stock, y - 1],
                raw[stock, y],
                *(row[k] for k in cleaned),
            ]
        )
    fits = {"simulation": r["simulation"], "estimated": r["estimate"], **r["alternative_estimates"]}
    cols = (
        "window",
        "moment",
        "weight",
        "target",
        "fitted",
        "error",
        "weighted_squared_error",
        "slope",
    )
    targets, parameters = [], []
    for name, fit in fits.items():
        for target in fit["targets"]:
            sample = {} if name == "simulation" else r["sample"][target["window"]]
            targets.append(
                [name, sample.get("first"), sample.get("last"), *(target[k] for k in cols)]
            )
        boot = r["uncertainty"] if name == "estimated" else {}
        ranges = boot.get("percentile_95", {})
        truth = fit.get("truth", {})
        parameters.append(
            [
                name,
                fit["assumed_markup"],
                fit["parameters"]["alpha"],
                fit["parameters"]["annual_depreciation"],
                fit["objective"],
                fit["jacobian_rank"],
                fit["max_scaled_score"],
                truth.get("alpha"),
                truth.get("annual_depreciation"),
                fit.get("max_parameter_error"),
                *ranges.get("alpha", (None, None)),
                *ranges.get("annual_depreciation", (None, None)),
                boot.get("block_years"),
                boot.get("draws"),
                boot.get("seed"),
            ]
        )
    validation, policy = r["validation"], r["policy"]
    cases = []
    for name, case in policy["cases"].items():
        model = case["model"]["parameters"]
        cases.append(
            [
                name,
                case["annual_parameters"]["alpha"],
                case["annual_parameters"]["annual_depreciation"],
                case["years_per_period"],
                case["period_depreciation"],
                *(float(Fraction(model[key])) for key in ("baseline_tax", "payroll_tax")),
                *(case["consumption_equivalent"][group] for group in _COHORTS),
                *(case["preferred"][group] for group in _COHORTS),
                *(name in policy["reversals_vs_estimated"][group] for group in _COHORTS),
                case["equation_residual"],
            ]
        )
    return {
        "data.csv": csv_text(
            ["year", "window", *flows, stock + "_open", stock + "_close", *cleaned], annual
        ),
        "targets.csv": csv_text(["case", "first_year", "last_year", *cols], targets),
        "parameters.csv": csv_text(
            [
                "case",
                "assumed_markup",
                "alpha",
                "annual_depreciation",
                "objective",
                "jacobian_rank",
                "max_scaled_score",
                "truth_alpha",
                "truth_annual_depreciation",
                "max_parameter_error",
                "alpha_p025",
                "alpha_p975",
                "annual_depreciation_p025",
                "annual_depreciation_p975",
                "block_years",
                "draws",
                "seed",
            ],
            parameters,
        ),
        "holdout.csv": csv_text(
            ["year", "moment", "actual", "fitted", "error", "mean_error", "rmse"],
            (
                [
                    row["year"],
                    key,
                    row[key]["actual"],
                    row[key]["fitted"],
                    row[key]["error"],
                    validation["holdout_errors"][key]["mean_error"],
                    validation["holdout_errors"][key]["rmse"],
                ]
                for row in validation["holdout"]
                for key in _SHARES
            ),
        ),
        "policy.csv": csv_text(
            [
                "case",
                "alpha",
                "annual_depreciation",
                "years_per_period",
                "period_depreciation",
                "baseline_tax",
                "payroll_tax",
                *(f"ce_{key}" for key in _COHORTS),
                *(f"preferred_{key}" for key in _COHORTS),
                *(f"reversed_{key}" for key in _COHORTS),
                "equation_residual",
            ],
            cases,
        ),
    }


def _estimation_policy(r):
    policy = r["policy"]
    params = policy["cases"]["estimated"]["model"]["parameters"]
    old, new = (float(Fraction(params[k])) for k in ("baseline_tax", "payroll_tax"))
    markup = r["alternative_estimates"]["markup"]
    labels = {
        "estimated": "估计基准",
        "late_weight_x4": "后窗权重乘 4",
        "low_alpha_draw": "α 低分位抽样对",
        "high_alpha_draw": "α 高分位抽样对",
        "markup": f"估计时毛加成 μ = {markup['assumed_markup']:.5g}",
        "alternative_period": "替代换算期",
    }

    def effect(case, group):
        ce = case["consumption_equivalent"][group]
        flag = "（待定）" if case["preferred"][group] == "unresolved" else ""
        return f"{100 * ce:+.5g}%{flag}"

    text = f"""<h2>养老金政策与敏感性</h2>
<p>永久缴费率由 {100 * old:.7g}% 调整为 {100 * new:.7g}%。下表给出各代的消费等价福利变化，正值偏好新制，负值偏好原制。
以比例表示时绝对值不超过 {policy["preference_tolerance"]:.1g} 的变化暂不排序。</p>"""
    text += table(
        ("情景", "资本弹性 α", "年折旧率", "每代年数", "代际折旧率", *_COHORTS.values()),
        (
            [
                labels[name],
                number(case["annual_parameters"]["alpha"]),
                number(case["annual_parameters"]["annual_depreciation"], ".4%"),
                case["years_per_period"],
                number(case["period_depreciation"], ".4%"),
                *(effect(case, group) for group in _COHORTS),
            ]
            for name, case in policy["cases"].items()
        ),
    )
    text += "<h3>哪些情景改变了基准排序？</h3><ul>"
    for group, label in _COHORTS.items():
        names = "、".join(labels[name] for name in policy["reversals_vs_estimated"][group])
        text += f"<li>{label}　{names or '未发现严格反转'}</li>"
    text += f"""</ul><p>用固定年存留率换算，h 年折旧率为 1 − (1 − δ)ʰ。两行分位抽样沿用同一次抽样的折旧率，
没有据此构造福利置信区间。模型方程的最大核验残差为 {r["checks"]["residual"]:.4g}。</p>
<p>只有资本弹性和折旧率取自样本。生产率 {escape(params["productivity"])}、折现因子 {escape(params["beta"])}、
每代人口增长率 {escape(params["population_growth"])} 和初始人均资本 {escape(params["initial_capital"])} 都是教学假设。
变动期长只改变折旧换算。加成仅用于推断资本弹性，政策比较仍使用竞争性代际模型，不能据此推断真实改革的因果效应。</p>"""
    return text


def _estimation_data(r):
    source = r["source"]
    text = f"""<h2>年度数据与清洗</h2>
<p>美国经济分析局（BEA）非金融公司账户，单位为当年价百万美元。输入标注的提取日期为 {escape(source["retrieved_utc"])}。
去除千位分隔符后按年度对齐，检查重复和缺失，不做插值。总增加值减去生产和进口税净额得到要素收入，
再减去雇员报酬、固定资本消耗和净营业盈余得到会计差额。最大绝对差额为 {r["checks"]["max_accounting_gap_millions"]}，
取整允许上限为 2。</p>
<p>相邻两年末的固定资产净存量取均值。先算逐年份额，再在每个窗口内平均。名义存量还受价格和资产构成变化影响。
<code>data.csv</code> 同列原始流量、期初期末存量和转换值。未修改的 CSV 原始行保存在完整记录的输入中。</p>"""
    text += table(
        ("来源", "行数", "版本标记", "样本行与参考一致", "元数据与参考一致"),
        (
            [
                name,
                info["row_count"],
                info["last_modified"],
                *(
                    ("是" if info[k] else "否")
                    for k in ("matches_reference_rows", "matches_reference_metadata")
                ),
            ]
            for name, info in (
                ("NIPA 表 1.14", source["nipa"]),
                ("固定资产表 6.1", source["assets"]),
            )
        ),
    )
    text += "<details><summary>序列代码、来源地址与所选行的 SHA-256</summary>"
    text += table(
        ("代码", "表与行", "指标"),
        (
            ("A455RC", "1.14 · 17", "总增加值"),
            ("W325RC", "1.14 · 23", "生产和进口税减补贴"),
            ("A460RC", "1.14 · 20", "雇员报酬"),
            ("B456RC", "1.14 · 18", "固定资本消耗"),
            ("W326RC", "1.14 · 24", "净营业盈余"),
            ("k1pnofi2es00", "6.1 · 4", "年末按当期重置成本计的固定资产净存量"),
        ),
    )
    for key in ("nipa", "assets"):
        info = source[key]
        text += f"<p><code>{escape(info['url'])}</code><br><code>{escape(info['rows_sha256'])}</code></p>"
    text += "</details><details><summary>逐年清洗结果</summary>"
    text += table(
        ("年", "样本", "要素收入", "平均存量", "存量收入比", *_SHARES.values(), "会计差额"),
        (
            [
                row["year"],
                _WINDOWS[window],
                row["factor_income"],
                row["average_stock"],
                number(row["stock_to_income"]),
                *(number(row[k], ".4%") for k in _SHARES),
                row["accounting_gap"],
            ]
            for window, row in _annual_rows(r)
        ),
    )
    return text + "</details>"


def _estimation(r, source):
    data = _estimation_csv(r, source)
    sample, sim, fit = r["sample"], r["simulation"], r["estimate"]
    boot, validation = r["uncertainty"], r["validation"]
    years = {k: f"{v['first']}–{v['last']}" for k, v in sample.items()}
    params = fit["parameters"]
    gains = r["policy"]["cases"]["estimated"]["consumption_equivalent"]
    changes = "、".join(f"{label} {100 * gains[key]:+.5g}%" for key, label in _COHORTS.items())
    text = f"""<p>用美国非金融公司 {sample["early"]["first"]}–{sample["late"]["last"]} 年的账户估计，
基准资本弹性 <strong>α = {params["alpha"]:.8f}</strong>，年折旧率 <strong>δ = {params["annual_depreciation"]:.5%}</strong>。
{years["holdout"]} 年的 {sample["holdout"]["years"]} 个观测仅用于留出检验，劳动份额的均方根误差为
{100 * validation["holdout_errors"]["labor_share"]["rmse"]:.4f} 个百分点。</p>
<p>在基准代际模型中，调整养老金缴费率带来的消费等价福利变化为{changes}。</p>"""
    if any(
        not r["source"][key][field]
        for key in ("nipa", "assets")
        for field in ("matches_reference_rows", "matches_reference_metadata")
    ):
        text += "<p><strong>数据或元数据与发布时的参考快照不一致，请另外核对来源。</strong></p>"
    text += f"""<h2>模拟恢复与参数估计</h2>
<p>先用 {sim["observations"]} 个模拟年度做已知参数恢复。份额扰动在每窗内成对抵消，
最大参数误差为 {sim["max_parameter_error"]:.4g}。此项检查用于验证计算程序。</p>"""
    text += table(
        ("参数", "模拟真值", "模拟恢复", "公开数据估计", "分块重抽样 95% 区间"),
        (
            [
                label,
                sim["truth"][key],
                sim["parameters"][key],
                number(params[key], ".9g"),
                " ～ ".join(number(v, ".7g") for v in boot["percentile_95"][key]),
            ]
            for key, label in (("alpha", "资本弹性 α"), ("annual_depreciation", "年折旧率 δ"))
        ),
    )
    text += f"""<p>训练前后两窗分别循环抽取连续 {boot["block_years"]} 年的块，保留各窗长度，随机种子 {boot["seed"]}，
共 {boot["draws"]} 次。区间取各参数的 2.5% 和 97.5% 分位点，依赖样本、窗口与块长，未包含模型设定误差。</p>
<h2>目标矩与拟合误差</h2><p>误差取拟合减观测。按份额计算的加权平方误差之和为 {fit["objective"]:.8g}，
固定加成时雅可比矩阵的秩为 {fit["jacobian_rank"]}。</p>"""
    text += table(
        ("训练窗口", "目标矩", "权重", "观测均值", "拟合均值", "误差（百分点）", "加权平方误差"),
        (
            [
                years[t["window"]],
                _SHARES[t["moment"]],
                number(t["weight"]),
                number(t["target"], ".5%"),
                number(t["fitted"], ".5%"),
                number(100 * t["error"], "+.5g"),
                number(t["weighted_squared_error"]),
            ]
            for t in fit["targets"]
        ),
    )
    alt = r["alternative_estimates"]["markup"]
    sd = validation["untargeted_train_labor_share_sd"]
    text += f"""<p><strong>识别局限</strong>　劳动份额只能识别 (1 − α) / μ，不能单独识别弹性和毛加成。
把 μ 从 {fit["assumed_markup"]:.5g} 改到 {alt["assumed_markup"]:.5g}，α 为 {alt["parameters"]["alpha"]:.8f}，
加权平方误差之和为 {alt["objective"]:.8g}。折旧份额拟合值等于年折旧率乘平均存量收入比。</p>
<h2>未参与估计的检验矩与留出检验</h2>
<p>训练期劳动份额的总体标准差为 {100 * sd["observed"]:.4f} 个百分点，常数份额模型给出 {sd["fitted"]}。
下表汇总 {years["holdout"]} 年的误差。折旧份额以留出年实际存量和要素收入为条件，
净营业盈余份额由会计恒等式联系到另两项，不能作为独立的识别证据。</p>"""
    text += table(
        ("留出检验", "平均误差（百分点）", "均方根误差（百分点）"),
        (
            [
                _SHARES[k],
                number(100 * values["mean_error"], "+.5g"),
                number(100 * values["rmse"], ".5g"),
            ]
            for k, values in validation["holdout_errors"].items()
        ),
    )
    text += "<details><summary>逐年核对留出预测</summary>"
    text += table(
        ("年份", "份额", "观测", "拟合", "误差（百分点）"),
        (
            [
                row["year"],
                label,
                number(row[key]["actual"], ".5%"),
                number(row[key]["fitted"], ".5%"),
                number(100 * row[key]["error"], "+.5g"),
            ]
            for row in validation["holdout"]
            for key, label in _SHARES.items()
        ),
    )
    text += "</details>" + _estimation_policy(r) + _estimation_data(r)
    return {"index.html": page("资本弹性、折旧率与养老金政策", text, tuple(data)), **data}


def _paths(result):
    from .path_report import render

    return render(result)


def _ask(result):
    from .ask import render

    return render(result)


_RENDERERS = {
    "estimate_moments": _estimation,
    "ask": _ask,
    "run_model": _paths,
    "certify_box": _boxes,
    "scan_regions": _regions,
    "choose_policy": _choice,
    "compare_portfolio": _portfolio,
    "finance_policy": _financing,
}


def _files(record):
    name = record.get("tool")
    if not isinstance(name, str) or name not in _RENDERERS:
        raise SpecError("unsupported_report", "record.tool", "Expected an analysis record.")
    inputs = (record["arguments"]["source"],) if name == "estimate_moments" else ()
    return {
        "record.json": encode_json(record, pretty=True) + "\n",
        **_RENDERERS[name](record["result"], *inputs),
    }


def save_report(path: Path, record: dict) -> dict:
    if path.exists():
        raise SpecError("output_exists", "--output", "Choose a new report directory.")
    files = _files(record)
    path.mkdir(parents=True, exist_ok=False)
    for name, text in files.items():
        (path / name).write_text(text, encoding="utf-8", newline="")
    return {"path": str(path / "index.html"), "files": list(files), "tool": record["tool"]}


def verify_report(path: Path) -> dict:
    with (path / "record.json").open("rb") as stream:
        raw = stream.read(MAX_INPUT + 1)
    record = decode_json(raw)
    if not isinstance(record.get("tool"), str) or record["tool"] not in _RENDERERS:
        raise SpecError("unsupported_report", "record.tool", "Expected an analysis record.")
    replay(record)
    files = _files(json.loads(raw))
    for name, text in files.items():
        expected = text.encode("utf-8")
        with (path / name).open("rb") as stream:
            if stream.read(len(expected) + 1) != expected:
                raise SpecError(
                    "report_mismatch", name, "The report differs from its verified record."
                )
    return {"status": "reproduced", "tool": record["tool"], "verified_files": len(files)}
