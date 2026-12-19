"""Verified two- and three-dimensional scans of the innovation subsidy model."""

from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
from itertools import product
from math import prod

from . import data_compute as dc
from . import policy, research
from .jsonio import MAX_INPUT, encode_json
from .model import NUMBER_PATTERN, SpecError, fields
from .records import make_record

PARAMETERS = (*dc.PARAMETERS, "rate")
MAX_AXIS = 101
MAX_POINTS = 4096
MAX_INTERVALS = 256
MAX_EVALUATIONS = 4096
MAX_STEPS = 64
DEFAULT_PRECISION = 1e-6
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
SCHEMA = {
    "type": "object",
    "required": ["base", "sharing", "axes"],
    "additionalProperties": False,
    "properties": {
        "base": {
            "type": "object",
            "required": ["kind", "parameters"],
            "additionalProperties": False,
            "properties": {
                "kind": {"const": dc.KIND},
                "parameters": {
                    "type": "object",
                    "properties": dict.fromkeys(dc.PARAMETERS, _NUMBER),
                    "additionalProperties": False,
                },
            },
        },
        "rate": {
            **_NUMBER,
            "description": "Positive rate below one. May be omitted when rate is an axis.",
        },
        "sharing": {"enum": list(research.SHARING)},
        "axes": {
            "type": "array",
            "minItems": 2,
            "maxItems": 3,
            "description": f"Distinct axes. At most {MAX_POINTS} Cartesian grid points.",
            "items": {
                "type": "object",
                "required": ["parameter", "values"],
                "additionalProperties": False,
                "properties": {
                    "parameter": {"enum": list(PARAMETERS)},
                    "values": {
                        "type": "array",
                        "minItems": 2,
                        "maxItems": MAX_AXIS,
                        "uniqueItems": True,
                        "items": _NUMBER,
                        "description": "Strictly increasing values in the parameter domain.",
                    },
                },
            },
        },
        "budget": {**_NUMBER, "description": "Nonnegative subsidy cap in consumption units."},
        "precision": {**_NUMBER, "description": "Positive absolute width for bisection."},
    },
}


def _rate(raw, path):
    value = dc.number(raw, path)
    if not 0 < value < 1:
        raise SpecError("invalid_rate", path, "Use a positive subsidy rate below one.")
    return value


def _validate(spec):
    fields(spec, "regions", ("base", "sharing", "axes"), ("rate", "budget", "precision"))
    if spec["sharing"] not in research.SHARING:
        raise SpecError("unsupported_assumption", "sharing", f"Choose from {research.SHARING}.")
    try:
        base = dc.parse_spec(spec["base"])
    except SpecError as exc:
        raise SpecError(exc.code, exc.path.replace("model", "base", 1), exc.message) from exc
    raw = spec["axes"]
    if not isinstance(raw, list) or len(raw) not in (2, 3):
        raise SpecError("invalid_grid", "axes", "Provide two or three parameter axes.")
    axes = {}
    for i, axis in enumerate(raw):
        path = f"axes[{i}]"
        fields(axis, path, ("parameter", "values"))
        key = axis["parameter"]
        if key not in PARAMETERS:
            raise SpecError("invalid_parameter", path + ".parameter", f"Choose from {PARAMETERS}.")
        if key in axes:
            raise SpecError("duplicate_axis", path + ".parameter", "Use each axis only once.")
        values = axis["values"]
        if not isinstance(values, list) or not 2 <= len(values) <= MAX_AXIS:
            raise SpecError("invalid_grid", path + ".values", f"Provide 2–{MAX_AXIS} values.")
        axes[key] = []
        for j, item in enumerate(values):
            where = f"{path}.values[{j}]"
            try:
                x = (
                    _rate(item, where)
                    if key == "rate"
                    else getattr(replace(base, **{key: item}), key)
                )
            except SpecError as exc:
                raise SpecError(exc.code, where, exc.message) from exc
            if axes[key] and x <= axes[key][-1]:
                raise SpecError("invalid_grid", where, "Grid values must strictly increase.")
            axes[key].append(x)
    if prod(map(len, axes.values())) > MAX_POINTS:
        raise SpecError("invalid_grid", "axes", f"Use at most {MAX_POINTS} grid points.")
    rate = _rate(spec["rate"], "rate") if "rate" in spec else None
    if rate is None and "rate" not in axes:
        raise SpecError("missing_field", "rate", "Supply a rate or a rate axis.")
    if rate is not None and "rate" in axes and rate not in axes["rate"]:
        raise SpecError("rate_mismatch", "rate", "The focus rate must be on the rate axis.")
    budget = dc.number(spec["budget"], "budget") if "budget" in spec else None
    if budget is not None and budget < 0:
        raise SpecError("invalid_budget", "budget", "Use a nonnegative subsidy cap.")
    precision = dc.number(spec.get("precision", DEFAULT_PRECISION), "precision")
    if precision <= 0:
        raise SpecError("invalid_precision", "precision", "Use a positive interval width.")
    return base, rate, axes, budget, precision


