"""Recover the frozen Shaaf teaching example from its original PDF.

Optional dependencies: pdfplumber, pypdf and Pillow. No economic code or
model output is read. The default source is tmp/pdfs/EJ1052557.pdf.
The two modes deliberately separate input disclosure from result extraction.
Page coordinates are PDF points from top left. Chart coordinates are pixels
from top left of the original embedded RGB raster, before page scaling.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FREEZE = ROOT / "docs/evidence/v2.5/freeze.json"
DEFAULT_SOURCE = ROOT / "tmp/pdfs/EJ1052557.pdf"
TABLE_PAGE = 7
COLUMNS = ("k", "y", "s1_y", "s2_y", "c", "I", "c_prime", "Gk1", "Gk2")
STEADY = ("k_star", "y_star", "c_star", "k_golden")
NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def bbox(parts):
    return [
        round(fn(item[key] for item in parts), 3)
        for key, fn in (("x0", min), ("top", min), ("x1", max), ("bottom", max))
    ]


def locate(page, *parts):
    return {"page": page.page_number + 56, "pdf_page": page.page_number, "bbox_pt": bbox(parts)}


def one(items, label):
    hits = list(items)
    require(len(hits) == 1, f"Expected exactly one {label}.")
    return hits[0]


def equation(page, number):
    label = f"({number})"
    line = one((line for line in page.extract_text_lines() if line["text"].endswith(label)), label)
    chars = [c for c in line["chars"] if c["x0"] < 500]
    text = "".join(c["text"] for c in chars).replace("\uf047", "Γ").replace("\uf03d", "=")
    if number == 4:
        k = one((c for c in chars if c["text"] == "k"), "base k")
        a = one((c for c in chars if c["text"] == "a"), "power a")
        require(a["size"] < k["size"] and a["top"] < k["top"], "Missing superscript.")
        text = text.replace("ka", "k^a")
    return {"number": number, "printed": " ".join(text.split()), **locate(page, line)}


def parameters(page):
    # Read only the parameter rectangle. Its right edge precedes the
    # endogenous-variable box and its left edge excludes data rows.
    words = page.crop((346, 113, 459, 167)).extract_words()
    values = {}
    for symbol in ("s1", "s2", "a1", "a2", "d"):
        label = one((w for w in words if w["text"].rstrip("=") == symbol), symbol)
        value = one(
            (
                w
                for w in words
                if abs(w["top"] - label["top"]) < 1
                and 0 < w["x0"] - label["x1"] < 30
                and NUMBER.fullmatch(w["text"])
            ),
            symbol + " value",
        )
        values[symbol] = {"value": value["text"], "symbol": symbol, **locate(page, label, value)}
    return values


def table_layout(page):
    # Vertical rules in Table 1. The spreadsheet parameter box starts at
    # the rightmost rule used here.
    rules = sorted(
        round((r["x0"] + r["x1"]) / 2, 3)
        for r in page.rects
        if r["width"] < 1 and r["top"] < 120 < r["bottom"] and r["x0"] < 306
    )
    require(len(rules) == len(COLUMNS) + 1, "Missing table rules.")
    headers = page.crop((63, 113, 304, 132)).extract_words()
    cols = []
    for key, left, right in zip(COLUMNS, rules[:-1], rules[1:], strict=True):
        words = [w for w in headers if left < w["x0"] < right]
        cols.append(
            {
                "id": key,
                "label": " ".join(w["text"] for w in words),
                "x_bounds_pt": [left, right],
                "header_bbox_pt": bbox(words),
            }
        )
    # The last endogenous label is wrapped across two lines.
    words = page.crop((460, 132, 548, 152)).extract_words()
    starts = sorted({w["x0"] for w in words})
    steady = []
    for key, x in zip(STEADY, starts, strict=True):
        labels = sorted((w for w in words if w["x0"] == x), key=lambda w: w["top"])
        steady.append(
            {
                "id": key,
                "label": "".join(w["text"] for w in labels),
                "x_pt": round(x, 3),
                "header_bbox_pt": bbox(labels),
            }
        )
    first = page.crop((64, 132, 86, 574)).extract_words()
    grid = [int(w["text"]) for w in first]
    require(grid == list(range(len(grid))), "Nonconsecutive capital grid.")
    return {
        "page": 63,
        "pdf_page": TABLE_PAGE,
        "columns": cols,
        "steady_headers": steady,
        "k": grid,
        "k_row_top_pt": [round(w["top"], 3) for w in first],
    }


def charts(page, reader):
    rasters = {
        Path(obj.name).stem: obj.image.convert("RGB") for obj in reader.pages[TABLE_PAGE - 1].images
    }
    images = sorted(page.images, key=lambda im: im["top"])
    require(len(images) == 2, "Expected two worksheet charts.")
    return {str(n): (obj, rasters[obj["name"]]) for n, obj in enumerate(images, 6)}


def axis(image):
    w, h = image.size
    black = (0, 0, 0)

    def marks(y):
        return {x for x in range(1, w - 1) if image.getpixel((x, y)) == black}

    y0 = max(range(2, h - 3), key=lambda y: len(marks(y)))
    edges = sorted(marks(y0 + 1) | marks(y0 + 2))
    return y0, edges


def chart_layout(page, pictures):
    layout = {}
    for key, (obj, image) in pictures.items():
        _, edges = axis(image)
        # The tiny category labels are manually transcribed from the
        # source-locked PNGs. All pixel coordinates are measured afresh.
        if key == "6":
            labels = list(range(9, 100, 10))
            require(len(edges) == len(labels) + 1, "Unrecognized upper axis.")
            centers = edges[1:]
            categories = "The first labelled tick is the literal k. Numeric ticks then run in tens."
        else:
            labels = list(range(1, 36, 2))
            require(len(edges) == 38, "Unrecognized phase diagram axis.")
            centers = [(edges[i] + edges[i + 1]) / 2 for i in range(2, len(edges) - 1, 2)]
            categories = "Ticks separate category bins. The first bin is k, the second has no numeric label. Odd capital labels follow in alternate bins."
        layout[key] = {
            **locate(page, obj),
            "image": obj["name"],
            "size_px": list(image.size),
            "capital_labels": labels,
            "label_x_px": centers,
            "tick_x_px": edges,
            "axis_source": "Printed category labels transcribed by inspection. Tick columns measured from the embedded image.",
            "categories": categories,
        }
    return layout


def extract_inputs(pdf, reader, source):
    p58, p59, p60, table = (pdf.pages[i] for i in (1, 2, 3, 6))
    equations = [equation(p58, n) for n in range(4, 8)] + [equation(p59, 8)]
    lines = p60.extract_text_lines()
    zero = one((x for x in lines if re.search(r"n=\s*g=0", x["text"])), "n = g = 0")
    ng = re.search(r"n=\s*g=(\d+)", zero["text"])[1]
    legend = one((x for x in lines if "I=d*" in x["text"]), "Figure 2 legend")
    figures = one((x for x in lines if "Figures 6 and 7" in x["text"]), "figure reference")
    rule = one((x for x in p59.extract_text_lines() if "MPK =" in x["text"]), "golden rule")
    params = parameters(table)
    layout = table_layout(table)
    require(
        layout["columns"][1]["label"].replace(" ", "") == "y=k^a",
        "Check the worksheet normalization.",
    )
    return {
        "source": source,
        "coordinates": "One-based PDF page and printed page. Boxes are left, top, right, bottom in points. Pixels use the embedded image origin at top left.",
        "equations": equations,
        "parameters": {
            "productivity": {
                "symbol": "A",
                "value": "1",
                "status": "normalization",
                "basis": "The worksheet header and Figure 2 legend use y = k^a without a multiplier. No separate A cell is printed.",
                **locate(p60, legend),
            },
            "alpha": params["a1"],
            "depreciation": params["d"],
            "population_growth": {"symbol": "n", "value": ng, **locate(p60, zero)},
            "efficiency_growth": {"symbol": "g", "value": ng, **locate(p60, zero)},
        },
        "scenarios": [
            {
                "id": s,
                "saving_rate": params[s]["value"],
                **{k: v for k, v in params[s].items() if k != "value"},
            }
            for s in ("s1", "s2")
        ],
        "excluded": [
            {
                **params["a2"],
                "reason": "The linear technology is outside the frozen Solow exercise.",
            }
        ],
        "assumptions": [
            {
                "id": "golden_rule",
                "printed": rule["text"].split("That is, ")[1].rstrip("."),
                **locate(p59, rule),
            },
            {"id": "replacement", "printed": legend["text"], **locate(p60, legend)},
            {
                "id": "phase",
                "note": "Equation (8) prints a symbol relation, not an explicit accumulation law. The worksheet labels Gk1 and Gk2 do not state a denominator.",
                **locate(
                    p59,
                    one(
                        (x for x in p59.extract_text_lines() if x["text"].endswith("(8)")),
                        "equation (8)",
                    ),
                ),
            },
            {
                "id": "consumption",
                "note": "The worksheet distinguishes c and c followed by a grave accent. It does not define the second heading or attach a saving-rate subscript.",
                "page": 63,
                "pdf_page": 7,
            },
            {
                "id": "figure_assignment",
                "note": "The text refers to Figures 6 and 7 together. Assignment by worksheet order is inferred because the embedded images carry no readable figure numbers.",
                **locate(p60, figures),
            },
        ],
        "table": layout,
        "figures": chart_layout(table, charts(table, reader)),
    }


def table_targets(page, reader, layout):
    # One pass uses the geometry of each printed cell. The independent
    # text pass below uses PDF content-stream order, without these boxes.
    words = page.crop((63, 132, 304, 574)).extract_words()
    require(len(words) == len(layout["k"]) * len(COLUMNS), "Unexpected numeric grid size.")
    rows = []
    for k, top in zip(layout["k"], layout["k_row_top_pt"], strict=True):
        cells, boxes = {}, {}
        for column in layout["columns"]:
            key = column["id"]
            left, right = column["x_bounds_pt"]
            item = one(
                (w for w in words if left < w["x0"] < right and abs(w["top"] - top) < 0.7),
                f"cell {key} on row {k}",
            )
            require(item["x1"] <= right and NUMBER.fullmatch(item["text"]), "Invalid numeric cell.")
            if key == "k":
                require(item["text"] == str(k), "Misaligned row.")
            else:
                cells[key] = item["text"]
                boxes[key] = bbox([item])
        rows.append({"k": k, "cells": cells, "bbox_pt": boxes})

    words = page.crop((460, 152, 548, 167)).extract_words()
    require(len(words) == len(STEADY), "Unexpected endogenous box.")
    steady, steady_boxes = {}, {}
    for column in layout["steady_headers"]:
        key = column["id"]
        item = one((w for w in words if abs(w["x0"] - column["x_pt"]) < 0.5), key)
        require(NUMBER.fullmatch(item["text"]), "Invalid endogenous cell.")
        steady[key] = item["text"]
        steady_boxes[key] = bbox([item])

    tokens = [line.split() for line in reader.pages[TABLE_PAGE - 1].extract_text().splitlines()]
    streams = [
        row[: len(COLUMNS)]
        for row in tokens
        if len(row) >= len(COLUMNS) and all(NUMBER.fullmatch(x) for x in row[: len(COLUMNS)])
    ]
    require(
        streams == [[str(row["k"]), *(row["cells"][key] for key in COLUMNS[1:])] for row in rows],
        "PDF readers disagree on the printed grid.",
    )
    summary = one((row for row in tokens if "a2=" in row), "endogenous row")
    require(
        summary[-len(STEADY) :] == [steady[key] for key in STEADY],
        "PDF readers disagree on the endogenous box.",
    )
    return {
        "page": layout["page"],
        "pdf_page": TABLE_PAGE,
        "units": "Printed strings retain signs and decimal places. Use half the last printed unit plus 1e-10.",
        "verification": "pdfplumber cell geometry and pypdf content-stream rows agree token by token.",
        "rows": rows,
        "steady": steady,
        "steady_bbox_pt": steady_boxes,
        "cautions": [
            "The endogenous box is a single row without a scenario subscript.",
            "k_golden repeats the public in-text reference and is excluded from independent holdouts.",
            "c and c_prime are separate printed headings. Neither is labelled by saving rate.",
        ],
    }


def vertical_scale(image):
    # The tiny labels are visually transcribed from the frozen raster.
    # The positions and spacing come only from the black axis marks.
    zero, edges = axis(image)
    labels = [i / 10 for i in range(14, -9, -2)]

    def ticks(x):
        return [y for y in range(1, image.height - 1) if image.getpixel((x, y)) == (0, 0, 0)]

    marks = ticks(edges[0] - 1)
    require(marks == ticks(edges[0] - 2) and len(marks) == len(labels), "Invalid vertical ticks.")
    require(marks[labels.index(0)] == zero, "Missing graph origin.")
    span = labels[0] - labels[-1]
    scale = span / (marks[-1] - marks[0])
    errors = [abs((zero - y) * scale - label) for y, label in zip(marks, labels, strict=True)]
    require(max(errors) < scale, "Vertical calibration misses a tick by more than a pixel.")
    return {
        "label_source": "Visual transcription of Figure 7. Black tick rows checked in two adjacent columns.",
        "labels": labels,
        "tick_y_px": marks,
        "zero_y_px": zero,
        "axis_span": span,
        "units_per_pixel": scale,
        "max_tick_error": max(errors),
        "tolerance": max(2 * scale, 0.01 * span),
    }


def read_stroke(image, x, rgb, scale):
    # Pixel coordinates refer to pixel centres, including both ends.
    # Preserve the raw trace even when it cannot be used as a target.
    ys = [y for y in range(image.height) if image.getpixel((x, y)) == rgb]
    interval = [ys[0], ys[-1]] if ys else None
    center = (ys[0] + ys[-1]) / 2 if ys else None
    width = (ys[-1] - ys[0]) / 2 if ys else None
    value, reason = None, None
    if not ys:
        reason = "no_visible_stroke"
    elif len(ys) != ys[-1] - ys[0] + 1:
        reason = "separated_strokes"
    elif scale is None:
        reason = "unscaled_vertical_axis"
    elif width * scale["units_per_pixel"] > scale["tolerance"]:
        reason = "stroke_half_span_exceeds_tolerance"
    else:
        value = (scale["zero_y_px"] - center) * scale["units_per_pixel"]
    return {
        "x_px": x,
        "y_px": interval,
        "center_y_px": center,
        "half_span_px": width,
        "status": "available" if value is not None else "unavailable",
        "reason": reason,
        "value": value,
        "tolerance": scale["tolerance"] if scale is not None else None,
    }


def chart_targets(image, key, layout, rows):
    colors = {"magenta": (255, 0, 255), "navy": (0, 0, 128)}
    series = {}
    scale = None
    if key == "6":
        colors.update({"red": (255, 0, 0), "brown": (153, 51, 0)})
        caution = (
            "No numeric vertical labels or readable colour key. Record the visible pixel "
            "runs without assigning a series, calibrating from table values, or interpolating occlusions."
        )
    else:
        scale = vertical_scale(image)
        series = {"magenta": "Gk1", "navy": "Gk2"}
        caution = (
            "The colour key is inferred, not labelled. At shared positive capital labels "
            "the printed Gk1 lies below Gk2, and magenta lies below navy. "
            "The order is used only to name the traces. The axis alone sets the scale."
        )
    anchors = []
    by_k = {row["k"]: row["cells"] for row in rows}
    for k, x in zip(layout["capital_labels"], layout["label_x_px"], strict=True):
        require(int(x) == x, "Ambiguous horizontal pixel.")
        traces = {}
        for color, rgb in colors.items():
            sample = read_stroke(image, int(x), rgb, scale)
            anchors.append({"k": k, "series": series.get(color), "color": color, **sample})
            traces[color] = sample
        if scale is not None and k in by_k:
            require(
                float(by_k[k]["Gk1"]) < float(by_k[k]["Gk2"])
                and traces["magenta"]["center_y_px"] > traces["navy"]["center_y_px"],
                "Trace identity cannot be inferred from ordering.",
            )
    return {
        **layout,
        "pixel_sha256": hashlib.sha256(image.tobytes()).hexdigest(),
        "rgb": colors,
        "y_axis": scale,
        "caution": caution,
        "anchors": anchors,
    }


def encode(data):
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def extract_targets(pdf, reader, inputs):
    page = pdf.pages[TABLE_PAGE - 1]
    table = table_targets(page, reader, inputs["table"])
    pictures = charts(page, reader)
    return {
        "source_sha256": inputs["source"]["sha256"],
        "input_map_sha256": hashlib.sha256(encode(inputs).encode("utf-8")).hexdigest(),
        "coordinates": inputs["coordinates"],
        "table": table,
        "digitization": (
            "At each printed numeric capital label, sample the exact RGB column in the native "
            "raster. For one contiguous stroke take the midpoint of the first and last pixel "
            "centres. With labelled vertical ticks, use (zero_y_px - center_y_px) * units_per_pixel, "
            "where units_per_pixel is the labelled span divided by the distance between extreme "
            "ticks. Tolerance is the larger of two pixels and 1% of the labelled span. "
            "Mark absent, discontinuous, unscaled or excessively broad strokes unavailable. "
            "A half-span greater than the tolerance is excessively broad. No horizontal "
            "interpolation, recentering against predictions or extra error allowance."
        ),
        "figures": {
            key: chart_targets(image, key, inputs["figures"][key], table["rows"])
            for key, (_, image) in pictures.items()
        },
    }


def extract(path, targets=False):
    import pdfplumber
    import pypdf

    source = json.loads(FREEZE.read_text(encoding="utf-8"))["source"]
    require(
        hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"],
        "Source differs from frozen PDF.",
    )
    with pdfplumber.open(path) as pdf:
        reader = pypdf.PdfReader(path)
        require(len(pdf.pages) == 8 and len(reader.pages) == 8, "Expected the eight-page source.")
        inputs = extract_inputs(pdf, reader, source)
        if targets:
            return extract_targets(pdf, reader, inputs)
        return inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", nargs="?", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", "-o", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inputs-only", action="store_true")
    mode.add_argument("--targets", action="store_true")
    args = parser.parse_args()
    result = extract(args.pdf, args.targets)
    encoded = encode(result)
    if args.output:
        args.output.write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
