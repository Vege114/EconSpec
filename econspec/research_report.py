"""Self-contained study bundles with offline figures and deterministic integrity checks."""

from __future__ import annotations

import csv
import io
import json
import math
import zipfile
import zlib
from html import escape
from pathlib import Path

from .api import call_tool
from .jsonio import MAX_INPUT, decode_json, encode_json
from .model import SpecError, fields
from .records import make_record, validate_record
from .replay import replay
from .research import QUESTIONS

_COLORS = ("#006b5d", "#ce6434", "#45589c", "#974a82", "#8b681b", "#147499")
_METRICS = {"delta_W": "福利变化", "delta_d": "共享量变化", "gap_gain": "共享差距缩小量"}
_COLUMNS = (
    "rate",
    "status",
    "d",
    "W",
    "delta_d",
    "delta_W",
    "gap_gain",
    "joint",
    "kappa",
    "K_c2",
    "sharing_slope",
    "subsidy",
    "tax",
    "government_balance",
    "residual",
)


def _csv(result):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["eta1", "eta2", *_COLUMNS, "error"])
    for case in result["series"]:
        for row in case["points"]:
            writer.writerow(
                [
                    case["eta1"],
                    case["eta2"],
                    *(row.get(k) for k in _COLUMNS),
                    row.get("error", {}).get("code", ""),
                ]
            )
    return out.getvalue()


def _axis(lo, hi):
    step = (hi - lo) / 4
    if not step:
        return [-1, -0.5, 0, 0.5, 1]
    unit = 10 ** math.floor(math.log10(step))
    step = next(x for x in (unit, 2 * unit, 2.5 * unit, 5 * unit, 10 * unit) if x >= step)
    return [i * step for i in range(math.floor(lo / step), math.ceil(hi / step) + 1)]


def _figure(result, metric):
    cases = result["series"]
    values = [0.0, *(p[metric] for c in cases for p in c["points"] if p["status"] == "verified")]
    ticks = _axis(min(values), max(values))
    end = max(p["rate"] for p in cases[0]["points"])

    def x(rate):
        return 94 + 660 * (rate / end)

    def y(value):
        return 281 - 244 * (value - ticks[0]) / (ticks[-1] - ticks[0])

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 790 345" role="img" aria-label="{_METRICS[metric]}随补贴率的变化">',
        '<g fill="#475a60" font-family="system-ui,sans-serif" font-size="15">',
    ]
    for t in ticks:
        color = "#536c73" if t == 0 else "#dbe4e3"
        out.append(
            f'<path d="M94 {y(t):.3f}h660" stroke="{color}" stroke-width="1"/>'
            f'<text x="82" y="{y(t) + 5:.3f}" text-anchor="end">{t:.4g}</text>'
        )
    for i in range(6):
        r = i * end / 5
        out.append(f'<text x="{x(r):.3f}" y="308" text-anchor="middle">{r:.4g}</text>')
    out.append('<text x="424" y="338" text-anchor="middle">补贴率</text>')
    focus = x(result["focus_rate"])
    out.append(
        f'<path d="M{focus:.3f} 31V281" stroke="#69777b" stroke-dasharray="4 4"/>'
        f'<text x="{focus:.3f}" y="21" text-anchor="middle">{result["focus_rate"]:.2%}</text>'
    )
    for idx, case in enumerate(cases):
        color = _COLORS[idx]
        segments = []
        dots = []
        move = True
        for p in case["points"]:
            if p["status"] != "verified":
                move = True
                continue
            a, b = x(p["rate"]), y(p[metric])
            segments.append(f"{'M' if move else 'L'}{a:.3f} {b:.3f}")
            move = False
            radius = 5 if p["rate"] == result["focus_rate"] else 2.6
            dots.append(
                f'<circle cx="{a:.3f}" cy="{b:.3f}" r="{radius}" fill="{color}" stroke="white">'
                f"<title>η₁={case['eta1']:g}, η₂={case['eta2']:g} · {p['rate']:.3%} · {p[metric]:+.7f}</title></circle>"
            )
        dash = ("", "9 4", "3 4", "12 4 3 4", "2 2", "8 3 2 3")[idx]
        out.append(
            f'<path d="{" ".join(segments)}" fill="none" stroke="{color}" stroke-width="2.6" stroke-dasharray="{dash}"/>'
        )
        out.extend(dots)
    return "".join(out) + "</g></svg>"


