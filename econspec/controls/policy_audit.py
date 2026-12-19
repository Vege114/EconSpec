"""Independent Decimal controls for innovation subsidies and finite policy searches.

The numerical path uses the joint first-order conditions in labor coordinates.
Neither initial values nor calibration constants are taken from a reported solution.
"""

import argparse
import json
from decimal import Decimal as D
from decimal import localcontext
from functools import lru_cache
from itertools import product
from math import prod
from pathlib import Path

PRECISION = 60
TARGET = D("1e-44")
TOLERANCE = D("1e-11")
SIGN_TOLERANCE = D("1e-10")
DEFAULTS = {
    "eta1": "0.65",
    "eta2": "0.65",
    "chi_s": "0.2",
    "chi_c": "0.2",
    "gamma": "2.5",
    "N": 1,
    "theta": "0.85",
    "phi": "0.1",
}


def _number(value):
    if isinstance(value, bool):
        raise TypeError("A boolean is not a quantity.")
    top, slash, bottom = str(value).partition("/")
    x = D(top) / D(bottom) if slash else D(top)
    if not x.is_finite():
        raise ValueError("Expected a finite decimal.")
    return x


def reference(parameters, rate=0, *, planner=False):
    """Solve on (storage labor, innovation labor). Return Decimal levels and residual."""
    with localcontext(prec=PRECISION):
        if parameters.keys() - DEFAULTS.keys():
            raise ValueError("Unknown calibration parameter.")
        e, f, cs, cc, g, N, t, phi = (
            _number(parameters.get(k, default)) for k, default in DEFAULTS.items()
        )
        rate = _number(rate)
        if not (
            0 <= rate < 1
            and 0 < e < 1
            and 0 < f < 1
            and 0 <= t <= 1
            and g > 1
            and min(cs, cc, N) > 0
            and phi >= 0
        ):
            raise ValueError("Invalid primitive or subsidy rate.")
        if planner and rate:
            raise ValueError("The resource planner does not use the subsidy.")
        b, q, h = 1 - 1 / g, 1 - rate, 1 - f
        a, z = (e + 1 / (g - 1), D(1)) if planner else (1 / g, b)
        B, H = z * (1 - e), phi / cs**2
        scale = N**t / (cs**f * cc**h)

        def equations(s, j):
            u = 1 - s - j
            entry = scale * j * (s / j) ** f
            r = entry / (N + entry)
            x = (z * e + a * r * f) / s - B / u - H * s
            y = a * r * h / j - q * B / u
            return x, y, r, entry, max(abs(x), abs(y))

        s, j = D("0.3"), D("0.2")
        if q < D("0.05"):
            # Near full subsidy, j approaches one and r scales as s**f.
            remaining = q ** (1 / (1 + f))
            s, j = e * remaining, 1 - remaining
        current = equations(s, j)
        for _ in range(100):
            u = 1 - s - j
            x, y, r, entry, residual = current
            if residual <= TARGET:
                break
            v = a * r * (1 - r)
            ss = (v * f**2 - z * e - a * r * f) / s**2 - B / u**2 - H
            sj = v * f * h / (s * j) - B / u**2
            js = v * f * h / (s * j) - q * B / u**2
            jj = (v * h**2 - a * r * h) / j**2 - q * B / u**2
            det = ss * jj - sj * js
            ds, dj = (sj * y - jj * x) / det, (js * x - ss * y) / det
            step = D(1)
            for _ in range(80):
                S, J = s + step * ds, j + step * dj
                if S > 0 and J > 0 and S + J < 1:
                    trial = equations(S, J)
                    if trial[-1] < residual:
                        s, j, current = S, J, trial
                        break
                step /= 2
            else:
                raise ArithmeticError("No feasible residual-reducing Newton step.")
        else:
            raise ArithmeticError("Newton iteration limit.")

        # CES reconstruction, followed by data-intermediary and household budgets.
        M = N + entry
        d, K1, K2 = s / cs, u / cc, j / cc
        per_line = d**e * (K1 / M) ** (1 - e)
        c = (M * per_line**b) ** (1 / b)
        log_c, privacy = c.ln(), -phi * d**2 / 2
        levels = {
            "L_s": s,
            "L_c": u + j,
            "kappa": j / (u + j),
            "d": d,
            "K_c": K1 + K2,
            "K_c1": K1,
            "K_c2": K2,
            "delta_N": entry,
            "Y_v": per_line,
            "c": c,
            "log_c": log_c,
            "privacy": privacy,
            "W": log_c + privacy,
            "residual": residual,
        }
        if planner:
            return levels
        w = c * ((b * e + r * f / g) / s - H * s)
        pi, pc, tax = c / (g * M), w * cc, rate * w * j
        return {
            **levels,
            "rate": rate,
            "p_v": (c / per_line) ** (1 / g),
            "p_D1": b * e * c / (M * d),
            "p_D2": pi * entry * f / d,
            "pi": pi,
            "p_d": c * phi * d,
            "w": w,
            "p_Kc": pc,
            "p_Kc1": pc,
            "p_Kc2": q * pc,
            "production_payment": w * u,
            "production_subsidy": D(0),
            "compute_bill": w * j,
            "entrant_payment": q * w * j,
            "subsidy": tax,
            "tax": tax,
            "government_balance": D(0),
            "gross_profit": M * pi,
            "entry_cost": pi * entry,
            "household_profit": c + tax - w - c * phi * d**2,
        }


