"""Independent two-state RBC control. Read only model primitives and candidate allocations.

Enumerate shock strings, price factors from output, and sum discounted welfare
over all observed histories. Never import the model compiler, solver or verifier.
"""

import argparse
import json
import math
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from itertools import pairwise, product
from pathlib import Path

TOL = Decimal("1e-9")
PRECISION = 48
METRICS = {"consumption": "c", "hours": "hours", "investment": "investment"}
FLOWS = {"c", "hours", "investment", "next_k", "w", "r", "kd", "hd", "y"}


def _num(x):
    if type(x) not in (int, float, str, Decimal):
        raise ValueError("Expected a finite scalar.")
    parts = str(x).split("/")
    if len(parts) == 2:
        value = Decimal(parts[0]) / Decimal(parts[1])
    else:
        value = Decimal(str(x))
    if not value.is_finite():
        raise ValueError("Nonfinite input.")
    return value


def _float(x):
    value = float(x)
    if not math.isfinite(value):
        raise ValueError("Control result outside the reporting range.")
    return value


def _inputs(record):
    if record["tool"] != "run_model":
        raise ValueError("Expected a run_model experiment.")
    m = record["arguments"]["model"]
    if m["kind"] != "dynamic.system" or m.get("series") or set(m["states"]) != {"k"}:
        raise ValueError("Expected the stochastic capital-only RBC example.")
    # Match the economic primitives explicitly. A different utility, resource
    # equation or timing convention needs its own control derivation.
    family, firm = m["agents"]
    (budget,) = family["constraints"]
    rows = [
        (e["id"], e["expression"].replace(" ", ""), e.get("check_only", False))
        for e in m["equations"]
    ]
    if not (
        family["id"] == "family"
        and family["controls"] == ["c", "next_k", "hours"]
        and family["discount"] == "beta"
        and family["objective"].replace(" ", "") == "(c**(1-sigma)-1)/(1-sigma)-chi*hours**2/2"
        and family["terminal"].replace(" ", "") == "bequest_weight*(k**(1-sigma)-1)/(1-sigma)"
        and budget["id"] == "budget"
        and budget["expression"].replace(" ", "") == "c+next_k=(1-delta+r)*k+w*hours"
        and firm["id"] == "firm"
        and firm["controls"] == ["kd", "hd"]
        and firm["objective"].replace(" ", "") == "A*kd**alpha*hd**(1-alpha)-r*kd-w*hd"
        and not any(firm.get(k) for k in ("constraints", "discount", "terminal"))
        and rows
        == [
            ("capital", "kd=k", False),
            ("labor", "hd=hours", False),
            ("output", "y=A*kd**alpha*hd**(1-alpha)", False),
            ("accumulation", "investment=next_k-(1-delta)*k", False),
            ("goods", "y=c+investment", True),
        ]
        and m["states"]["k"]["domain"] == "positive"
        and len(m["variables"]) == len(FLOWS) - 1
        and {v["id"]: v["domain"] for v in m["variables"]}
        == {k: "real" if k == "investment" else "positive" for k in FLOWS - {"next_k"}}
    ):
        raise ValueError("Unsupported RBC primitives. Use the equations of examples/rbc.json.")
    T = m["periods"]
    p = {k: _num(v["value"]) for k, v in m["parameters"].items()}
    k0 = _num(m["states"]["k"]["initial"])
    if not (
        type(T) is int
        and 2 <= T <= 7
        and k0 > 0
        and set(p) == {"alpha", "beta", "delta", "chi", "sigma", "bequest_weight"}
        and 0 < p["alpha"] < 1
        and 0 < p["beta"] <= 1
        and 0 <= p["delta"] <= 1
        and min(p["sigma"], p["chi"], p["bequest_weight"]) > 0
        and p["sigma"] != 1
    ):
        raise ValueError("Unsupported RBC calibration.")
    process = m["process"]
    start = process["initial"]
    A = list(map(_num, process["values"]["A"]))
    P = [[Fraction(str(x)) for x in row] for row in process["transition"]]
    if not (
        type(start) is int
        and start in (0, 1)
        and set(process["values"]) == {"A"}
        and len(A) == 2
        and 0 < A[0] < A[1]
        and len(P) == 2
        and all(len(row) == 2 and min(row) > 0 and sum(row) == 1 for row in P)
    ):
        raise ValueError("Use two ordered productivity states and strictly positive probabilities.")
    return T, start, A, P, p, k0


