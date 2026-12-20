"""Rebuild the self-contained EconSpec v3.0 shuttle exhibit from its public audit.

Run from any directory with Python 3.10+ (standard library only).
    python3 tools/shuttle_exhibit.py
    python3 tools/shuttle_exhibit.py --check
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from decimal import Decimal, localcontext
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "v3.0"
GROUPS = {
    "G0": ("基准", "高峰去程最高支付意愿为 360 元，返程为 140 元。"),
    "G1": ("空驶调度更贵", "集中空驶时，边际调度成本的增幅为基准的 3 倍。"),
    "G2": ("高峰去程需求较弱", "高峰去程最高支付意愿从 360 元降至 240 元，其余设定同 G0。"),
    "G3": ("返程需求更强", "返程最高支付意愿从 140 元升至 220 元。"),
    "G4": ("返程弱、调度便宜", "返程最高支付意愿降至 95 元，空驶边际成本增幅降至基准的 3/8。两项同时改变。"),
}
MODES = {"low": "0", "high": "3/4"}
CS = ("cs_out", "cs_in", "cs_total")
TRIPS = ("empty_in_peak", "loaded_out", "loaded_in", "loaded_out_peak", "loaded_in_peak")
METRICS = CS + TRIPS
EPS = Decimal("0.00001")  # 万元, applied before display conversion or rounding.


def _index(path: Path, *keys: str) -> dict:
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as src:
        for row in csv.DictReader(src):
            key = tuple(row[k] for k in keys)
            if key in rows:
                raise ValueError(f"{path.name}: duplicate {key}")
            rows[key] = row
    return rows


def _require(ok: bool, context: str) -> None:
    if not ok:
        raise ValueError(f"Inconsistent main audit: {context}")


def _measure(row: dict) -> dict:
    values = {key: Decimal(row[key]) for key in METRICS}
    _require(all(v.is_finite() for v in values.values()), "non-finite value")
    _require(abs(values["cs_out"] + values["cs_in"] - values["cs_total"]) < Decimal("1e-28"),
             "directional surplus")
    if "recorded_cs" in row:
        _require(abs(Decimal(row["recorded_cs"]) - values["cs_total"]) < Decimal("1e-12"),
                 "recorded surplus")
    return values


def _display(values: dict) -> dict:
    # The two natural units are 10,000 yuan and 100 vehicle trips / groups.
    return {k: float(round(v * (10000 if k in CS else 100), 10)) or 0 for k, v in values.items()}


def load_data(audit_dir: Path) -> dict:
    """Reconcile all three grains before rendering this fixed, narrated case."""
    totals = _index(audit_dir / "summary.csv", "scenario")
    periods = _index(audit_dir / "periods.csv", "scenario", "period")
    pairs = _index(audit_dir / "effects.csv", "group", "rho")
    audit = json.loads((audit_dir / "audit.json").read_text(encoding="utf-8"))
    cases = {(f"{g.lower()}_{m}_{s}",) for g in GROUPS for m in MODES for s in ("base", "policy")}
    _require(set(totals) == cases and set(audit["diagnostics"]) == {x[0] for x in cases},
             "20 scenarios")
    _require(set(periods) == {(case, str(i)) for case, in cases for i in range(1, 5)},
             "four operating periods per scenario")
    _require(set(pairs) == {(g, rho) for g in GROUPS for rho in MODES.values()}, "10 comparisons")
    data = {}
    with localcontext() as ctx:
        ctx.prec = 80
        for group, (label, detail) in GROUPS.items():
            item = {"label": label, "detail": detail}
            for mode, rho in MODES.items():
                row = pairs[group, rho]
                effect = _measure(row)
                # Guard the explanatory copy. Unexpected signs must prompt review.
                good = group == "G2"
                _require(effect["cs_total"] > EPS if good else effect["cs_total"] < -EPS,
                         f"{group} {mode} net direction")
                _require(row["sign"] == ("positive" if good else "negative") and
                         row["status"] == ("candidate_supported" if good else "candidate_refuted"),
                         f"{group} {mode} candidate status")
                _require(effect["cs_out"] > 0 > effect["cs_in"] and
                         effect["loaded_out"] > 0 > effect["loaded_in"] and
                         effect["empty_in_peak"] > 0, f"{group} {mode} directions")
                sides = {}
                for side in ("base", "policy"):
                    name = f"{group.lower()}_{mode}_{side}"
                    diag = audit["diagnostics"][name]
                    _require(list(map(Decimal, diag["peak_probability"])) == [Decimal("0.5")] * 4,
                             f"{name} peak probabilities")
                    total = _measure(totals[name,])
                    steps = [_measure(periods[name, str(i)]) for i in range(1, 5)]
                    _require(all(abs(sum(step[k] for step in steps) - total[k]) < Decimal("1e-28")
                                 for k in METRICS), f"{name} period totals")
                    sides[side] = steps + [total]
                # Last row uses the audited, unrounded difference, independently
                # matched to policy minus base. Periods are already probability weighted.
                diffs = [{k: p[k] - b[k] for k in METRICS}
                         for b, p in zip(sides["base"], sides["policy"])]
                _require(all(abs(diffs[-1][k] - effect[k]) < Decimal("1e-28") for k in METRICS),
                         f"{group} {mode} policy minus baseline")
                diffs[-1] = effect
                item[mode] = {k: [_display(r) for r in rows]
                              for k, rows in {**sides, "delta": diffs}.items()}
            data[group] = item
    return data


def _signed(v: float) -> str:
    return f"{v:+.2f}".replace("-", "−")


def render_svg(data: dict) -> str:
    """Paired horizontal bars share a zero and a scale across all ten effects."""
    ink, muted, rule = "#172e36", "#50646a", "#dbe1dd"
    gain, loss = "#007c6d", "#b14128"
    lines = [
        (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 940 490" width="940" height="490" '
            'role="img" aria-labelledby="title desc" lang="zh-CN">'
        ),
        '<title id="title">空车返站补贴对全节双向预期消费者剩余的影响</title>',
        (
            '<desc id="desc">单位为元。每期高峰概率为 50%。五组内均未见符号反转。'
            '仅 G2 的两项合计差额为正。各组依次列出独立和持续高峰的政策差额。</desc>'
        ),
        '<rect width="940" height="490" fill="#faf9f4"/>',
        (
            '<g font-family="Arial, PingFang SC, Microsoft YaHei, sans-serif" fill="#172e36" '
            'style="font-variant-numeric:tabular-nums">'
        ),
    ]

    def label(x, y, value, size=17, color=ink, anchor="start", weight=400):
        lines.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                     f'fill="{color}" text-anchor="{anchor}">{value}</text>')

    label(28, 42, "空车返站补贴改变了多少乘客剩余？", 27, weight=700)
    label(28, 73, "全节双向预期消费者剩余之差（元）　有补贴 − 无补贴", 17, muted)
    label(28, 117, "事前登记组", 16, muted)
    for x, title in ((237, "独立高峰　ρ = 0"), (587, "高峰易连续　ρ = 3/4")):
        label(x, 117, title, 17, weight=600)
    for i, (group, item) in enumerate(data.items()):
        y = 163 + 56 * i
        if i == 2:
            lines.append(f'<rect x="16" y="{y - 28}" width="908" height="56" fill="#e5f2ed"/>')
        lines.append(f'<path d="M22 {y-28}H918" stroke="{rule}"/>')
        label(28, y + 6, group, 17, weight=700)
        label(70, y + 6, item["label"], 17)
        for mode, zero in (("low", 414), ("high", 764)):
            value = item[mode]["delta"][-1]["cs_total"]
            length = value * 0.41
            color = gain if length > 0 else loss
            lines.append(f'<rect x="{zero+min(0,length):.3f}" y="{y-9}" width="{abs(length):.3f}" '
                         f'height="18" fill="{color}"/>')
            label(zero + 146, y + 6, _signed(value), 19, color, "end", 600)
    lines.append(f'<path d="M22 415H918" stroke="{rule}"/>')
    for x in (414, 764):
        lines.append(f'<path d="M{x} 135V415" stroke="#81908d"/>')
        label(x, 131, "0", 13, muted, "middle")
    label(28, 444, "每期高峰概率均为 50%。仅 G2 两项为正，五组均未见组内反转。", 17, weight=600)
    label(28, 472, "EconSpec v3.0　｜　20 个假设情景的一阶候选。按未舍入值和 0.10 元容差判定。", 15, muted)
    return "\n".join(lines + ["</g>", "</svg>", ""])


# Kept inline so reproducing the exhibit needs no asset bundler, CDN or server.
HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:">
<meta name="description" content="旅游节接驳车的五组事前对照。比较高峰当期空车返站补贴对两个方向乘客剩余与载客量的影响。">
<title>补贴空车返站，谁得谁失？ · EconSpec v3.0</title>
<style>
:root{--paper:#f8f7f1;--ink:#172e36;--muted:#51646a;--line:#d5dcd8;--gain:#007363;--loss:#ac3c24;
  --selected:#e1eee8;--field:#fdfdf9;--serif:"Songti SC",STSong,"Noto Serif CJK SC",SimSun,serif}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.65 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main,header,footer{max-width:1160px;margin:auto;padding:0 36px}
h1,h2,h3,p,figure{margin:0}
h1,h2{font-family:var(--serif);line-height:1.32}
h1{font-size:clamp(32px,3.75vw,52px);letter-spacing:-.045em}
h2{font-size:clamp(22px,2vw,28px)}
h3{font-size:17px;line-height:1.5}
a{color:inherit;text-decoration-color:#93a79e;text-underline-offset:5px}
a:hover{color:var(--gain);text-decoration-color:currentColor}
button,summary{cursor:pointer}
button{font:inherit;color:inherit;appearance:none;background:none;border:0;padding:0;text-align:left}
button:focus-visible,summary:focus-visible,a:focus-visible{outline:3px solid #aa7322;outline-offset:3px}
small,.muted{color:var(--muted);font-size:14px}
.gain{color:var(--gain)}
.loss{color:var(--loss)}
.mast,.brand,nav,.subhead,.detail-top,.choices,.summary-line{display:flex;align-items:center}
.mast{min-height:65px;justify-content:space-between;border-bottom:1px solid var(--line)}
.brand{gap:10px;font:bold 22px Georgia,serif}
.brand span{font:500 13px/1.1 -apple-system,BlinkMacSystemFont,sans-serif;letter-spacing:.06em;border-left:1px solid #b0bdb8;padding-left:12px;margin-left:3px}
nav{gap:22px;font-size:14px}
.intro{display:grid;grid-template-columns:1.56fr 1fr;gap:24px;align-items:center;padding:32px 0 28px}
.intro p{max-width:39em;line-height:1.85;margin-top:12px;text-wrap:pretty}
.intro b{white-space:nowrap}
.landscape{width:100%;display:block}
.coverage{display:flex;gap:18px;flex-wrap:wrap;align-items:center;padding:12px 0;border-top:2px solid var(--ink);border-bottom:1px solid var(--line)}
.coverage b{font-size:16px}
.coverage span{font-size:14px;color:var(--muted)}
.explorer{display:grid;grid-template-columns:minmax(360px,40%) minmax(0,1fr);gap:clamp(24px,3.6vw,48px);padding:24px 0 27px}
.subhead,.detail-top,.summary-line{justify-content:space-between}
.subhead{margin-bottom:12px}
.subhead a{font-size:14px;color:var(--muted)}
.group-row{display:grid;grid-template-columns:38px 1fr 77px 79px;align-items:center;gap:2px;text-align:right;width:100%;padding:0 12px}
.group-row span:first-child,.group-row span:nth-child(2){text-align:left}
.group-label{font-size:13px;color:var(--muted);height:30px}
#groups button{height:47px;border-top:1px solid var(--line);font-size:15px}
#groups button span:nth-child(2){font-size:14px}
#groups button:last-child{border-bottom:1px solid var(--line)}
#groups button:hover,.contrast:hover,.choices button:hover{background:#edf1ea}
#groups button[aria-pressed=true]{background:var(--selected);box-shadow:inset 4px 0 var(--gain);font-weight:650}
.group-note{font-size:14px;color:var(--muted);margin-top:14px}
.mobile-guide{display:none}
#assumption{margin:7px 0 16px;line-height:1.55}
.contrast{border:1px solid #c9d2ce;background:var(--field);width:100%;border-radius:7px;padding:11px 17px;display:block}
.contrast+.contrast{margin-top:10px}
.contrast[aria-pressed=true]{border-color:#435f58;box-shadow:0 0 0 .5px #435f58}
.contrast .status{display:inline-block;width:14px;height:14px;border:1px solid #82958c;border-radius:100%;vertical-align:-1px;margin-right:9px}
.contrast[aria-pressed=true] .status{background:var(--gain);box-shadow:inset 0 0 0 3px var(--field);border-color:var(--gain)}
.summary-line{gap:8px}
.summary-line small{margin-left:7px;font-size:13px}
.summary-line strong{font-size:26px;line-height:1.25;font-family:Arial,sans-serif;letter-spacing:-.025em;white-space:nowrap}
.breakdown{display:grid;grid-template-columns:auto 1fr auto;align-items:center;gap:12px;margin-top:10px;font-size:15px}
.breakdown>span:first-child{text-align:right}
.breakdown>span:first-child,.breakdown>span:last-child{width:105px;white-space:nowrap}
.track{position:relative;display:block;height:12px;background:#eff0ea}
.track:before{position:absolute;content:"";left:50%;width:1px;top:-4px;bottom:-4px;background:#748b83;z-index:1}
.track i{position:absolute;top:0;bottom:0}
.track .gain{left:50%;background:var(--gain)}
.track .loss{right:50%;background:var(--loss)}
#mechanism{margin-top:13px;font-size:15px}
#mechanism b{white-space:nowrap}
#persistence{margin-top:4px}
.detail{border-top:2px solid var(--ink);padding:24px 0 0}
.detail-top{gap:12px;flex-wrap:wrap}
.choices{gap:3px;border:1px solid #becbc5;border-radius:6px;background:var(--field);padding:3px}
.choices button{font-size:14px;padding:7px 14px;border-radius:4px;text-align:center}
.choices button[aria-pressed=true]{background:var(--ink);color:white}
.detail>.muted{margin:8px 0 18px}
.tables{display:grid;gap:clamp(22px,3.5vw,44px);grid-template-columns:repeat(2,minmax(0,1fr))}
table{border-collapse:collapse;font-variant-numeric:tabular-nums;width:100%;font-size:15px}
caption{text-align:left;font-size:17px;font-weight:650;margin-bottom:8px}
caption small{font-weight:400}
th,td{text-align:right;white-space:nowrap;padding:9px 8px;font-weight:400;border-bottom:1px solid var(--line)}
thead th{font-size:14px;color:var(--muted);padding:7px 8px;border-bottom:1px solid #9facaa}
th:first-child{text-align:left}
.tables table{table-layout:fixed}
.tables th:first-child{width:16%}
.tables td{position:relative}
.tables .track{height:3px;margin-top:4px;background:#e9ebe5}
.tables .track:before{top:-1px;bottom:-1px;background:#abb8b0}
#trips .track i{background:#54717c}
tfoot th,tfoot td{font-weight:650;background:#ebece5;border:none}
details{border-block:1px solid var(--line);margin:22px 0}
summary{padding:13px 0;font-weight:550}
details[open]{padding-bottom:18px}
#levels{max-width:790px}
#levels tbody tr:nth-child(3) th,#levels tbody tr:nth-child(3) td{font-weight:600}
.notes{display:grid;grid-template-columns:1fr 1fr;gap:28px 44px;margin:28px 0}
.notes p{color:var(--muted);font-size:14px;line-height:1.85;margin-top:7px}
footer>div{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:12px;padding:18px 0 32px;border-top:1px solid var(--line);font-size:13px;color:var(--muted)}
@media(max-width:1020px){
 main,header,footer{padding-inline:24px}
 .intro{grid-template-columns:1.7fr 1fr}
 .group-row{grid-template-columns:29px 1fr 65px 67px;padding:0 8px}
 .coverage{gap:6px 18px}
 .summary-line strong{font-size:23px}
 .summary-line small{display:block;margin-left:23px}
 .breakdown{gap:7px;font-size:14px}
 .breakdown>span:first-child,.breakdown>span:last-child{width:95px}
}
@media(max-width:880px){
 .intro{grid-template-columns:1fr 260px;gap:10px;padding:22px 0}
 .intro p{font-size:15px}
 .explorer{display:block;padding:14px 0 20px}
 .explorer aside .subhead,.group-label,.group-note,#groups span:not(:first-child){display:none}
 #groups{display:grid;grid-template-columns:repeat(5,1fr);gap:6px;margin-bottom:15px}
 #groups button{display:block;border:1px solid #c2cdc7;border-radius:5px;height:44px;background:var(--field)}
 #groups button span:first-child{display:block;text-align:center}
 #groups button[aria-pressed=true]{box-shadow:none;border-color:var(--gain)}
 .summary-line small{display:inline;margin-left:6px}
 .mobile-guide{display:block;margin:14px 0 0;font-size:14px}
 .tables{grid-template-columns:1fr;gap:22px}
 .notes{grid-template-columns:1fr;gap:18px}
}
@media(max-width:680px){
 main,header,footer{padding-inline:18px}
 .brand{font-size:20px;gap:7px}
 .brand span,.landscape{display:none}
 .mast{min-height:56px}
 nav{font-size:13px;gap:14px}
 .intro{display:block}
 h1{font-size:clamp(24px,7.6vw,32px)}
 .intro p{margin-top:9px}
 .coverage{display:block;padding:10px 0}
 .coverage b,.coverage span{display:block}
 .coverage span{margin-top:4px}
 .contrast{padding:12px}
 .contrast .summary-line b{font-size:15px}
 .summary-line small{display:block;margin-left:23px}
 .summary-line strong{font-size:23px}
 .breakdown>span:first-child,.breakdown>span:last-child{width:auto}
 .breakdown{font-size:13px;gap:6px;grid-template-columns:86px 1fr 86px}
 .track{height:10px}
 .detail{padding-top:17px}
 .choices{width:100%}
 .choices button{width:50%;padding:10px 3px}
 th,td,thead th{font-size:14px;padding:9px 5px}
 .tables th:first-child{width:17%}
 #levels th,#levels td{font-size:13px;padding-inline:3px}
 #levels th:first-child{white-space:normal}
}
@media(max-width:390px){
 main,header,footer{padding-inline:13px}
 h2{font-size:20px}
 .brand{font-size:18px}
 .brand svg{display:none}
 nav{gap:10px}
 .summary-line small{font-size:12px;margin:3px 0 0 20px}
 .summary-line small span{display:none}
 .summary-line strong{font-size:21px}
 .contrast{padding:10px 8px}
 .contrast .status{margin-right:6px}
 .breakdown{font-size:12px;grid-template-columns:80px 1fr 80px}
 .tables th,.tables td{padding-inline:3px;font-size:13px}
 #levels th,#levels td{font-size:12px}
}
@media print{
 body{background:white;font-size:12px}
 nav,.choices{display:none}
 main,header,footer{padding:0}
 .coverage,.intro,.explorer,.detail{break-inside:avoid}
 *{print-color-adjust:exact}
}
</style>
</head>
<body>
<header>
  <div class="mast">
    <div class="brand">
      <svg aria-hidden="true" width="27" height="24" viewBox="0 0 27 24">
        <path stroke="currentColor" stroke-width="3" fill="none" d="M1 3H21A4.5 4.5 0 0 1 21 12H6A4.5 4.5 0 0 0 6 21H26"/>
        <circle cx="5" cy="3" r="3" fill="#007363"/><circle cx="22" cy="21" r="3" fill="#ac3c24"/>
      </svg>
      EconSpec <span>v3.0　动态经济学</span>
    </div>
    <nav aria-label="研究材料"><a href="design/approval.md">事前登记</a><a href="study-report.md">主报告</a><a href="portable.zip" download>研究包 ↓</a></nav>
  </div>
</header>
<main>
  <div class="intro">
    <div>
      <h1>补贴空车返站，谁得谁失？</h1>
      <p>旅游节期间，主办方只对到站高峰当期从景区空驶返站的车，每趟补贴 <b>22 元</b>。同一支车队跑两个方向，空车返站能为下期去程备车，也占用了当期的返程运力。</p>
    </div>
    <svg class="landscape" aria-hidden="true" viewBox="0 0 430 154" fill="none" stroke="#21434a" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
      <circle cx="389" cy="42" r="23" fill="#ead5ab" stroke="none"/>
      <path fill="#d9e9de" stroke="none" d="M268 119Q306 91 323 63T361 44Q372 59 386 69T427 119Z"/>
      <path d="M264 119Q298 95 326 58T361 44Q372 59 386 69M325 119Q373 47 390 75T428 119"/>
      <path stroke="#71988d" d="M294 117L324 91M366 91L382 72M395 101L403 95M388 95L397 88M319 105L329 96"/>
      <path d="M4 119H132M274 119H429M15 119V64H110V119M11 64L25 49H100L114 64Z" fill="#f8f7f1"/>
      <path d="M41 119V44L62 26L83 44V119" fill="#f8f7f1"/>
      <path stroke-width="3" d="M35 47L62 23L89 47M10 65H40M84 65H116"/>
      <circle cx="62" cy="54" r="11"/><path d="M62 46V54L68 57"/>
      <path d="M50 119V87A12 12 0 0 1 74 87V119ZM62 76V119M51 91H73M20 75H35V91H20ZM89 75H104V91H89Z" fill="#d9e9de"/>
      <path d="M25 119V103H33V119M91 119V103H99V119M31 49V34M33 35H42L40 39L42 42H31"/>
      <path fill="#f8f7f1" d="M299 119V99L314 83L332 99V119M337 119V94H373V119M331 94Q345 91 355 79Q365 91 379 94Z"/>
      <path d="M355 73V79M344 96V119M366 96V119M310 119V106H317V119M404 119V97M394 110L404 92L414 110ZM284 119V103M276 111L284 96L292 111Z"/>
      <path stroke="#007363" stroke-width="2.2" d="M134 42H281M273 36L281 42L273 48"/>
      <path stroke="#ac3c24" stroke-width="2.2" d="M282 104H135M143 98L135 104L143 110"/>
      <g fill="#21434a" stroke="none" text-anchor="middle" font-size="14" font-weight="500">
        <text x="62" y="143">火车站</text><text x="354" y="143">景区</text>
        <text x="208" y="30" fill="#007363">去程载客</text><text x="208" y="131" fill="#ac3c24">返程载客或空驶</text>
      </g>
      <path fill="#f8f7f1" d="M175 100V86L181 69Q182 66 187 66H235Q241 66 241 73V100H175Z"/>
      <path fill="#d9e9de" d="M176 85L182 71H191V85ZM196 71H208V85H196ZM213 71H223V85H213ZM228 71H236V85H228Z"/>
      <path stroke="#ac3c24" stroke-width="3" d="M178 91H238"/>
      <g fill="#21434a"><circle cx="188" cy="99" r="5"/><circle cx="228" cy="99" r="5"/></g>
    </svg>
  </div>
  <div class="coverage">
    <b>全节预期消费者剩余变化（元）</b>
    <span>有补贴减无补贴。每期高峰概率均为 50%，高峰后再遇高峰的概率分别为 50% 和 87.5%。</span>
  </div>
  <noscript><p>启用 JavaScript 可切换分组，或直接阅读<a href="effects.svg">五组静态图</a>。</p></noscript>
  <section class="explorer" aria-label="五组预先登记的对照">
    <aside>
      <div class="subhead"><h3>五组双向合计</h3><a href="effects.svg">静态图 ↗</a></div>
      <div class="group-row group-label" aria-hidden="true"><span>组</span><span>设定</span><span>独立</span><span>易连续</span></div>
      <div id="groups" role="group" aria-label="选择经济设定"></div>
      <p class="group-note">20 个假设情景的一阶候选均通过数值核验。五组都未见组内反转。仅 G2 两项都为正，它与 G0 的需求设定不同。</p>
    </aside>
    <div>
      <div aria-live="polite" aria-atomic="true"><h2 id="finding"></h2><p id="assumption" class="muted"></p></div>
      <div id="contrasts" role="group" aria-label="选择高峰持续性，查看各期变化">
        <button class="contrast" data-mode="low" aria-controls="detail"></button>
        <button class="contrast" data-mode="high" aria-controls="detail"></button>
      </div>
      <p id="mechanism" aria-live="polite"></p>
      <p id="persistence" class="muted"></p>
      <p class="mobile-guide">20 个假设情景的一阶候选中，五组均未见组内反转。仅 G2 两项都为正。<a href="effects.svg">查看五组静态图</a></p>
    </div>
  </section>
  <section class="detail" id="detail" aria-labelledby="detail-title">
    <div class="detail-top">
      <h2 id="detail-title"></h2>
      <div class="choices" role="group" aria-label="分期数据的高峰持续性">
        <button data-mode="low">独立 · ρ = 0</button>
        <button data-mode="high">易连续 · ρ = 3/4</button>
      </div>
    </div>
    <p class="muted">每行均为有补贴与无补贴的期望差额。短线从零向左表示减少，向右表示增加，同表各期使用相同比例。</p>
    <div class="tables">
      <table id="surplus">
        <caption>消费者剩余 <small>· 元</small></caption>
        <thead><tr><th scope="col">时段</th><th scope="col">去程</th><th scope="col">返程</th><th scope="col">双向合计</th></tr></thead>
        <tbody></tbody><tfoot></tfoot>
      </table>
      <table id="trips">
        <caption>高峰空驶与全时段载客 <small>· 趟</small></caption>
        <thead><tr><th scope="col">时段</th><th scope="col">高峰空返</th><th scope="col">去程载客</th><th scope="col">返程载客</th></tr></thead>
        <tbody></tbody><tfoot></tfoot>
      </table>
    </div>
    <details>
      <summary id="levels-title">对照有补贴与无补贴的全节数值</summary>
      <table id="levels" aria-labelledby="levels-title">
        <thead><tr><th scope="col">期望值</th><th scope="col">无补贴</th><th scope="col">有补贴</th><th scope="col">差额</th></tr></thead>
        <tbody></tbody>
      </table>
    </details>
  </section>
  <section class="notes" aria-label="方法和边界">
    <div><h3>载客量怎样变成乘客剩余？</h3>
      <p>一家以利润为目标的接驳公司按时段和方向定价。乘客剩余等于成交乘客的支付意愿之和减去票款。在线性逆需求下，每个方向、每段客流历史的剩余为 bq²/2，b 为逆需求斜率，q 为载客量。先算各条历史的剩余，再按发生概率加权。公司利润和补贴支出均未计入。</p>
    </div>
    <div><h3>为什么同一支车队会出现小数？</h3>
      <p>车队按连续数量建模，规模为 100 辆，初始车站 55 辆、景区 45 辆。每团包一辆，车辆到达后下期才能再派。表内还取了期望值。原表以万元和百车次计，这里分别乘以 10,000 和 100，换成元和趟。各项独立舍入，合计可能相差末位。</p>
    </div>
    <div><h3>如何判断反转？</h3>
      <p>只在同一组内改变持续性。若两个全节净差额一个大于 0.10 元，另一个小于 −0.10 元，才判定反转。落入容差带（含边界）时方向未定。判定使用未舍入数值。</p>
    </div>
    <div><h3>结论适用于哪些情景？</h3>
      <p>本图限于事前登记的 5 组、20 个假设情景及通过数值核验的一阶候选。每组有两种持续性，各含有补贴和无补贴两个情景。组内未见反转仍允许其他参数下出现反转。这项比较不能证明全局最优，也不能推断现实政策效果或社会总福利。</p>
    </div>
  </section>
</main>
<footer>
  <div><span>EconSpec v3.0 · 旅游节接驳主检验 · <a href="replication/review.md">复核记录</a></span>
    <nav aria-label="原始审计数据"><a href="audit/effects.csv">差额 CSV</a><a href="audit/summary.csv">全节 CSV</a><a href="audit/periods.csv">分期 CSV</a></nav>
  </div>
</footer>
<script type="application/json" id="audit-data">__DATA__</script>
<script>
"use strict";
const byId = id => document.getElementById(id);
const data = JSON.parse(byId("audit-data").textContent);
const modeNames = {low:"独立高峰", high:"高峰易连续"};
const modes = Object.keys(modeNames);
const money = {cs_out:"去程剩余",cs_in:"返程剩余",cs_total:"双向剩余"};
const fleet = {empty_in_peak:"高峰空驶返站",loaded_out:"去程载客",loaded_in:"返程载客"};
const all = {...money,...fleet,loaded_out_peak:"高峰去程载客",loaded_in_peak:"高峰返程载客"};
const fmt = n => Math.abs(n).toFixed(2);
const signed = n => (fmt(n)==="0.00" ? "" : n>0 ? "+" : "−") + fmt(n);
const tone = n => fmt(n)==="0.00" ? "" : n>0 ? "gain" : "loss";
const last = values => values[values.length-1];
const scale = keys => Math.max(...Object.values(data).flatMap(item =>
  modes.flatMap(mode => item[mode].delta.slice(0,4).flatMap(step =>
    Object.keys(keys).map(key => Math.abs(step[key]))))));
const csScale = scale(money), tripScale = scale(fleet);
const mainScale = Math.max(...Object.values(data).flatMap(item => modes.map(mode => {
  const row = last(item[mode].delta);
  return Math.max(row.cs_out,-row.cs_in);
})));
const track = (loss,gain,max) => `<span class="track" aria-hidden="true"><i class="loss" style="width:${50*Math.abs(loss)/max}%"></i><i class="gain" style="width:${50*gain/max}%"></i></span>`;
function table(id,rows,keys,max){
  const cells = (row,i) => Object.keys(keys).map(key => {
    const v = row[key];
    const bar = i===4 ? "" : track(Math.min(v,0),Math.max(v,0),max);
    return `<td class="${id==="surplus"?tone(v):""}">${signed(v)}${bar}</td>`;
  }).join("");
  const tr = (row,i) => `<tr><th scope="row">${i===4?"全节":"第 "+(i+1)+" 期"}</th>${cells(row,i)}</tr>`;
  byId(id).tBodies[0].innerHTML = rows.slice(0,4).map(tr).join("");
  byId(id).tFoot.innerHTML = tr(last(rows),4);
}
let selected = "G0", mode = "low";
function render(){
  const item = data[selected], pair = item[mode], delta = last(pair.delta);
  const low = last(item.low.delta), high = last(item.high.delta);
  const change = v => (v>0?"增加":"减少")+" "+fmt(v)+" 元";
  byId("persistence").textContent = "高峰更易连续时，去程收益"+change(high.cs_out-low.cs_out)
    +"，返程损失"+change(low.cs_in-high.cs_in)+"。";
  document.querySelectorAll("[data-group]").forEach(b => b.setAttribute("aria-pressed",b.dataset.group===selected));
  document.querySelectorAll("[data-mode]").forEach(b => b.setAttribute("aria-pressed",b.dataset.mode===mode));
  byId("finding").textContent = selected+" · "+(delta.cs_total>0?"去程收益超过返程损失":"返程损失超过去程收益");
  byId("assumption").textContent = item.label+"。"+item.detail;
  document.querySelectorAll(".contrast").forEach(button => {
    const key = button.dataset.mode, d = last(item[key].delta);
    button.innerHTML = `<span class="summary-line">
      <span><i class="status" aria-hidden="true"></i><b>${modeNames[key]}</b><small>ρ = ${key==="low"?"0":"3/4"}　<span>高峰</span>延续率 ${key==="low"?"50%":"87.5%"}</small></span>
      <strong class="${tone(d.cs_total)}">${signed(d.cs_total)} 元</strong></span>
      <span class="breakdown"><span class="loss">返程 ${signed(d.cs_in)}</span>
      ${track(d.cs_in,d.cs_out,mainScale)}<span class="gain">去程 ${signed(d.cs_out)}</span></span>`;
  });
  byId("mechanism").innerHTML = `${modeNames[mode]}时，高峰空驶返站增加 <b>${fmt(delta.empty_in_peak)} 趟</b>。全节去程多载 <b>${fmt(delta.loaded_out)} 团</b>，返程少载 <b>${fmt(delta.loaded_in)} 团</b>。`;
  byId("detail-title").textContent = selected+" · "+modeNames[mode]+"下的四期变化";
  table("surplus",pair.delta,money,csScale);
  table("trips",pair.delta,fleet,tripScale);
  byId("levels").tBodies[0].innerHTML = Object.entries(all).map(([key,name]) =>
    `<tr><th scope="row">${name}（${key in money?"元":"趟"}）</th><td>${fmt(last(pair.base)[key])}</td>
    <td>${fmt(last(pair.policy)[key])}</td><td>${signed(delta[key])}</td></tr>`).join("");
}
function readHash(){
  const match = /^#(G[0-4])-(low|high)$/.exec(location.hash);
  selected = match ? match[1] : "G0";
  mode = match ? match[2] : "low";
  render();
}
byId("groups").innerHTML = Object.entries(data).map(([key,item]) =>
  `<button data-group="${key}" class="group-row" aria-label="${key} ${item.label}">
   <span>${key}</span><span>${item.label}</span>${modes.map(m => {
     const n = last(item[m].delta).cs_total;
     return `<span class="${tone(n)}">${signed(n)}</span>`;
   }).join("")}</button>`).join("");
document.querySelectorAll("[data-mode],[data-group]").forEach(button => {
  button.addEventListener("click",() => {
    const hash = "#"+(button.dataset.group||selected)+"-"+(button.dataset.mode||mode);
    if(location.hash!==hash) location.hash=hash;
  });
});
window.addEventListener("hashchange",readHash);
readHash();
</script>
</body>
</html>
"""


def render_html(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return HTML.replace("__DATA__", payload.replace("<", "\\u003c"))


def build(audit_dir: Path, output_dir: Path, *, check: bool = False) -> bool:
    data = load_data(audit_dir)
    matches = True
    for filename, renderer in (("index.html", render_html), ("effects.svg", render_svg)):
        path = output_dir / filename
        expected = renderer(data).encode("utf-8")
        if check:
            if not path.is_file() or path.read_bytes() != expected:
                print(f"Missing or stale: {path}", file=sys.stderr)
                matches = False
        else:
            output_dir.mkdir(parents=True, exist_ok=True)
            path.write_bytes(expected)
    return matches


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-dir", type=Path, default=EVIDENCE / "audit")
    parser.add_argument("--output-dir", type=Path, default=EVIDENCE)
    parser.add_argument("--check", action="store_true", help="compare bytes without writing")
    args = parser.parse_args()
    try:
        ok = build(args.audit_dir, args.output_dir, check=args.check)
    except (OSError, KeyError, ValueError, ArithmeticError, csv.Error) as error:
        parser.error(str(error))
    if ok:
        print(("Verified" if args.check else "Generated") + " index.html and effects.svg (20 scenarios)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