def _assumptions(result):
    text = {k: v[1] for k, v in QUESTIONS.items()}
    if result["assumptions"]["sharing"] == "higher_quantity":
        text["sharing"] = "共享量超过无政策市场。"
    return {k: {"choice": v, "meaning": text[k]} for k, v in result["assumptions"].items()}


def _html(result, proof, template):
    summary = result["summary"]
    focus = result["focus_rate"]
    legend = []
    rows = []
    accounts = []
    intervals = []
    margins = []
    labels = {**_METRICS, "sharing_slope": "共享量变化方向"}
    for idx, case in enumerate(result["series"]):
        label = f"{case['eta1']:g} / {case['eta2']:g}"
        dot = f'<i style="background:{_COLORS[idx]}"></i>'
        legend.append(f"<span>{dot}{label}</span>")
        checks = case["branch_checks"]
        smallest = checks["minimum_margins"]
        if smallest:
            margins.append(
                f"<tr><th>{dot}{label}</th>"
                + "".join(
                    f"<td>{smallest[k]['value']:.4g} <small>({smallest[k]['rate']:.3%})</small></td>"
                    for k in (
                        "storage_labor_share",
                        "compute_labor_share",
                        "production_compute_share",
                        "innovation_compute_share",
                        "innovation_net_price_ratio",
                    )
                )
                + f"<td>{len(checks['switches'])} / {len(checks['unresolved_intervals'])}</td></tr>"
            )
        else:
            margins.append(f'<tr><th>{dot}{label}</th><td colspan="6">无已核验点</td></tr>')
        for crossing in case["crossings"]:
            direction = "正转负" if crossing["from_sign"] > 0 else "负转正"
            intervals.append(
                f"<tr><th>{dot}{label}</th><td>{labels[crossing['metric']]}</td>"
                f"<td>{direction}</td><td>{crossing['lower']:.9%}</td>"
                f"<td>{crossing['upper']:.9%}</td></tr>"
            )
        for interval in case["unresolved_intervals"]:
            intervals.append(
                f"<tr><th>{dot}{label}</th><td>{labels[interval['metric']]}</td>"
                f"<td>未定位</td><td>{interval['lower']:.9%}</td>"
                f"<td>{interval['upper']:.9%}</td></tr>"
            )
        r = next(p for p in case["points"] if p["rate"] == focus)
        if r["status"] != "verified":
            rows.append(
                f'<tr><th>{label}</th><td colspan="6">未求解 · {escape(r["error"]["code"])}</td></tr>'
            )
            continue
        answer = {True: "同时改善", False: "未同时改善", None: "待定"}[r["joint"]]
        rows.append(
            f"<tr><th>{dot}{label}</th><td>{case['baseline']['d']:.6f}</td>"
            f"<td>{r['d']:.6f}</td><td>{case['planner']['d']:.6f}</td>"
            f"<td>{r['gap_gain']:+.6f}</td><td>{r['delta_W']:+.6f}</td><td>{answer}</td></tr>"
        )
        z = r["solution"]
        accounts.append(
            f"<tr><th>{label}</th>"
            + "".join(
                f"<td>{z[k]:.6f}</td>"
                for k in (
                    "compute_bill",
                    "entrant_payment",
                    "subsidy",
                    "tax",
                    "household_profit",
                    "government_balance",
                )
            )
            + "</tr>"
        )
    figures = "".join(
        f"<figure><h3>{caption}</h3>{_figure(result, key)}</figure>"
        for key, caption in _METRICS.items()
    )
    notes = "".join(
        f"<li>{escape(item['text'])} <code>{escape(item['based_on'])}</code></li>"
        for item in result["findings"]
    )
    assumptions = "".join(f"<li>{escape(v['meaning'])}</li>" for v in _assumptions(result).values())
    questions = "".join(f"<li>{escape(q)}</li>" for q in result["open_questions"])
    checked = proof["status"] == "checked"
    proof_text = (
        f"Lean 已核验 {len(proof['axioms'])} 条定理及其公理依赖。"
        if checked
        else "已附 Lean 源码，本次未运行内核核验。"
    )
    residuals = [
        p["residual"]
        for case in result["series"]
        for p in case["points"]
        if p["status"] == "verified"
    ]
    audit = (
        f"每个已核验点都重新检查原始决策、资金流与市场，最大归一化残差为 {max(residuals):.3g}。"
        if residuals
        else "没有通过核验的样本，请检查参数范围。"
    )
    if not intervals:
        intervals.append('<tr><td colspan="5">已求解的样本间未检测到变号。</td></tr>')
    if not accounts:
        accounts.append('<tr><td colspan="7">关注点没有通过核验的样本。</td></tr>')
    interpretation = (
        "与社会最优的差距缩小"
        if result["assumptions"]["sharing"] == "closer_to_planner"
        else "共享量增加"
    )
    lead = escape(result["answer"]["text"])
    if template == "2":
        lead = (
            escape(result["focus_answer"]["text"])
            + "</p>\n<h2>全部补贴率的探索结果</h2>\n<p>"
            + lead
        )
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>创新算力补贴 · EconSpec 研究记录</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f6f7f3;color:#172f32;font:16px/1.7 system-ui,sans-serif}}
main{{max-width:1120px;margin:0 auto;padding:32px 5% 60px}}header,.legend,footer{{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}}
header{{padding:0 0 20px;border-bottom:2px solid #155d54;font-size:15px;color:#155d54}}b{{font-size:20px}}
h1{{font:700 clamp(26px,3.5vw,40px)/1.4 Georgia,serif;margin:36px 0 16px;max-width:23em}}
h2{{margin:42px 0 12px;font-size:22px}}h3{{margin:0 0 13px;font-size:16px}}p{{max-width:56em}}
.lead{{font-size:18px;color:#1c5d55}}.table{{overflow:auto}}table{{border-collapse:collapse;width:100%;background:white;white-space:nowrap;font-size:14px;font-variant-numeric:tabular-nums}}
td,th{{text-align:right;padding:11px;border-bottom:1px solid #dae3df}}th:first-child{{text-align:left}}thead th{{color:#4e6866;background:#e5efeb}}
.legend{{justify-content:flex-start;font-size:14px}}i{{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:9px}}
figure{{margin:16px 0;background:#fff;border:1px solid #dee6e0;padding:18px;border-radius:8px;break-inside:avoid}}
svg{{display:block;width:100%;max-width:790px;margin:auto}}li{{margin:7px 0}}ul{{padding-left:21px}}
code,small{{color:#4a6464;font-size:13px;overflow-wrap:anywhere}}a{{color:#106453}}footer{{margin-top:30px;border-top:1px solid #adbfba;padding:20px 0;justify-content:flex-start}}
@media(max-width:520px){{main{{padding:20px 14px}}figure{{padding:8px}}svg text{{font-size:21px}}}}
@media print{{body{{background:#fff;font-size:11pt}}main{{padding:0}}table{{font-size:9pt}}td,th{{padding:4px}}h2{{break-after:avoid}}figure,table{{break-inside:avoid}}svg{{max-height:70mm}}}}
</style></head><body><main>
<header><b>EconSpec</b><span>政策研究记录　/　创新算力补贴</span></header>
<h1>{escape(result["question"])}</h1>
<p class="lead">{lead}在 {summary["positive_rates"]} 个正补贴样本中，{summary["joint_improvements"]} 个点同时满足{interpretation}和福利提高，{summary["joint_rejections"]} 个未同时改善，{summary["undetermined_positive"]} 个待定。</p>
<p>计入每组弹性的零补贴基准，共尝试 {summary["attempted"]} 个点，核验通过 {summary["verified"]} 个，未求解 {summary["unsolved"]} 个。计数反映所选网格，不能解释为政策成功概率。</p>
<h2>补贴率 {focus:.2%} 下的比较</h2>
<div class="table"><table><thead><tr><th>生产 / 创新弹性</th><th>基准共享</th><th>补贴后共享</th><th>最优共享</th><th>差距缩小量</th><th>福利变化</th><th>结论</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
<p><small>差距缩小量为基准绝对差距减去政策后的绝对差距。正值表示更接近社会最优。福利按对数消费减去隐私成本计算。</small></p>
<h2>比较静态与变号区间</h2><div class="legend">生产 / 创新弹性　{"".join(legend)}</div>
{figures}<p>图中虚线竖标表示关注补贴率，各点之间用直线连接。交点另用二分法定位，未证明其唯一性。当前模型没有外生容量上限，核验只覆盖内点。</p>
<div class="table"><table><thead><tr><th>生产 / 创新弹性</th><th>变号指标</th><th>方向</th><th>补贴率下端</th><th>补贴率上端</th></tr></thead><tbody>{"".join(intervals)}</tbody></table></div>
<p><small>“共享量变化”比较当前共享量与零补贴值。“共享量变化方向”对应 CSV 中的 sharing_slope，只表示共享量对补贴率的局部导数符号。端点为数值近似，原始区间保存在 study.json。</small></p>
<ul>{notes}</ul>
<h2>政府收支与利润归属</h2>
<div class="table"><table><thead><tr><th>生产 / 创新弹性</th><th>创新算力原价总额</th><th>企业净付</th><th>政府补贴</th><th>家庭税额</th><th>家庭净分红</th><th>财政结余</th></tr></thead><tbody>{"".join(accounts)}</tbody></table></div>
<p>生产部门按原价支付。家庭得到全部产品线利润扣除进入成本后的净额。{audit}</p>
<h2>有没有碰到约束边界？</h2>
<p>表中列出已核验样本的最小份额或比率，括号内为对应的补贴率。创新净价比等于创新部门实付单价除以供给单价。各项严格为正才满足内点要求。</p>
<div class="table"><table><thead><tr><th>生产 / 创新弹性</th><th>存储劳动</th><th>算力劳动</th><th>生产算力</th><th>创新算力</th><th>创新净价比</th><th>切换 / 未定区间</th></tr></thead><tbody>{"".join(margins)}</tbody></table></div>
<p><small>只比较相邻的已核验样本。任一端未求解的区间单列为未定，不能从已有样本推断该区间的分支。</small></p>
<h2>假设与证据范围</h2><ul>{assumptions}</ul>
<p>{proof_text}证明范围包括财政恒等式和给定内点、响应方程等前提下的局部方向。表 1 的局部结论仅适用于原始校准的零补贴点。有限补贴的结果来自数值求解。</p>
<p>基准经济来自谢丹夏、魏文石、李尧《数据与算力经济》，DOI 10.19744/j.cnki.11-1235/f.2026.0033。补贴机制为另设的反事实。</p>
<h2>未决问题</h2><ul>{questions}</ul>
<footer><a href="plan.json">研究计划</a><a href="model.json">模型</a><a href="assumptions.json">假设</a><a href="equations.json">方程来源</a><a href="points.csv">网格数据</a><a href="findings.json">结论依据</a><a href="study.json">实验记录</a><a href="Fiscal.lean">Lean 源码</a><a href="proof.json">证明记录</a><a href="REPLAY.md">复算说明</a></footer>
</main></body></html>"""


def _files(study, proof):
    version = validate_record(study)
    if validate_record(proof) != version:
        raise SpecError("study_mismatch", "proof.json", "Inconsistent evidence formats.")
    template = study.get("template_version", "1")
    data = study["result"]
    audit = proof["result"]
    files = {
        "points.csv": _csv(data),
        "Fiscal.lean": audit["source"],
        "lean-toolchain": audit["toolchain"] + "\n",
        "index.html": _html(data, audit, template),
        "REPLAY.md": """# EconSpec 1.0 研究复算

使用 Python 3.11 或以上版本和 EconSpec 1.0.0。打开 index.html 阅读报告。
在安装了 EconSpec 的环境中，从研究包的上级目录运行以下命令，将 STUDY 替换为本目录名。

```sh
python3 -m econspec replay STUDY/study.json
python3 -m econspec verify-study STUDY
python3 -m econspec research STUDY/plan.json --output NEW_STUDY
```

已核验的证明记录需要 Lean 4.24.0。未核验的包可给 verify-study 增加 --check。
如果收到的是网页下载的 ZIP，直接运行 `python3 -m econspec verify-study econspec-study.zip`。
重放使用随包模板重建证明，不执行记录中保存的代码。请核对来源、税制和福利口径。

## 结果约定

- `delta_d` 与 `delta_W` 分别是共享量和福利相对于同参数无补贴市场的变化。
- `gap_gain` 为基准绝对差距减去补贴后绝对差距。正值表示更接近社会最优。
- `sharing_slope` 是局部导数的符号判据，数值本身不能解释为导数大小。
- `joint` 同时检查研究计划指定的共享标准与福利提高。空白表示基准点、变化接近容差或未求解。
- `study.json` 的 answer 检查是否存在同时改善的样本，claim 检查所有正补贴样本是否都改善。
  两者只覆盖给定网格。零补贴作为参照，不参加量词判断。
""",
        **{metric + ".svg": _figure(data, metric) for metric in _METRICS},
    }
    findings = ("answer", "claim", "findings", "open_questions")
    if template == "2":
        findings = ("focus_answer", *findings)
        files["REPLAY.md"] = (
            files["REPLAY.md"]
            .replace("EconSpec 1.0 研究复算", "EconSpec 研究复算（记录格式 2，报告模板 2）")
            .replace("和 EconSpec 1.0.0。", "和支持格式 2 的 EconSpec（自 1.0.1 起）。")
            + "- 先阅读 `focus_answer.primary` 的主设定判断，再看 `focus_answer.scenarios` 的同一补贴率比较。\n"
        )
    for key, value in (
        ("study", study),
        ("proof", proof),
        ("model", data["model"]),
        ("plan", study["arguments"]["plan"]),
        ("assumptions", _assumptions(data)),
        ("equations", data["compiled"]),
        ("findings", {k: data[k] for k in findings}),
    ):
        files[key + ".json"] = encode_json(value, pretty=True) + "\n"
    return files


def _bundle(record: dict, *, check: bool):
    name = "check_fiscal_lean" if check else "export_fiscal_lean"
    proof = make_record(name, {}, call_tool(name, {}))
    if validate_record(record) == "1":
        proof.pop("format_version")
    return _files(record, proof), proof["result"]["status"]


def study_zip(arguments: dict) -> bytes:
    """Recompute from a confirmed plan. No server path or report text can be supplied."""
    fields(arguments, "arguments", ("plan", "check"))
    if not isinstance(arguments["check"], bool):
        raise SpecError("invalid_check", "arguments.check", "Use a boolean for Lean verification.")
    record = call_tool("export_research", {"plan": arguments["plan"]})
    files, _ = _bundle(record, check=arguments["check"])
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, text in files.items():
            # A fixed timestamp keeps repeated downloads comparable.
            info = zipfile.ZipInfo(name)
            info.external_attr = 0o100644 << 16
            archive.writestr(info, text.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
    return data.getvalue()


def save_study(path: Path, record: dict, *, check: bool) -> dict:
    if path.exists():
        raise SpecError(
            "output_exists", "--output", f"Choose a new directory. {path} already exists."
        )
    files, status = _bundle(record, check=check)
    try:
        path.mkdir(parents=True, exist_ok=False)
        for filename, content in files.items():
            (path / filename).write_text(content, encoding="utf-8", newline="")
    except OSError as exc:
        raise SpecError("io_error", "--output", str(exc)) from exc
    return {
        "path": str(path / "index.html"),
        **(
            {"focus_answer": record["result"]["focus_answer"]}
            if "template_version" in record
            else {}
        ),
        "summary": record["result"]["summary"],
        "proof": status,
        "files": len(files),
    }


def verify_study(path: Path, *, check: bool = False) -> dict:
    """Regenerate economics from inputs, then regenerate derived files from audited records."""

    def read(handle, name):
        with handle:
            raw = handle.read(MAX_INPUT + 1)
        if len(raw) > MAX_INPUT:
            raise SpecError("input_too_large", name, "Study file exceeds 4 MiB.")
        return raw

    if path.is_dir():
        return _verify_files(lambda name: read((path / name).open("rb"), name), check)
    try:
        # Open only known files in memory. Never extract paths from a downloaded ZIP.
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise SpecError("study_mismatch", "archive", "Duplicate names in study archive.")
            result = _verify_files(lambda name: read(archive.open(name), name), check)
            if result["verified_files"] != len(names):
                raise SpecError("study_mismatch", "archive", "Unexpected file in study archive.")
            return result
    except (KeyError, zipfile.BadZipFile, RuntimeError, EOFError, zlib.error) as exc:
        raise SpecError("invalid_archive", "archive", "Expected an intact study ZIP file.") from exc


def _verify_files(read, check):
    documents = []
    for name, allowed in (
        ("study.json", ("run_research",)),
        ("proof.json", ("export_fiscal_lean", "check_fiscal_lean")),
    ):
        raw = read(name)
        record = decode_json(raw)
        if record.get("tool") not in allowed:
            raise SpecError("unsupported_replay", name, "Unexpected study record.")
        replay(record)
        documents.append(json.loads(raw))
    study, proof = documents
    files = _files(study, proof)
    for name, content in files.items():
        if read(name) != content.encode("utf-8"):
            raise SpecError(
                "study_mismatch", name, "File differs from the reproducible study record."
            )
    status = proof["result"]["status"]
    if check and status != "checked":
        status = call_tool("check_fiscal_lean", {})["status"]
    return {
        "status": "reproduced",
        "format_version": study.get("format_version", "1"),
        "template_version": study.get("template_version", "1"),
        "proof": status,
        "verified_files": len(files),
        "summary": study["result"]["summary"],
    }