def _controls(p):
    """Each solver checks its own primitives. Also require zero-policy recovery."""
    baseline = dc.solve(p, "market")
    planner = dc.solve(p, "planner")
    zero = policy.solve(p, 0)
    for k in (*dc.QUANTITIES, *dc.PRICES):
        scale = max(float(k in ("log_c", "W")), abs(baseline[k]), abs(zero[k]))
        if abs(zero[k] - baseline[k]) > dc.TOL * scale or zero["subsidy"] or zero["tax"]:
            raise SpecError("zero_policy_mismatch", "base", "Zero policy differs from market.")
    return {"baseline": baseline, "planner": planner, "zero": zero}


def _evaluate(base, rate, axes_values, sharing, budget, controls, witnesses=None):
    changes = dict(axes_values)
    rate = changes.pop("rate", rate)
    location = {"coordinates": axes_values, "rate": rate}
    try:
        p = replace(base, **changes)
        refs = controls(p)
        row = research._point(p, rate, refs["zero"], refs["planner"], sharing)
        if rate and not row["subsidy"]:
            raise SpecError("numeric_range", "subsidy", "The positive subsidy underflowed.")
        gain = row["gap_gain"] if sharing == "closer_to_planner" else row["delta_d"]
        within = row["subsidy"] <= budget if budget is not None else None
        point = {
            **location,
            "status": "verified",
            **{k: row[k] for k in ("delta_W", "delta_d", "gap_gain", "subsidy", "joint")},
            "sharing_gain": gain,
            "budget_slack": budget - row["subsidy"] if budget is not None else None,
            "within_budget": within,
            "feasible_joint": False if within is False else row["joint"],
            "residual": max(row["residual"], *(z["residual"] for z in refs.values())),
        }
        joint = point["joint"]
        if witnesses is not None and joint is not None and joint not in witnesses:
            evidence = research._witness(p, refs, row)
            if not all(check["valid"] for check in evidence["checks"].values()):
                raise SpecError("invalid_equilibrium", "point", "Witness failed verification.")
            witnesses[joint] = {**evidence, "coordinates": axes_values, "point": point}
        return point
    except SpecError as exc:
        return {
            **location,
            "status": "unsolved",
            "error": exc.to_dict(),
            "joint": None,
            "feasible_joint": None,
            "within_budget": None,
        }


def _edges(axes, count):
    """Cartesian product order has the last axis varying fastest."""
    stride = count
    for name, values in axes.items():
        stride //= len(values)
        for i in range(count):
            if i // stride % len(values) < len(values) - 1:
                yield name, i, i + stride


def _refine(left, right, parameter, metric, precision, evaluate, coverage):
    lo, hi = left["coordinates"][parameter], right["coordinates"][parameter]
    a, b = left[metric], right[metric]
    error = None
    steps = 0
    while hi - lo > precision:
        x = lo + (hi - lo) / 2
        if not lo < x < hi or steps == MAX_STEPS:
            error = {"code": "precision_limit"}
            break
        if coverage["evaluations"] >= MAX_EVALUATIONS:
            error = {"code": "evaluation_limit"}
            break
        coverage["evaluations"] += 1
        steps += 1
        mid = evaluate({**left["coordinates"], parameter: x})
        if mid["status"] != "verified":
            error = {**mid["error"], "value": x}
            break
        value = mid[metric]
        if (a < 0 and value < 0) or (a > 0 and value > 0):
            lo, a = x, value
        else:
            hi, b = x, value
    interval = {"lower": lo, "upper": hi, "width": hi - lo, "lower_value": a, "upper_value": b}
    if error is not None:
        return {**interval, "error": error}
    estimate = lo + (hi - lo) / 2
    return {
        **interval,
        "estimate": estimate,
        "coordinates": {**left["coordinates"], parameter: estimate},
        "from_sign": 1 if a > 0 else -1,
    }