def _joint(gain, welfare):
    x = min(gain, welfare)
    return True if x > SIGN_TOLERANCE else False if x < -SIGN_TOLERANCE else None


class _Comparison:
    def __init__(self, sharing, budget):
        if sharing not in ("closer_to_planner", "higher_quantity"):
            raise ValueError("Unknown sharing objective.")
        self.sharing = sharing
        self.budget = None if budget is None else _number(budget)
        self.unsolved = []
        self.mismatches = []
        self.checked = 0
        self.max_error = self.max_residual = D(0)
        self.worst_field = None
        self.solve = lru_cache(maxsize=128)(
            lambda inputs, rate, planner: reference(dict(inputs), rate, planner=planner)
        )

    def compare(self, path, saved, expected):
        for key, value in expected.items():
            field = f"{path}.{key}"
            if key not in saved:
                self.mismatches.append(field)
                continue
            actual = saved[key]
            if isinstance(value, D):
                observed = _number(actual)
                error = abs(observed - value)
                if error > self.max_error:
                    self.max_error, self.worst_field = error, field
                # Only signed log levels and changes need a floor near zero.
                signed = key in (
                    "log_c",
                    "W",
                    "delta_W",
                    "delta_d",
                    "gap_gain",
                    "sharing_gain",
                    "min_sharing_gain",
                    "objective",
                    "budget_slack",
                    "lower_margin",
                    "upper_margin",
                )
                if error <= TOLERANCE * max(int(signed), abs(value), abs(observed)):
                    continue
            elif type(actual) is type(value) and actual == value:
                continue
            self.mismatches.append(field)

    def evaluate(self, path, parameters, rate, saved=None):
        if saved is not None and saved["status"] in ("undetermined", "unsolved"):
            self.unsolved.append({"path": path, "source": "reported", "error": saved["error"]})
            return None
        inputs = tuple(sorted(parameters.items()))
        try:
            zero = self.solve(inputs, D(0), False)
            planner = self.solve(inputs, D(0), True)
            row = self.solve(inputs, rate, False)
        except ArithmeticError as exc:
            self.unsolved.append({"path": path, "source": "decimal", "error": str(exc)})
            return None
        self.max_residual = max(self.max_residual, *(z["residual"] for z in (row, zero, planner)))
        self.checked += 1
        target = planner["d"]
        gap = abs(zero["d"] - target) - abs(row["d"] - target)
        dd, dw = row["d"] - zero["d"], row["W"] - zero["W"]
        slack = None if self.budget is None else self.budget - row["subsidy"]
        return row, {
            "delta_d": dd,
            "delta_W": dw,
            "gap_gain": gap,
            "subsidy": row["subsidy"],
            "sharing_gain": gap if self.sharing == "closer_to_planner" else dd,
            "budget_slack": slack,
        }

    def report(self):
        status = "incomplete" if self.unsolved else "matched"
        return {
            "status": "mismatch" if self.mismatches else status,
            "precision": PRECISION,
            "tolerance": float(TOLERANCE),
            "checked": self.checked,
            "max_absolute_error": float(self.max_error),
            "worst_field": self.worst_field,
            "max_decimal_residual": float(self.max_residual),
            "unsolved": self.unsolved,
            "mismatches": self.mismatches,
        }


