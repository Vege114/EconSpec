"""Score a frozen prediction against separately extracted Shaaf observations.

Pure, standard-library comparison. No files, estimation or solver calls.
Records count comparisons: the two steady-state assignments reuse the same
printed cells. Neither their sum nor the chart/table overlap is an independent
sample size. The caller owns the source and prediction digest checks.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal

DIRECT = ("y", "s1_y", "s2_y", "I")
ASSUMED = ("c", "c_prime", "Gk1", "Gk2")
STEADY = ("k_star", "y_star", "c_star", "k_golden")
PUBLIC = ("k_star", "k_golden")
NOTES = {
    "counts": "All comparisons, including alternative assignments and public references. "
    "These are not independent observations. by_column covers the table grid only.",
    "table_direct": "Directly identified columns y, s1_y, s2_y and I.",
    "table_assumption": "The separate c and c_prime headings have no saving-rate subscript. "
    "Gk1 and Gk2 depend on the assumed growth convention. Undefined predictions remain visible.",
    "steady_primary": "The printed summary has no scenario label. Use s1 as the primary assignment.",
    "steady_public": "Under s1, k_star and k_golden repeat public capital references.",
    "steady_alternative": "Compare the same summary with s2 as a separate diagnostic only.",
    "steady_alternative_public": "The s2 diagnostic also reuses both public capital references.",
    "figure_6": "Unscaled vertical axis. Keep the pixel traces without imputing values.",
    "figure_7": "Trace identity is inferred from the source ordering. Use only the labelled "
    "capital coordinate, without shifting the trace. Broad or unreadable strokes are unavailable.",
}


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Expected a finite JSON number.")
    return Decimal(str(value))


def _index(rows):
    result = {}
    for row in rows:
        k = row["k"]
        _number(k)
        if k in result:
            raise ValueError(f"Duplicate capital coordinate {k}.")
        result[k] = row
    if not result:
        raise ValueError("Empty capital grid.")
    return result


def _record(
    source,
    group,
    column,
    location,
    printed,
    prediction,
    *,
    k=None,
    scenario=None,
    figure=None,
    tolerance=None,
    reason=None,
):
    if source != "figure":
        if not isinstance(printed, str) or not re.fullmatch(r"-?\d+(?:\.\d+)?", printed):
            raise ValueError("A printed cell must retain its original decimal string.")
        observed = Decimal(printed)
        # Exponent preserves trailing zeros. Avoid binary rounding at either endpoint.
        tolerance = Decimal("0.5").scaleb(observed.as_tuple().exponent) + Decimal("1e-10")
    else:
        observed = _number(printed) if printed is not None else None
        tolerance = _number(tolerance) if tolerance is not None else None

    predicted = _number(prediction) if prediction is not None else None
    if reason is None and predicted is None:
        if k != 0 or column not in ("Gk1", "Gk2"):
            raise ValueError(f"Missing prediction for {source} {column} at k={k}.")
        reason = "undefined_prediction"
    if reason is None:
        error = abs(predicted - observed)
        status = "match" if error <= tolerance else "mismatch"
    else:
        error = None
        status = "unavailable"
    return {
        "source": source,
        "group": group,
        "column": column,
        "k": k,
        "scenario": scenario,
        "figure": figure,
        "location": location,
        "printed": printed,
        "prediction": prediction,
        "error": float(error) if error is not None else None,
        "tolerance": float(tolerance) if tolerance is not None else None,
        "status": status,
        "reason": reason,
    }


def _table_records(prediction, table):
    grid = _index(prediction["rows"])
    page = {key: table[key] for key in ("page", "pdf_page")}
    for k, row in _index(table["rows"]).items():
        if set(row["cells"]) != set(DIRECT + ASSUMED):
            raise ValueError("Unexpected table columns.")
        for column, text in row["cells"].items():
            group = "table_direct" if column in DIRECT else "table_assumption"
            location = {**page, "bbox_pt": row["bbox_pt"][column]}
            yield _record("table", group, column, location, text, grid[k][column], k=k)

    if set(table["steady"]) != set(STEADY):
        raise ValueError("Unexpected summary columns.")
    for scenario in ("s1", "s2"):
        for column, text in table["steady"].items():
            if column in PUBLIC:
                group = "steady_public" if scenario == "s1" else "steady_alternative_public"
            else:
                group = "steady_primary" if scenario == "s1" else "steady_alternative"
            location = {**page, "bbox_pt": table["steady_bbox_pt"][column]}
            yield _record(
                "steady",
                group,
                column,
                location,
                text,
                prediction["steady"][scenario][column],
                scenario=scenario,
            )


def _figure_records(prediction, figure, key):
    grid = _index(prediction["figures"][key])
    page = {field: figure[field] for field in ("page", "pdf_page", "image", "bbox_pt")}
    axis = figure["y_axis"]
    tolerance = None
    if axis is not None:
        pixel, span = axis["units_per_pixel"], axis["axis_span"]
        if min(_number(pixel), _number(span)) <= 0:
            raise ValueError("Invalid chart scale.")
        tolerance = max(2 * pixel, 0.01 * span)
    seen = set()
    for anchor in figure["anchors"]:
        k, color, column = anchor["k"], anchor["color"], anchor["series"]
        _number(k)
        if (k, color) in seen:
            raise ValueError("Duplicate chart trace at the same capital coordinate.")
        seen.add((k, color))
        value, reason = anchor["value"], anchor["reason"]
        if anchor["tolerance"] != tolerance:
            raise ValueError("Chart allowance differs from the frozen rule.")
        if anchor["status"] == "available":
            if (
                tolerance is None
                or value is None
                or reason is not None
                or column is None
                or anchor["half_span_px"] * pixel > tolerance
            ):
                raise ValueError("An uncalibrated or unreadable trace cannot be scored.")
        elif anchor["status"] != "unavailable" or value is not None or not reason:
            raise ValueError("Invalid unavailable trace.")
        location = {
            **page,
            **{
                field: anchor[field]
                for field in ("color", "x_px", "y_px", "center_y_px", "half_span_px")
            },
        }
        predicted = grid[k][column] if column is not None else None
        yield _record(
            "figure",
            f"figure_{key}",
            column,
            location,
            value,
            predicted,
            k=k,
            figure=key,
            tolerance=tolerance,
            reason=reason,
        )
    if not seen:
        raise ValueError("Missing chart anchors.")


def _counts(records):
    counts = dict.fromkeys(("total", "match", "mismatch", "unavailable"), 0)
    for record in records:
        counts["total"] += 1
        counts[record["status"]] += 1
    return counts


def compare(prediction: dict, targets: dict) -> dict:
    """Return every comparison, its absolute error and counts, without model selection."""
    records = list(_table_records(prediction, targets["table"]))
    for key in ("6", "7"):
        records.extend(_figure_records(prediction, targets["figures"][key], key))
    return {
        "records": records,
        "counts": _counts(records),
        "by_group": {
            name: _counts(r for r in records if r["group"] == name)
            for name in NOTES
            if name != "counts"
        },
        "by_column": {
            name: _counts(r for r in records if r["source"] == "table" and r["column"] == name)
            for name in DIRECT + ASSUMED
        },
        "by_figure": {key: _counts(r for r in records if r["figure"] == key) for key in ("6", "7")},
        "notes": dict(NOTES),
    }