def _boundaries(axes, points, precision, budget, evaluate):
    metrics = ["delta_W", "sharing_gain"]
    if budget is not None:
        metrics.append("budget_slack")
    resolved, unresolved = [], []
    coverage = {
        "edges": 0,
        "verified_edges": 0,
        "unsolved_edges": 0,
        "near_zero_pairs": 0,
        "sign_changes": 0,
        "omitted": 0,
        "evaluations": 0,
        "max_intervals": MAX_INTERVALS,
        "max_evaluations": MAX_EVALUATIONS,
        "max_steps": MAX_STEPS,
    }
    for name, i, j in _edges(axes, len(points)):
        coverage["edges"] += 1
        left, right = points[i], points[j]
        if left["status"] != "verified" or right["status"] != "verified":
            coverage["unsolved_edges"] += 1
            continue
        coverage["verified_edges"] += 1
        for metric in metrics:
            a, b = left[metric], right[metric]
            tolerance = 0.0 if metric == "budget_slack" else research.SIGN_TOL
            if min(abs(a), abs(b)) <= tolerance:
                coverage["near_zero_pairs"] += 1
                continue
            if (a > 0) == (b > 0):
                continue
            coverage["sign_changes"] += 1
            if (
                len(resolved) + len(unresolved) >= MAX_INTERVALS
                or coverage["evaluations"] >= MAX_EVALUATIONS
            ):
                coverage["omitted"] += 1
                continue
            record = {"parameter": name, "metric": metric, "edge": [i, j]}
            result = _refine(left, right, name, metric, precision, evaluate, coverage)
            target = unresolved if "error" in result else resolved
            target.append({**record, **result})
    coverage.update(
        resolved=len(resolved),
        unresolved=len(unresolved),
        truncated=bool(coverage["omitted"])
        or any(r["error"]["code"] == "evaluation_limit" for r in unresolved),
    )
    return resolved, unresolved, coverage


def _contours(axes, points, boundaries, budget):
    """Join two bracketed crossings in a cell, never guess how a saddle connects."""
    nx, ny, *extra = map(len, axes.values())
    nz = extra[0] if extra else 1
    metrics = ["delta_W", "sharing_gain"]
    if budget is not None:
        metrics.append("budget_slack")
    by_edge = {(b["metric"], *b["edge"]): n for n, b in enumerate(boundaries)}
    segments = []
    ambiguous = missing = near_zero = incomplete = 0
    for i, j, k in product(range(nx - 1), range(ny - 1), range(nz)):
        sw = (i * ny + j) * nz + k
        ne = sw + (ny + 1) * nz
        nw, se = sw + nz, ne - nz
        nodes = (sw, se, ne, nw)
        if any(points[n]["status"] != "verified" for n in nodes):
            missing += 1
            continue
        for key in metrics:
            tol = 0 if key == "budget_slack" else research.SIGN_TOL
            if any(abs(points[n][key]) <= tol for n in nodes):
                near_zero += 1
                continue
            intersections = [
                by_edge.get((key, a, b))
                for a, b in ((sw, se), (se, ne), (nw, ne), (sw, nw))
                if (points[a][key] > 0) != (points[b][key] > 0)
            ]
            if len(intersections) == 4:
                ambiguous += 1
            elif None in intersections:
                incomplete += 1
            elif len(intersections) == 2:
                segments.append(
                    {
                        "metric": key,
                        "cell": [i, j, k] if extra else [i, j],
                        "boundaries": intersections,
                    }
                )
    return {
        "scope": "piecewise_linear_on_xy_slices",
        "segments": segments,
        "missing_cells": missing,
        "near_zero_metrics": near_zero,
        "ambiguous_metrics": ambiguous,
        "incomplete_metrics": incomplete,
    }


