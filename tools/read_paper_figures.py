"""从谢丹夏、魏文石、李尧论文 PDF 的原生位图复核读数。用法见 docs/figure_refs.md。"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

try:
    import numpy as np
    import pdfplumber
    from pdfplumber.utils.exceptions import PdfminerException
    from PIL import Image, features
except ImportError as exc:
    MISSING = exc.name
else:
    MISSING = None

SOURCE_SHA256 = "48255261ad56734328a557586eb356e2dea94f844102f19c1642c051709a0e76"
THRESHOLD = 95
RADIUS = 22


@dataclass(frozen=True)
class Panel:
    metric: str
    low: float
    high: float
    # 手工辨认图例的覆盖范围，单位为原图像素，按左、右、上、下排列。
    legend: tuple[int, int, int, int]
    # 图 5 有交叉，两侧的实虚线上下关系按每个采样点分别指定。
    dashed_above: bool | tuple[bool, ...] = False
    samples: tuple[float, ...] = ()


@dataclass(frozen=True)
class Figure:
    page: int
    name: str
    size: tuple[int, int]
    # 各列、各行的坐标原点近似位置，以及单个面板的近似宽高。
    origins_x: tuple[int, ...]
    origins_y: tuple[int, ...]
    frame: tuple[int, int]
    xlim: tuple[float, float]
    samples: tuple[float, ...]
    panels: tuple[Panel, ...]


# 标尺由刻度线自动标定。以下参数只涉及版面、坐标标签、取样位置及线型。
FIGURES = {
    2: Figure(
        8,
        "Im17",
        (1963, 1514),
        (127, 1159),
        (682, 1423),
        (784, 592),
        (0, 5),
        (1.5, 4.0),
        (
            Panel("kappa", 0.25, 0.5, (670, 895, 250, 370)),
            Panel("d", 1.8, 2.5, (1700, 1930, 250, 370)),
            Panel("W", -2, 4, (300, 740, 1270, 1410)),
            Panel("delta_N", 0, 8, (1590, 1900, 1270, 1410)),
        ),
    ),
    3: Figure(
        9,
        "Im19",
        (1963, 1111),
        (106, 772, 1438),
        (432, 1019),
        (507, 423),
        (0, 1),
        (0.25, 0.8),
        (
            Panel("kappa", 0, 1, (140, 345, 20, 150)),
            Panel("d", 0.5, 3.5, (1045, 1250, 290, 415)),
            Panel("delta_N", 0, 3, (1700, 1920, 290, 415)),
            Panel("W", 1.4, 2.6, (115, 435, 610, 745)),
            Panel("log_c", 1.5, 3, (900, 1145, 610, 720), samples=(0.45, 0.8)),
            Panel("privacy", -0.5, 0, (1450, 1740, 875, 1010), True),
        ),
    ),
    4: Figure(
        9,
        "Im20",
        (1963, 1113),
        (106, 772, 1438),
        (432, 1020),
        (507, 423),
        (0.2, 1),
        (0.35, 0.8),
        (
            Panel("kappa", 0.1, 0.7, (140, 345, 295, 416)),
            Panel("d", 1.5, 3, (795, 990, 20, 145)),
            Panel("delta_N", 1.4, 2.6, (1450, 1680, 20, 145)),
            Panel("W", 1.6, 2.1, (115, 435, 610, 750)),
            Panel("log_c", 1.6, 2.6, (780, 1060, 610, 750)),
            Panel("privacy", -0.45, -0.1, (1450, 1750, 875, 1010), True),
        ),
    ),
    5: Figure(
        10,
        "Im21",
        (1963, 786),
        (116, 1154),
        (686,),
        (791, 679),
        (0, 1),
        (0.25, 0.6, 0.9),
        (
            Panel("d", 0.5, 4.5, (650, 880, 280, 420), (False, False, True)),
            Panel("d", 2, 3.8, (1690, 1920, 405, 550), (True, False, False), (0.3, 0.6, 0.8)),
        ),
    ),
    6: Figure(
        11,
        "Im22",
        (1973, 1360),
        (135, 1148),
        (619, 1272),
        (791, 527),
        (2, 6),
        (2.3, 5.5),
        (
            Panel("kappa", 0, 0.6, (680, 905, 100, 235)),
            Panel("d", 1.8, 2.6, (1680, 1920, 100, 235)),
            Panel("W", 1, 2.2, (325, 755, 755, 890)),
            Panel("delta_N", 0.8, 2, (1200, 1460, 1110, 1260)),
        ),
    ),
    7: Figure(
        11,
        "Im24",
        (1973, 1381),
        (135, 1150),
        (627, 1281),
        (788, 529),
        (0, 1),
        (0.15, 0.8),
        (
            Panel("kappa", 0.2, 0.5, (670, 905, 365, 495)),
            Panel("d", 0.5, 3.5, (1680, 1920, 110, 225)),
            Panel("W", 0.6, 2.2, (330, 750, 762, 890)),
            Panel("delta_N", 0.6, 2.2, (1600, 1900, 762, 890)),
        ),
    ),
    9: Figure(
        16,
        "Im28",
        (1980, 1500),
        (124, 784, 1443),
        (650, 1401),
        (501, 575),
        (0.2, 0.8),
        (0.3, 0.5, 0.75),
        (
            Panel("kappa", 0.02, 0.1, (395, 616, 368, 500)),
            Panel("d", 0.2, 1, (1050, 1275, 510, 635)),
            Panel("K_c", 0.1, 0.7, (1710, 1935, 510, 635), True, (0.6, 0.75)),
            Panel("L_1", 0.1, 0.8, (395, 616, 835, 969), True),
            Panel("L_2", 0, 0.08, (800, 1025, 835, 969)),
            Panel("W", -0.65, -0.35, (1480, 1850, 835, 969)),
        ),
    ),
    10: Figure(
        17,
        "Im30",
        (2002, 1534),
        (139, 798, 1457),
        (697, 1445),
        (500, 588),
        (1, 4),
        (1.5, 2.5, 3.5),
        (
            Panel("kappa", 0.05, 0.3, (400, 630, 255, 405), True),
            Panel("d", 1.09, 1.17, (1060, 1290, 255, 405), True),
            Panel("K_c", 0.83, 0.91, (1710, 1950, 255, 405)),
            Panel("W", 0.2, 1.6, (390, 630, 1000, 1160), True),
            Panel("delta_N", 0.4, 1.4, (985, 1220, 1000, 1160), True),
            Panel("kappa_cn", 0.1, 0.45, (1710, 1950, 1000, 1160), True),
        ),
    ),
}


def load_ink(pdf, fig: Figure) -> np.ndarray:
    for obj in pdf.pages[fig.page - 1].images:
        if obj["name"] == fig.name and tuple(obj["srcsize"]) == fig.size:
            with Image.open(io.BytesIO(obj["stream"].get_data())) as src:
                return 255 - np.asarray(src.convert("L"))
    raise ValueError(f"第 {fig.page} 页未找到 {fig.name}，请检查 PDF 版本")


def centers(ink: np.ndarray) -> list[float]:
    """对相邻的深色像素按黑度加权，返回各条线的中心。"""
    pixels = np.flatnonzero(ink > THRESHOLD)
    groups = np.split(pixels, np.flatnonzero(np.diff(pixels) > 1) + 1)
    return [round(float(np.average(g, weights=ink[g])), 2) for g in groups if g.size]


def ticks(ink: np.ndarray, fig: Figure, index: int) -> tuple[float, float, float, float]:
    """从轴线外侧读最左、最右、最下、最上的带标注刻度。"""
    row, col = divmod(index, len(fig.origins_x))
    x, y = fig.origins_x[col], fig.origins_y[row]
    width, height = fig.frame
    start = max(0, y - height - 10)
    xt = centers(ink[y + 5, x - 7 : x + width + 7])
    yt = centers(ink[start : y + 5, x - 5])
    if len(xt) < 2 or len(yt) < 2:
        raise ValueError(f"{fig.name} 第 {index + 1} 个面板刻度不足")
    return (
        round(xt[0] + x - 7, 1),
        round(xt[-1] + x - 7, 1),
        round(yt[-1] + start, 1),
        round(yt[0] + start, 1),
    )


def measure(
    ink: np.ndarray,
    panel: Panel,
    bounds: tuple[float, float, float, float],
    target: float,
    reverse: bool,
) -> Iterator[tuple[float, float]]:
    """对目标列附近的线段局部拟合，按实线、虚线的顺序返回读数。"""
    _, _, bottom, top = bounds
    dy = (panel.high - panel.low) / (bottom - top)
    left, right, first, last = panel.legend
    traces = ([], [])
    for u in range(round(target) - RADIUS, round(target) + RADIUS + 1):
        rows = [
            v
            for v in centers(ink[:, u])
            if top + 2 < v < bottom - 2 and not (left <= u <= right and first <= v <= last)
        ]
        if not rows or len(rows) > 2 or (len(rows) == 2 and rows[1] - rows[0] < 4.5):
            raise ValueError(f"{panel.metric} 第 {u} 列无法区分两条线")
        # 虚线间隙只会留下连续的实线。
        if reverse:
            rows.reverse()
        for trace, v in zip(traces, rows):
            y = panel.low + (bottom - v) * (panel.high - panel.low) / (bottom - top)
            trace.append((u - target, y))
    for trace in traces:
        if len(trace) < 5 or not trace[0][0] < 0 < trace[-1][0]:
            raise ValueError(f"{panel.metric} 在目标列附近的采样不足")
        t, y = np.asarray(trace).T
        _, b, a = np.polyfit(t, y, 2)
        yield round(float(a), 5), math.ceil((3 * dy + abs(b)) * 1e5) / 1e5


def read_figures(path: Path) -> Iterator[dict]:
    with pdfplumber.open(path) as pdf:
        for number, fig in FIGURES.items():
            ink = load_ink(pdf, fig)
            regimes = ("closed", "open") if number == 10 else ("planner", "market")
            for i, panel in enumerate(fig.panels):
                bounds = ticks(ink, fig, i)
                u0, u1, _, _ = bounds
                x0, x1 = (0.2, 0.9) if number == 5 and i == 1 else fig.xlim
                extra = {"parameter": ("eta1", "eta2")[i]} if number == 5 else {}
                for j, x in enumerate(panel.samples or fig.samples):
                    target = u0 + (u1 - u0) * (x - x0) / (x1 - x0)
                    order = panel.dashed_above
                    reverse = order[j] if isinstance(order, tuple) else order
                    observations = measure(ink, panel, bounds, target, reverse)
                    for regime, (y, tolerance) in zip(regimes, observations, strict=True):
                        yield {
                            "figure": number,
                            **extra,
                            "x": x,
                            "metric": panel.metric,
                            "regime": regime,
                            "y": y,
                            "tolerance": tolerance,
                        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, help="本地 28 页论文 PDF")
    parser.add_argument("-o", "--output", type=Path, help="新建 JSON 文件，默认写到标准输出")
    args = parser.parse_args()
    if MISSING:
        parser.error(f"缺少 {MISSING}。复核需要 pdfplumber、Pillow 和 numpy。")
    if not features.check("jpg_2000"):
        parser.error("需要支持 JPEG 2000 的 Pillow 版本")
    try:
        with args.pdf.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != SOURCE_SHA256:
                print("提示：文件指纹与已核对的版本不同，请确认版面和标尺。", file=sys.stderr)
        rows = [json.dumps(r, allow_nan=False) for r in read_figures(args.pdf)]
        result = "[\n  " + ",\n  ".join(rows) + "\n]\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as out:
                out.write(result)
        else:
            sys.stdout.write(result)
    except FileExistsError:
        parser.error(f"{args.output} 已存在，请指定新路径")
    except (OSError, ValueError, IndexError, PdfminerException) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
