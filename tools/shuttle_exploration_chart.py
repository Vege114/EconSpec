"""Render the archived shuttle exploration, using only Python's standard library."""

import argparse
import csv
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

DATA = Path(__file__).resolve().parents[1] / "docs/evidence/v3.0/exploration"
LEVELS = ("low", "high")
INK, MUTED, RULE = "#172e36", "#50646a", "#dbe1dd"
PAPER, POSITIVE, NEGATIVE = "#faf9f4", "#007c6d", "#b14128"
ZERO = 420
SCALE = Decimal("0.50")
FIRST_ROW, ROW = 163, 29


def read_points(source):
    """Check the four archived levels and classify before rounding to cents."""
    with source.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    points = []
    for row in rows:
        key = row["A_H"]
        if row["valid"] != "True" or (points and Decimal(key) <= Decimal(points[-1][0])):
            raise ValueError(f"Missing verification or unordered observation at {key}")
        values, signs = [], []
        for level in LEVELS:
            delta = float(row[level + "_policy"]) - float(row[level + "_base"])
            reported = row[level + "_delta_riders"]
            sign = "+" if delta > 1e-5 else "-" if delta < -1e-5 else "?"
            if not (delta == float(reported) and sign == row[level + "_sign"]):
                raise ValueError(f"Inconsistent {level} delta or sign at {key}")
            yuan = Decimal(reported) * 10000
            if not yuan.is_finite() or abs(yuan) > 460:
                raise ValueError(f"Observation outside plot at {key}")
            signs.append(sign)
            values.append(yuan)
        reverse = set(signs) == {"+", "-"}
        if str(reverse) != row["reversal"]:
            raise ValueError(f"Inconsistent reversal at {key}")
        points.append((key, *values, reverse))
    if len(points) != 21 or sum(p[-1] for p in points) != 4:
        raise ValueError("Expected the complete 21-point exploration with four reversals")
    return points


def money(value):
    return f"{value:+.2f}".replace("-", "−")


def x_pos(yuan):
    return f"{ZERO + yuan * SCALE:.3f}"


def render(points):
    """Keep A_H categorical. Join only the two measurements at the same A_H."""
    reversals = [key for key, _, _, reverse in points if reverse]
    first = reversals[0]
    width = 940
    bottom = FIRST_ROW + ROW * (len(points)-1) + 15
    height = bottom + 88
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg",
                     viewBox=f"0 0 {width} {height}", width=str(width), height=str(height),
                     role="img", lang="zh-CN", **{"aria-labelledby": "title desc"})
    heading = "补充探索｜21 个截距取值中有 4 个出现反转"
    ET.SubElement(svg, "title", id="title").text = heading
    ET.SubElement(svg, "desc", id="desc").text = (
        "每行是同一高峰去程需求截距的两个全节双向预期消费者剩余差额，单位为元。"
        "圆点表示独立高峰，菱形表示高峰易连续。反转观测点为"
        + "、".join(reversals) + "。仅比较已核验取值，不推断两点之间的结果。")
    ET.SubElement(svg, "rect", width=str(width), height=str(height), fill=PAPER)
    chart = ET.SubElement(svg, "g", fill=INK, style="font-variant-numeric:tabular-nums",
                          **{"font-family": "Arial, PingFang SC, Microsoft YaHei, sans-serif"})

    def label(x, y, content, size=16, weight=400, color=INK, align="start", parent=chart):
        ET.SubElement(parent, "text", x=str(x), y=str(y), fill=color,
                      **{"font-size": str(size), "font-weight": str(weight),
                         "text-anchor": align}).text = content

    def marker(parent, level, x, y, color):
        if level == "low":
            ET.SubElement(parent, "circle", cx=str(x), cy=str(y), r="5.4", fill=color)
        else:
            ET.SubElement(parent, "path", d=f"M{x} {y-7}l7 7-7 7-7-7Z", fill=color)

    label(28, 42, heading, 27, 700)
    label(28, 73, "全节双向预期消费者剩余之差（元）　有补贴 − 无补贴", 17, 400, MUTED)
    label(28, 111, "高峰去程截距", 16, 600)
    label(28, 134, "百元 / 车次", 14, 400, MUTED)
    label(ZERO, 108, "同一截距下的两项差额（元）", 16, 600, INK, "middle")
    for level, anchor, title, rho in (("low", 782, "独立高峰", "ρ = 0"),
                                      ("high", 910, "高峰易连续", "ρ = 3/4")):
        marker(chart, level, anchor - len(title)*16 - 15, 105, INK)
        label(anchor, 111, title, 16, 600, INK, "end")
        label(anchor, 134, rho, 15, 400, MUTED, "end")

    for i, (key, _, _, reverse) in enumerate(points):
        y = FIRST_ROW + i*ROW
        if reverse:
            ET.SubElement(chart, "rect", x="16", y=str(y-13), width="908", height="26",
                          fill="#fae9bd" if key == first else "#f9f1d9")
        if i % 2 == 1 and not reverse:
            ET.SubElement(chart, "rect", x="16", y=str(y-13), width="908", height="26",
                          fill="#f2f3ee")
    for tick in (-400, -200, 0, 200, 400):
        x = x_pos(tick)
        amount = f"{tick:+d}".replace("-", "−") if tick else "0"
        label(x, 134, amount, 14, 600 if not tick else 400, MUTED, "middle")
        ET.SubElement(chart, "path", id="zero" if not tick else f"grid-{tick}",
                      d=f"M{x} 148V{bottom}", stroke="#607773" if not tick else RULE,
                      **{"stroke-width": "1.6" if not tick else "1"})
    for y in (148, bottom):
        ET.SubElement(chart, "path", d=f"M22 {y}H918", stroke="#c9d2cd")
    for i, (key, low, high, reverse) in enumerate(points):
        y = FIRST_ROW + i*ROW
        row = ET.SubElement(chart, "g", **{"data-intercept": key,
                                           "data-reversal": str(reverse).lower()})
        label(28, y+5, key, 16, 700 if reverse else 400, parent=row)
        if reverse:
            label(103, y+5, "最小反转点" if key == first else "反转", 14, 600,
                  "#7e500d", parent=row)
        ET.SubElement(row, "path", d=f"M{x_pos(low)} {y}H{x_pos(high)}",
                      stroke="#9eaaa7", **{"stroke-width": "1.8"})
        for level, value, anchor in (("low", low, 782), ("high", high, 910)):
            color = POSITIVE if value > 0 else NEGATIVE if value < 0 else MUTED
            marker(row, level, x_pos(value), y, color)
            label(anchor, y+6, money(value), 17, 600, color, "end", row)
    label(28, bottom+32, f"四个反转观测中，最小截距为 {first}。每期高峰概率均为 50%，每行只连接同一截距的两个结果。",
          16, 600)
    label(28, bottom+61, "仅列已核验的一阶候选。按未舍入差额和 0.10 元容差判定，未取样处的符号未知。",
          15, 400, MUTED)
    ET.indent(svg, space="  ")
    return (ET.tostring(svg, encoding="unicode") + "\n").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare bytes without writing.")
    args = parser.parse_args()
    payload = render(read_points(DATA / "points.csv"))
    output = DATA / "signs.svg"
    if args.check:
        if not output.is_file() or output.read_bytes() != payload:
            parser.error("signs.svg is missing or differs from the archived points")
    else:
        output.write_bytes(payload)


if __name__ == "__main__":
    main()