def _largest_box(mask, shape):
    """Largest all-true Cartesian block, breaking ties by traversal order."""
    size, bounds = 0, []
    if len(shape) == 1:
        start = 0
        for i, ok in enumerate(mask):
            if not ok:
                start = i + 1
            elif i - start + 1 > size:
                size, bounds = i - start + 1, [(start, i)]
        return size, bounds
    stride = prod(shape[1:])
    for lo in range(shape[0]):
        common = [True] * stride
        for hi in range(lo, shape[0]):
            block = mask[hi * stride : (hi + 1) * stride]
            common = [a and b for a, b in zip(common, block)]
            if not any(common):
                break
            area, rest = _largest_box(common, shape[1:])
            if (hi - lo + 1) * area > size:
                size, bounds = (hi - lo + 1) * area, [(lo, hi), *rest]
    return size, bounds


def _revision(axes, points):
    # Leave the longest axis to the linear-time run search.
    names = sorted(axes, key=lambda name: len(axes[name]))
    ordered = sorted(points, key=lambda p: tuple(p["coordinates"][name] for name in names))
    count, bounds = _largest_box(
        [p["joint"] is True for p in ordered], [len(axes[k]) for k in names]
    )
    result = {
        "scope": "finite_grid",
        "selection": "largest_contiguous_all_positive_box",
        "sample_count": count,
        "proof_obligations": [
            "证明所列参数范围内市场、无政策参照和社会最优解的存在性及所用分支的适用条件。",
            "推导福利差与所选共享指标严格为正的充分条件，排除网格之间的变号与相切。",
            "在独立于本次筛选的参数样本上复核猜想。",
        ],
    }
    if count < 2:
        return {
            **result,
            "status": "insufficient_support",
            "conditions": [],
            "text": "没有找到包含至少两个相邻双改善样本的网格区域，暂不提出收窄猜想。",
        }
    limits = dict(zip(names, bounds))
    conditions = []
    for name, values in axes.items():
        lo, hi = limits[name]
        conditions.append(
            {"parameter": name, "lower": values[lo], "upper": values[hi], "count": hi - lo + 1}
        )
    return {
        **result,
        "status": "supported_on_grid",
        "conditions": conditions,
        "text": f"所列范围内的 {count} 个网格样本均改善共享和福利。范围由本次扫描筛选，连续域结论仍待证明。",
    }


def run(spec: dict) -> dict:
    """Scan verified samples and refine sign changes only on adjacent solved edges."""
    base, rate, axes, budget, precision = _validate(spec)
    sharing = spec["sharing"]
    controls = lru_cache(maxsize=128)(_controls)
    witnesses = {}

    def evaluate(coordinates, collect=False):
        return _evaluate(
            base, rate, coordinates, sharing, budget, controls, witnesses if collect else None
        )

    points = [evaluate(dict(zip(axes, values)), True) for values in product(*axes.values())]
    boundaries, unresolved, coverage = _boundaries(axes, points, precision, budget, evaluate)
    verified = [p for p in points if p["status"] == "verified"]
    yes = sum(p["joint"] is True for p in verified)
    no = sum(p["joint"] is False for p in verified)
    result = {
        "base": base.to_dict(),
        "rate": rate,
        "sharing": sharing,
        "axes": [{"parameter": name, "values": values} for name, values in axes.items()],
        "budget": budget,
        "precision": precision,
        "summary": {
            "scope": "finite_grid",
            "sign_tolerance": research.SIGN_TOL,
            "attempted": len(points),
            "verified": len(verified),
            "unsolved": len(points) - len(verified),
            "joint_improvements": yes,
            "joint_rejections": no,
            "undetermined": len(verified) - yes - no,
            "feasible_improvements": sum(p["feasible_joint"] is True for p in verified),
            "max_residual": max((p["residual"] for p in verified), default=None),
        },
        "points": points,
        "boundaries": boundaries,
        "contours": _contours(axes, points, boundaries, budget),
        "unresolved_intervals": unresolved,
        "boundary_coverage": coverage,
        "witness": witnesses.get(True),
        "counterexample": witnesses.get(False),
        "revised_claim": _revision(axes, points),
    }
    # A successful scan must fit a CLI record including the original inputs,
    # indentation, and the newline printed to stdout.
    record = make_record("scan_regions", spec, result)
    if len(encode_json(record, pretty=True).encode("utf-8")) + 1 > MAX_INPUT:
        raise SpecError("result_too_large", "axes", "Reduce the grid to fit a 4 MiB record.")
    return result