def _audit(record):
    T, start, A, P, p, k0 = _inputs(record)
    raw = record["result"]["solution"]["candidate"]
    if set(raw["utilities"]) != {"family", "firm"}:
        raise ValueError("Expected household and firm objectives.")
    if len(raw["nodes"]) != 2**T - 1:
        raise ValueError("The candidate must cover every reachable history.")
    a, beta, keep = p["alpha"], p["beta"], 1 - p["delta"]
    chi, sigma, bequest = p["chi"], p["sigma"], p["bequest_weight"]

    def utility(x):
        return (x ** (1 - sigma) - 1) / (1 - sigma)

    # Prefixes in lexicographic order at each date give the file's node IDs.
    # Compute unconditional probabilities directly as products along a prefix.
    levels = [[(start, *tail) for tail in product((0, 1), repeat=t)] for t in range(T)]
    prob, flows, rental, residuals, summaries = {}, {}, {}, {}, []
    means, family, firm = [], Decimal(0), Decimal(0)

    def check(name, actual, expected):
        residuals[name] = _float(abs(actual - expected) / max(1, abs(actual), abs(expected)))

    for t, level in enumerate(levels):
        for path in level:
            i = len(flows)
            row = raw["nodes"][i]
            if not (
                type(row["id"]) is int
                and row["id"] == i
                and set(row["states"]) == {"k"}
                and set(row["values"]) == FLOWS
                and set(row["multipliers"]) == {"mu_family_budget"}
            ):
                raise ValueError(f"Malformed candidate at node {i}.")
            v = flows[path] = {k: _num(x) for k, x in row["values"].items()}
            k = _num(row["states"]["k"])
            if k <= 0 or any(v[x] <= 0 for x in FLOWS - {"investment"}):
                raise ValueError(f"Nonpositive capital, consumption, input or price at node {i}.")
            inherited = k0 if t == 0 else flows[path[:-1]]["next_k"]
            key = f"n{i}."
            if t:
                residuals[key + "inheritance"] = int(k != inherited)
            else:
                check(key + "inheritance", k, inherited)
            mass = math.prod((P[x][y] for x, y in pairwise(path)), start=Fraction(1))
            prob[path] = _num(mass.numerator) / mass.denominator
            summaries.append({"id": i, "history": list(path), "probability": str(mass)})
            h, c = v["hours"], v["c"]
            y = A[path[-1]] * k**a * h ** (1 - a)
            r = rental[path] = a * y / k
            w, mu = (1 - a) * y / h, c ** (-sigma)
            check(key + "capital_market", v["kd"], k)
            check(key + "labor_market", v["hd"], h)
            check(key + "production", v["y"], y)
            check(key + "wage", v["w"], w)
            check(key + "rental", v["r"], r)
            check(key + "hours", chi * h, w * mu)
            check(key + "marginal_utility", _num(row["multipliers"]["mu_family_budget"]), mu)
            check(key + "investment", v["investment"], v["next_k"] - keep * k)
            check(key + "resources", c + v["investment"], y)
            check(key + "budget", c + v["next_k"], (keep + v["r"]) * k + v["w"] * h)
            profit = y - v["w"] * h - v["r"] * k
            check(key + "zero_profit", profit, 0)
            firm += prob[path] * profit
            family += prob[path] * beta**t * (utility(c) - chi * h * h / 2)
            if t + 1 == T:
                family += prob[path] * beta**T * bequest * utility(v["next_k"])
        check(f"t{t}.probability", sum(prob[s] for s in level), 1)
        means.append(
            {label: sum(prob[s] * flows[s][key] for s in level) for label, key in METRICS.items()}
        )

    for i, path in enumerate(flows):
        v = flows[path]
        if len(path) < T:
            rhs = sum(
                _num(str(P[path[-1]][z]))
                * (keep + rental[path + (z,)])
                * flows[path + (z,)]["c"] ** (-sigma)
                for z in (0, 1)
            )
            condition = "conditional_euler"
        else:
            rhs = bequest * v["next_k"] ** (-sigma)
            condition = "terminal_euler"
        check(f"n{i}.{condition}", v["c"] ** (-sigma), beta * rhs)
    for name, value in (("family", family), ("firm", firm)):
        check("utility." + name, _num(raw["utilities"][name]), value)
    worst = max(residuals, key=residuals.get)
    report = {
        "valid": residuals[worst] <= float(TOL),
        "initial": start,
        "histories": summaries,
        "expected_utility": {"family": _float(family), "firm": _float(firm)},
        "residuals": residuals,
        "largest_error": residuals[worst],
        "condition": worst,
        "tolerance": float(TOL),
    }
    return report, means, flows


def audit(record):
    """Audit a single exported record without using compiled equations or solve flags."""
    with localcontext(Context(prec=PRECISION)):
        return _audit(record)[0]


def _change(low, high):
    delta = high - low
    return {
        "low": _float(low),
        "high": _float(high),
        "change": _float(delta),
        "direction": "up" if delta > TOL else "down" if delta < -TOL else "unresolved",
    }


def compare(baseline, high):
    """Contrast expected paths and sibling shocks, withholding invalid comparisons."""
    a, b = (r["arguments"]["model"] for r in (baseline, high))
    if (
        a["process"]["initial"] != 0
        or b["process"]["initial"] != 1
        or b != {**a, "process": {**a["process"], "initial": 1}}
    ):
        raise ValueError("The records must differ only in process.initial, from 0 to 1.")
    with localcontext(Context(prec=PRECISION)):
        low_report, low_path, low_flows = _audit(baseline)
        high_report, high_path, high_flows = _audit(high)
        result = {
            "valid": low_report["valid"] and high_report["valid"],
            "audits": {"low": low_report, "high": high_report},
            "expected_changes": [],
            "surprises": [],
        }
        if not result["valid"]:
            return result
        for t, (lo, hi) in enumerate(zip(low_path, high_path, strict=True)):
            result["expected_changes"].append(
                {"period": t, **{k: _change(lo[k], hi[k]) for k in METRICS}}
            )
        for start, (flows, means) in enumerate(((low_flows, low_path), (high_flows, high_path))):
            row = {
                "initial": start,
                "period": 1,
                "inherited_capital": _float(flows[(start,)]["next_k"]),
                "nodes": [1, 2],
            }
            for label, key in METRICS.items():
                lo, hi = (flows[(start, z)][key] for z in (0, 1))
                forecast = means[1][label]
                row[label] = {
                    **_change(lo, hi),
                    "forecast": _float(forecast),
                    "low_innovation": _float(lo - forecast),
                    "high_innovation": _float(hi - forecast),
                }
            result["surprises"].append(row)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline_record", type=Path)
    parser.add_argument("high_record", type=Path)
    args = parser.parse_args()
    try:
        result = compare(
            *(
                json.loads(p.read_bytes(), parse_float=Decimal)
                for p in (args.baseline_record, args.high_record)
            )
        )
    except (ArithmeticError, AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(f"Cannot audit RBC records: {exc}")
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