def audit_regions(spec, result):
    """Reconstruct grid coordinates from the inputs and count both sign conventions."""
    with localcontext(prec=PRECISION):
        audit = _Comparison(spec["sharing"], spec.get("budget"))
        axes = {a["parameter"]: a["values"] for a in spec["axes"]}
        length = prod(map(len, axes.values()))
        if (
            len(axes) != len(spec["axes"])
            or len(axes) not in (2, 3)
            or any(not 2 <= len(axis) <= 101 for axis in axes.values())
            or length != len(result["points"])
            or length > 4096
        ):
            raise ValueError("Inconsistent grid dimensions.")
        counts = {"closer_to_planner": 0, "higher_quantity": 0}
        feasible = rejected = 0
        for i, values in enumerate(product(*axes.values())):
            path, point = f"points[{i}]", result["points"][i]
            coords = {k: _number(v) for k, v in zip(axes, values, strict=True)}
            audit.compare(f"{path}.coordinates", point["coordinates"], coords)
            rate = coords.pop("rate") if "rate" in coords else _number(spec["rate"])
            p = {**spec["base"]["parameters"], **coords}
            evaluation = audit.evaluate(path, p, rate, point)
            if evaluation is None:
                continue
            _, changes = evaluation
            dw = changes["delta_W"]
            counts["closer_to_planner"] += _joint(changes["gap_gain"], dw) is True
            counts["higher_quantity"] += _joint(changes["delta_d"], dw) is True
            joint = _joint(changes["sharing_gain"], dw)
            slack = changes["budget_slack"]
            within = None if slack is None else slack >= 0
            good = False if within is False else joint
            feasible += good is True
            rejected += joint is False
            audit.compare(
                path,
                point,
                {
                    **changes,
                    "status": "verified",
                    "rate": rate,
                    "joint": joint,
                    "within_budget": within,
                    "feasible_joint": good,
                },
            )
        if not audit.unsolved:
            audit.compare(
                "summary",
                result["summary"],
                {
                    "attempted": length,
                    "verified": length,
                    "joint_improvements": counts[audit.sharing],
                    "joint_rejections": rejected,
                    "feasible_improvements": feasible,
                    "undetermined": length - rejected - counts[audit.sharing],
                    "unsolved": 0,
                },
            )
        return {**audit.report(), "scope": "grid_points", "joint_improvements": counts}


def _summary(cases):
    worst = min(cases, key=lambda case: case["delta_W"])
    return {
        "status": "feasible" if all(c["status"] == "feasible" for c in cases) else "infeasible",
        "objective": worst["delta_W"],
        "worst_scenario": worst["index"],
        "max_subsidy": max(c["subsidy"] for c in cases),
        "budget_slack": min(c["budget_slack"] for c in cases),
        "min_sharing_gain": min(c["sharing_gain"] for c in cases),
    }


