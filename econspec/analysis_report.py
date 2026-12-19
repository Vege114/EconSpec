"""Deterministic, offline analysis reports. No downloaded HTML or code is trusted."""

from __future__ import annotations

import csv
import io
import json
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


_RENDERERS = {"scan_regions": _regions, "choose_policy": _choice}


def _files(record):
    name = record.get("tool")
    if not isinstance(name, str) or name not in _RENDERERS:
        raise SpecError("unsupported_report", "record.tool", "Expected an analysis record.")
    return {
        "record.json": encode_json(record, pretty=True) + "\n",
        **_RENDERERS[name](record["result"]),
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