def audit_choice(spec, result):
    """Check reported levels, finite-grid rankings and both sides of constraint crossings."""
    with localcontext(prec=PRECISION):
        model, domain = spec["model"], spec["domain"]
        audit = _Comparison(model["assumptions"]["sharing"], spec["budget"])
        initial = model["base"]["parameters"]
        params = [initial, *({**initial, **p} for p in spec.get("perturbations", []))]
        lower, upper = map(_number, (domain["lower"], domain["upper"]))
        n = domain.get("steps", 20)
        if not 2 <= n <= 80 or len(result["grid"]) != n + 1 or len(params) > 6:
            raise ValueError("Inconsistent number of rates or parameter scenarios.")

        def cases(path, rate, count, saved=None, full=False):
            rows = []
            if saved is not None and len(saved) != count:
                raise ValueError(f"Missing or extra scenario at {path}.")
            for i, p in enumerate(params[:count]):
                field = f"{path}.cases[{i}]"
                case = saved[i] if saved is not None else None
                pair = audit.evaluate(field, p, rate, case)
                if pair is None:
                    continue
                candidate, values = pair
                feasible = values["budget_slack"] >= 0 and (
                    not spec.get("require_sharing", False) or values["sharing_gain"] >= 0
                )
                expected = {
                    "index": i,
                    "status": "feasible" if feasible else "infeasible",
                    **{
                        k: values[k] for k in ("delta_W", "budget_slack", "sharing_gain", "subsidy")
                    },
                }
                if case is not None:
                    audit.compare(field, case, expected)
                    if full:
                        audit.compare(
                            field + ".candidate",
                            case["candidate"],
                            {k: v for k, v in candidate.items() if k != "residual"},
                        )
                rows.append(expected)
            return rows if len(rows) == count else None

        best = {"nominal": None, "robust": None}
        for i, point in enumerate(result["grid"]):
            path = f"grid[{i}]"
            rate = lower + (upper - lower) * i / n
            audit.compare(path, point, {"rate": rate})
            values = cases(path, rate, len(params), point["cases"])
            if values is None:
                continue
            for name, rows in (("nominal", values[:1]), ("robust", values)):
                summary = {"rate": rate, **_summary(rows)}
                audit.compare(f"{path}.{name}", point[name], summary)
                if summary["status"] == "feasible" and (
                    best[name] is None or summary["objective"] > best[name]["objective"]
                ):
                    best[name] = summary

        rates = {}
        for name, count in (("nominal", 1), ("robust", len(params))):
            outcome = result[name]
            if outcome["unresolved_intervals"]:
                audit.unsolved.append(
                    {"source": "reported", "path": name + ".unresolved_intervals"}
                )
            if best[name] is not None and not audit.unsolved:
                audit.compare(name + ".grid_best", outcome["grid_best"] or {}, best[name])
            chosen = outcome["candidate"]
            rates[name] = None
            if chosen is not None:
                path = name + ".candidate"
                rate = _number(chosen["rate"])
                rows = cases(path, rate, count, chosen["cases"], full=True)
                if rows is not None:
                    summary = _summary(rows)
                    audit.compare(path, chosen, summary)
                    if summary["status"] != "feasible" or not lower <= rate <= upper:
                        audit.mismatches.append(path + ".feasibility")
                    if best[name] and summary["objective"] + TOLERANCE < best[name]["objective"]:
                        audit.mismatches.append(path + ".below_grid_best")
                    rates[name] = float(rate)
            elif best[name] and not audit.unsolved:
                audit.mismatches.append(name + ".candidate")
            for i, interval in enumerate(outcome["refinements"]):
                if interval["kind"] not in ("sharing", "budget"):
                    continue
                path = f"{name}.refinements[{i}]"
                key = "budget_slack" if interval["kind"] == "budget" else "min_sharing_gain"
                margins = {}
                for side in ("lower", "upper"):
                    rows = cases(path + "." + side, _number(interval[side]), count)
                    if rows is not None:
                        margins[side + "_margin"] = _summary(rows)[key]
                audit.compare(path, interval, margins)
                if len(margins) == 2 and len({x >= 0 for x in margins.values()}) != 2:
                    audit.mismatches.append(path + ".crossing")
        return {
            **audit.report(),
            "scope": "grid_candidates_and_constraint_brackets",
            "rates": rates,
        }


def main():
    from ..jsonio import MAX_INPUT, decode_json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="JSON exported by regions or choose --record")
    args = parser.parse_args()
    try:
        with args.record.open("rb") as handle:
            record = decode_json(handle.read(MAX_INPUT + 1))
        audit = {"scan_regions": audit_regions, "choose_policy": audit_choice}[record["tool"]]
        report = audit(record["arguments"], record["result"])
    except (OSError, KeyError, TypeError, ArithmeticError, ValueError) as exc:
        parser.error(f"Invalid policy record: {exc}")
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    if report["status"] != "matched":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
