"""Stationary Melitz trade with Pareto draws and symmetric destinations.

The solver uses conditional means and cutoff pricing. The checker instead
integrates demand and profits against the ex ante draw distribution.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Context, Decimal, Underflow, localcontext
from fractions import Fraction
from sys import float_info

from .model import NUMBER_PATTERN, SpecError, fields, rational

KIND = "trade.melitz"
TOLERANCE = 1e-10
_CONTEXT = Context(prec=80)
_CONTEXT.traps[Underflow] = True
_CASES = {"baseline": "baseline_iceberg", "policy": "iceberg"}
PARAMETERS = (
    "labor",
    "partners",
    "sigma",
    "shape",
    "minimum",
    "fixed_labor",
    "export_labor",
    "entry_labor",
    "exit_rate",
    "baseline_iceberg",
    "iceberg",
)
_LEVELS = (
    "markup",
    "domestic_cutoff",
    "export_cutoff",
    "survival",
    "export_share",
    "firms",
    "exporters",
    "entrants",
    "varieties",
    "mean_profit",
    "domestic_revenue",
    "export_revenue",
    "variable_labor",
    "overhead_labor",
    "export_labor_used",
    "entry_labor_used",
    "domestic_productivity",
    "export_productivity",
    "industry_productivity",
    "delivered_productivity",
    "price_index",
    "welfare",
)
_CHANGES = (
    "domestic_cutoff",
    "export_cutoff",
    "export_share",
    "firms",
    "exporters",
    "export_revenue",
    "domestic_productivity",
    "industry_productivity",
    "delivered_productivity",
    "welfare",
)
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_DECISION = {"enum": ["exit", "domestic_only", "domestic_and_export"]}


def _object(props):
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


MODEL_SCHEMA = _object(
    {"kind": {"const": KIND}, "parameters": _object(dict.fromkeys(PARAMETERS, _NUMBER))}
)
_MARKET = _object({**dict.fromkeys(_LEVELS, _NUMBER), "iceberg": _NUMBER})
_INTERVAL = _object(
    {
        "lower": _NUMBER,
        "upper": {"anyOf": [_NUMBER, {"type": "null"}]},
        "baseline": _DECISION,
        "policy": _DECISION,
        "draw_share": _NUMBER,
    }
)
_COMPARISON = _object(
    {
        **{"delta_" + key: _NUMBER for key in _CHANGES},
        "welfare_gain": _NUMBER,
        "intervals": {"type": "array", "minItems": 1, "maxItems": 5, "items": _INTERVAL},
    }
)
CANDIDATE_SCHEMA = _object({"baseline": _MARKET, "policy": _MARKET, "comparison": _COMPARISON})


@dataclass(frozen=True, slots=True)
class Economy:
    labor: Fraction
    partners: Fraction
    sigma: Fraction
    shape: Fraction
    minimum: Fraction
    fixed_labor: Fraction
    export_labor: Fraction
    entry_labor: Fraction
    exit_rate: Fraction
    baseline_iceberg: Fraction
    iceberg: Fraction

    def __post_init__(self):
        for key in PARAMETERS:
            path = f"model.parameters.{key}"
            value = rational(getattr(self, key), path)
            if key == "sigma":
                valid, domain = value > 1, "greater than one"
            elif key == "shape":
                valid, domain = value > self.sigma - 1, "above sigma - 1 for finite CES moments"
            elif key == "partners":
                valid, domain = value >= 1 and value.denominator == 1, "a positive integer"
            elif key == "exit_rate":
                valid, domain = 0 < value <= 1, "in (0, 1]"
            elif key == "export_labor":
                valid, domain = value >= 0, "nonnegative"
            elif key in _CASES.values():
                valid, domain = value >= 1, "at least one"
            else:
                valid, domain = value > 0, "strictly positive"
            if not valid:
                raise SpecError("invalid_parameter", path, f"Use a value {domain}.")
            object.__setattr__(self, key, value)

    def to_dict(self):
        return {"kind": KIND, "parameters": {k: str(getattr(self, k)) for k in PARAMETERS}}


def parse(spec: dict) -> Economy:
    fields(spec, "model", ("kind", "parameters"))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    return Economy(**fields(spec["parameters"], "model.parameters", PARAMETERS))


_PRICING = "Melitz (2003), pp. 1699 and 1708, (2)–(5), (15)"
_CUTOFF = "Melitz (2003), pp. 1709–1711, (16), (19), with a Pareto lower bound"
_ENTRY = "Melitz (2003), pp. 1711–1712, (18)–(21) and FE"
_CES = "Melitz (2003), pp. 1710–1711, §6.2 and (17)"
_PARETO = "EconSpec Pareto specialization of Melitz (2003), (8)–(9)"
_GATE = "Melitz (2003), p. 1721, (D.2), with h(phi) = -1/phi"
_LABOR = "Melitz (2003), pp. 1699, 1708–1709 and 1712, labor and stationarity"


def compile_problem(m: Economy) -> dict:
    """Record both cutoffs as complementarity conditions, including the corners."""
    rows = []

    def row(key, expression, names, source, closure=True):
        rows.append(
            {
                "id": key,
                "expression": expression,
                "variables": names.split(),
                "source": source,
                "used_for_closure": closure,
            }
        )

    row("markup", "(sigma-1)*markup = sigma", "markup", _PRICING)
    row(
        "domestic_zero_profit",
        "0 <= d-minimum ⟂ rd(d)/sigma-f+n*max(rx(d)/sigma-fx,0) >= 0",
        "domestic_cutoff price_index markup",
        _CUTOFF,
    )
    row(
        "export_zero_profit",
        "0 <= x-d ⟂ rx(x)/sigma-fx >= 0",
        "export_cutoff domestic_cutoff price_index markup",
        _CUTOFF,
    )
    row("survival", "survival = I(0,d)", "survival domestic_cutoff", _PARETO)
    row(
        "export_share",
        "survival*export_share = I(0,x)",
        "survival export_share export_cutoff",
        _PARETO,
    )
    row(
        "domestic_productivity",
        "domestic_productivity^s = I(s,d)/I(0,d)",
        "domestic_productivity domestic_cutoff",
        _PARETO,
    )
    row(
        "export_productivity",
        "export_productivity^s = I(s,x)/I(0,x)",
        "export_productivity export_cutoff",
        _PARETO,
    )
    row(
        "mean_profit",
        "mean_profit = E[rd(phi)/sigma-f+n*max(rx(phi)/sigma-fx,0) | phi>=d]",
        "mean_profit domestic_cutoff price_index markup",
        _ENTRY,
    )
    row(
        "free_entry", "survival*mean_profit = exit_rate*entry_labor", "survival mean_profit", _ENTRY
    )
    row("stationarity", "survival*entrants = exit_rate*firms", "survival entrants firms", _LABOR)
    row("exporters", "exporters = firms*export_share", "exporters firms export_share", _CUTOFF)
    row("varieties", "varieties = firms+n*exporters", "varieties firms exporters", _CES)
    row(
        "domestic_sales",
        "domestic_revenue = firms*rd(domestic_productivity)",
        "domestic_revenue firms domestic_productivity price_index markup",
        _PRICING,
    )
    row(
        "foreign_sales",
        "export_revenue = n*exporters*rx(export_productivity)",
        "export_revenue exporters export_productivity price_index markup",
        _PRICING,
    )
    row(
        "goods",
        "domestic_revenue+export_revenue = labor",
        "domestic_revenue export_revenue",
        _ENTRY,
    )
    row(
        "variable_labor",
        "markup*variable_labor = domestic_revenue+export_revenue",
        "markup variable_labor domestic_revenue export_revenue",
        _LABOR,
    )
    row("overhead", "overhead_labor = firms*f", "overhead_labor firms", _LABOR)
    row("export_cost", "export_labor_used = n*exporters*fx", "export_labor_used exporters", _LABOR)
    row(
        "entry_cost", "entry_labor_used = entrants*entry_labor", "entry_labor_used entrants", _LABOR
    )
    row(
        "industry_productivity",
        "industry_productivity = J(s)/J(s-1)",
        "industry_productivity domestic_cutoff export_cutoff",
        _GATE,
    )
    row(
        "delivered_productivity",
        "varieties*delivered_productivity^s = firms*J(s)/I(0,d)",
        "delivered_productivity varieties firms domestic_cutoff export_cutoff",
        _CES,
    )
    row("welfare", "price_index*welfare = 1", "price_index welfare", _CES)
    row(
        "index",
        "price_index^(-s) = varieties*(delivered_productivity/markup)^s",
        "price_index varieties delivered_productivity markup",
        _CES,
        False,
    )
    row(
        "investment",
        "firms*mean_profit = entry_labor_used",
        "firms mean_profit entry_labor_used",
        _ENTRY,
        False,
    )
    row(
        "entry_integral",
        "labor*(price_index/markup)^s*J(s)/sigma-f*I(0,d)-n*fx*I(0,x) = exit_rate*entry_labor",
        "price_index markup domestic_cutoff export_cutoff",
        _ENTRY,
        False,
    )
    row(
        "resources",
        "variable_labor+overhead_labor+export_labor_used+entry_labor_used = labor",
        "variable_labor overhead_labor export_labor_used entry_labor_used",
        _LABOR,
        False,
    )
    return {
        "model": m.to_dict(),
        "reference": {
            "article": "Melitz (2003), Econometrica 71(6), 1695–1725",
            "url": "https://doi.org/10.1111/1468-0262.00467",
        },
        "numeraire": "wage = 1",
        "assumptions": [
            "Stationary symmetric countries. Each exporter serves every foreign destination.",
            "Entry labor is sunk before the draw. Productivity stays fixed until exogenous exit.",
            "Export labor is the per-period cost per destination, paid only when exporting.",
            "Pareto draws, identical CES preferences and no discounting beyond the exit hazard.",
        ],
        "cases": _CASES.copy(),
        "parameters": m.to_dict()["parameters"],
        "definitions": [
            "s = sigma-1, k = shape, n = partners, f = fixed_labor, fx = export_labor",
            "d = domestic_cutoff, x = export_cutoff, tau = the case's iceberg factor",
            "rd(phi) = labor*(price_index*phi/markup)^s, rx(phi) = rd(phi)/tau^s",
            "I(j,z) = integral from z to infinity of phi^j dG(phi) = k/(k-j)*(minimum/z)^k*z^j",
            "J(j) = I(j,d) + n/tau^s*I(j,x)",
        ],
        "variables": {
            k: "nonnegative" if k == "export_labor_used" else "positive" for k in _LEVELS
        },
        "equations": rows,
        "comparison": "Policy minus baseline. Intervals are left closed and weighted by ex ante draws.",
    }


def _decimal(value: Fraction):
    return Decimal(value.numerator) / Decimal(value.denominator)


def _range_error():
    return SpecError(
        "numeric_range", "model.parameters", "Cannot resolve Pareto moments, selection or prices."
    )


def _publish(value):
    result = float(value)
    if not math.isfinite(result) or (value and abs(result) < float_info.min):
        raise _range_error()
    return result


def _equal(x, y):
    # Absorb rounding of algebraic ties in Decimal powers, well below output precision.
    return abs(x - y) <= Decimal("1e-65") * max(abs(x), abs(y))


def _market(m: Economy, tau: Fraction) -> dict:
    """Use conditional Pareto means, allowing all draws to survive or all firms to export."""
    labor, n, sigma, k, minimum, f, fx, fe, hazard = map(
        _decimal,
        (
            m.labor,
            m.partners,
            m.sigma,
            m.shape,
            m.minimum,
            m.fixed_labor,
            m.export_labor,
            m.entry_labor,
            m.exit_rate,
        ),
    )
    s = sigma - 1
    b = _decimal(tau) ** (-s)
    markup = sigma / s
    H = k / (k - s)
    # A is rd(d)/sigma. Exports are profitable if rd(phi)/sigma >= threshold.
    threshold = fx / b
    if _equal(threshold, f):
        threshold = f
    A = f if threshold >= f else (f + n * fx) / (1 + n * b)
    px = (A / threshold) ** (k / s) if A < threshold else Decimal(1)
    survival = hazard * fe / ((H - 1) * (f + n * px * fx))
    if _equal(survival, 1):
        survival = Decimal(1)
    if survival > 1:
        # The lowest draw makes positive profit. Find A from the entry condition
        # with survival fixed at 1, instead of extrapolating the Pareto tail.
        survival = Decimal(1)
        joint = (hazard * fe + f + n * fx) / (H * (1 + n * b))
        if _equal(joint, threshold):
            A = threshold
        elif joint > threshold:
            A = joint
        else:
            low, high = f, min(threshold, (hazard * fe + f) / H)
            for _ in range(180):
                A = (low + high) / 2
                if H * A - f + n * fx * (H - 1) * (A / threshold) ** (k / s) < hazard * fe:
                    low = A
                else:
                    high = A
        px = (A / threshold) ** (k / s) if A < threshold else Decimal(1)
    d = minimum * survival ** (-1 / k)
    x = d * px ** (-1 / k)
    if (d > minimum and _publish(d) == _publish(minimum)) or (x > d and _publish(x) == _publish(d)):
        raise _range_error()
    rd = sigma * H * A
    rx = rd * b * (x / d) ** s
    firms = labor / (rd + n * px * rx)
    exporters = firms * px
    entrants = hazard * firms / survival
    varieties = firms + n * exporters
    domestic, foreign = firms * rd, n * exporters * rx
    avg = d * H ** (1 / s)
    avg_x = x * H ** (1 / s)
    # Sales-weighted harmonic productivity at the factory gate, Melitz (D.2).
    gate = (k - s + 1) / (k - s) * labor / (domestic / d + foreign / x)
    delivered = ((firms * avg**s + n * exporters * b * avg_x**s) / varieties) ** (1 / s)
    price = markup / d * (sigma * A / labor) ** (1 / s)
    numbers = {
        "markup": markup,
        "domestic_cutoff": d,
        "export_cutoff": x,
        "survival": survival,
        "export_share": px,
        "firms": firms,
        "exporters": exporters,
        "entrants": entrants,
        "varieties": varieties,
        "mean_profit": hazard * fe / survival,
        "domestic_revenue": domestic,
        "export_revenue": foreign,
        "variable_labor": labor / markup,
        "overhead_labor": firms * f,
        "export_labor_used": n * exporters * fx,
        "entry_labor_used": entrants * fe,
        "domestic_productivity": avg,
        "export_productivity": avg_x,
        "industry_productivity": gate,
        "delivered_productivity": delivered,
        "price_index": price,
        "welfare": 1 / price,
    }
    return {"iceberg": str(tau), **{key: _publish(v) for key, v in numbers.items()}}


def _comparison(m, base, policy):
    """Combine the published cutoffs so intervals cannot disagree with displayed levels."""
    if m.baseline_iceberg != m.iceberg and base["welfare"] == policy["welfare"]:
        # A finite cost change has a nonzero welfare effect whenever the Pareto
        # tail exports. Do not publish an accidental zero from binary rounding.
        raise _range_error()
    lower = _publish(m.minimum)
    bounds = {lower}
    for case in (base, policy):
        bounds.update((case["domestic_cutoff"], case["export_cutoff"]))

    def decision(value, case):
        if value < case["domestic_cutoff"]:
            return "exit"
        if value < case["export_cutoff"]:
            return "domestic_only"
        return "domestic_and_export"

    def probability(bound):
        if bound is None:
            return Decimal(0)
        if bound == lower:
            return Decimal(1)
        return (_decimal(m.minimum) / Decimal(str(bound))) ** _decimal(m.shape)

    intervals = []
    cuts = sorted(bounds)
    for a, b in zip(cuts, [*cuts[1:], None], strict=True):
        intervals.append(
            {
                "lower": a,
                "upper": b,
                "baseline": decision(a, base),
                "policy": decision(a, policy),
                "draw_share": _publish(probability(a) - probability(b)),
            }
        )
    return {
        **{
            "delta_" + k: _publish(Decimal(str(policy[k])) - Decimal(str(base[k])))
            for k in _CHANGES
        },
        "welfare_gain": _publish(
            Decimal(str(policy["welfare"])) / Decimal(str(base["welfare"])) - 1
        ),
        "intervals": intervals,
    }


def solve(m: Economy) -> dict:
    try:
        with localcontext(_CONTEXT):
            candidate = {key: _market(m, getattr(m, value)) for key, value in _CASES.items()}
            candidate["comparison"] = _comparison(m, candidate["baseline"], candidate["policy"])
        checks = verify(m, candidate)
        if not checks["valid"]:
            raise _range_error()
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc
    return {"status": "verified", "converged": True, "candidate": candidate, "checks": checks}


def verify(m: Economy, candidate: dict) -> dict:
    """Evaluate the two markets and transitions without solving any cutoff equation."""
    try:
        with localcontext(_CONTEXT):
            return _audit(m, candidate)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise SpecError(
            "numeric_range", "candidate", "Cannot evaluate demand and productivity moments."
        ) from exc


def _audit(m, candidate):
    fields(candidate, "candidate", (*_CASES, "comparison"))
    labor, n, sigma, k, minimum, f, fx, fe, hazard = map(
        _decimal,
        (
            m.labor,
            m.partners,
            m.sigma,
            m.shape,
            m.minimum,
            m.fixed_labor,
            m.export_labor,
            m.entry_labor,
            m.exit_rate,
        ),
    )
    s = sigma - 1
    errors, markets = {}, {}
    floor = Decimal(str(float(m.minimum)))

    def number(value, path):
        return _decimal(rational(value, "candidate." + path, digits=400))

    def boundary(value):
        # Accept both the exact rational lower bound and its published binary64
        # representation. Never merge a nearby interior cutoff by tolerance.
        return floor if value == minimum else value

    def check(key, left, right):
        scale = max(abs(left), abs(right))
        errors[key] = float((left - right) / scale) if scale else 0.0

    def moment(j, cutoff):
        # Unconditional integral of phi^j over [cutoff,infinity).
        z = minimum if cutoff == floor else cutoff
        return k / (k - j) * (minimum / z) ** k * z**j

    for name, parameter in _CASES.items():
        raw = fields(candidate[name], "candidate." + name, ("iceberg", *_LEVELS))
        tau = getattr(m, parameter)
        label = rational(raw["iceberg"], "candidate." + name + ".iceberg", digits=400)
        errors[name + ".iceberg"] = float(label != tau)
        a = {key: number(raw[key], f"{name}.{key}") for key in _LEVELS}
        for key in ("domestic_cutoff", "export_cutoff"):
            a[key] = boundary(a[key])
        markets[name] = a
        for key, value in a.items():
            if value < 0 or (not value and key != "export_labor_used"):
                raise SpecError(
                    "invalid_candidate", f"candidate.{name}.{key}", "Check the sign of this level."
                )

        def eq(key, left, right, name=name):
            check(name + "." + key, left, right)

        d, x = a["domestic_cutoff"], a["export_cutoff"]
        p, mu, mass = a["price_index"], a["markup"], a["firms"]
        errors[name + ".domain"] = float(
            d < floor or x < d or a["survival"] > 1 or a["export_share"] > 1
        )
        transport = _decimal(tau) ** s
        demand = labor * (p / mu) ** s
        # Determine which inequalities can bind by integrating entry payoffs
        # at the two switches. The ex ante payoff increases in demand. A tiny
        # but positive domestic-only interval must not be rounded to a corner.
        switch = fx * transport
        split = switch > f and not _equal(switch, f)
        start = f if split else (f + n * fx) / (1 + n / transport)
        first_export = minimum * (switch / f) ** (1 / s) if split else minimum
        at_floor = (
            start * (moment(s, floor) + n * moment(s, first_export) / transport) / minimum**s
            - f
            - n * fx * moment(0, first_export)
        )
        at_export = switch * (1 + n / transport) * k / (k - s) - f - n * fx
        target = hazard * fe
        all_survive = target > at_floor or _equal(target, at_floor)
        all_export = not split or target > at_export or _equal(target, at_export)
        errors[name + ".selection"] = float(
            (d == floor) != all_survive
            or (a["survival"] == 1) != all_survive
            or (x == d) != all_export
            or (a["export_share"] == 1) != all_export
        )
        # At the lower end of support, positive profit is possible. If every
        # firm exports, the marginal producer maximizes joint operating profit.
        domestic = demand * d**s / sigma
        joint = domestic + n * max(0, domestic / transport - fx)
        foreign = demand * x**s / (sigma * transport)
        eq("domestic_zero_profit", min(joint, f) if d == floor else joint, f)
        eq("export_zero_profit", min(foreign, fx) if x == d else foreign, fx)
        eq("markup", s * mu, sigma)
        sd, sx = moment(0, d), moment(0, x)
        md, mx = moment(s, d), moment(s, x)
        combined = md + n * mx / transport
        eq("survival", a["survival"], sd)
        eq("export_share", a["export_share"] * sd, sx)
        eq("domestic_productivity", a["domestic_productivity"], (md / sd) ** (1 / s))
        eq("export_productivity", a["export_productivity"], (mx / sx) ** (1 / s))
        eq(
            "industry_productivity",
            a["industry_productivity"] * (moment(s - 1, d) + n * moment(s - 1, x) / transport),
            combined,
        )
        eq(
            "delivered_productivity",
            a["delivered_productivity"],
            (mass * combined / (sd * a["varieties"])) ** (1 / s),
        )
        eq("index", (mu / p) ** s, a["varieties"] * a["delivered_productivity"] ** s)
        # Expected profit before selection integrates the zero payoff of failed entrants.
        ex_ante = demand * combined / sigma - f * sd - n * fx * sx
        eq("entry_integral", ex_ante, hazard * fe)
        eq("free_entry", a["survival"] * a["mean_profit"], hazard * fe)
        eq("mean_profit", sd * a["mean_profit"], ex_ante)
        eq("stationarity", sd * a["entrants"], hazard * mass)
        eq("exporters", a["exporters"] * sd, sx * mass)
        eq("varieties", a["varieties"], mass + n * a["exporters"])
        eq("domestic_sales", a["domestic_revenue"], demand * mass * md / sd)
        eq("foreign_sales", a["export_revenue"], demand * mass * n * mx / (transport * sd))
        eq("goods", a["domestic_revenue"] + a["export_revenue"], labor)
        # Use physical production including the melted export units.
        eq(
            "variable_labor",
            a["variable_labor"],
            labor / p * (p / mu) ** sigma * mass * combined / sd,
        )
        eq("overhead", a["overhead_labor"], mass * f)
        eq("export_cost", a["export_labor_used"], n * a["exporters"] * fx)
        eq("entry_cost", a["entry_labor_used"], fe * a["entrants"])
        eq("investment", mass * a["mean_profit"], a["entry_labor_used"])
        eq(
            "resources",
            a["variable_labor"]
            + a["overhead_labor"]
            + a["export_labor_used"]
            + a["entry_labor_used"],
            labor,
        )
        eq("welfare", a["welfare"] * p, 1)

    comp = fields(candidate["comparison"], "candidate.comparison", tuple(_COMPARISON["required"]))
    base, policy = markets["baseline"], markets["policy"]
    for key in _CHANGES:
        path = "comparison.delta_" + key
        check(path, number(comp["delta_" + key], path), policy[key] - base[key])
    gain = number(comp["welfare_gain"], "comparison.welfare_gain")
    check("comparison.welfare_gain", gain * base["welfare"], policy["welfare"] - base["welfare"])

    rows = comp["intervals"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 5:
        raise SpecError(
            "invalid_length", "candidate.comparison.intervals", "Provide 1 to 5 intervals."
        )
    missing = {floor}
    for market in markets.values():
        missing.update((market["domestic_cutoff"], market["export_cutoff"]))
    left = floor
    probability = Decimal(0)
    for index, row in enumerate(rows):
        path = f"comparison.intervals[{index}]"
        fields(row, "candidate." + path, tuple(_INTERVAL["required"]))
        lo = boundary(number(row["lower"], path + ".lower"))
        hi = None if row["upper"] is None else boundary(number(row["upper"], path + ".upper"))
        share = number(row["draw_share"], path + ".draw_share")
        if lo <= 0 or (hi is not None and hi <= 0):
            raise SpecError("invalid_candidate", "candidate." + path, "Expected positive bounds.")
        errors[path + ".partition"] = float(
            lo != left
            or lo not in missing
            or (hi is not None and hi <= lo)
            or (hi is None) != (index == len(rows) - 1)
            or not 0 < share <= 1
        )
        left = hi
        missing.discard(lo)
        for name, market in markets.items():
            expected = "domestic_and_export"
            if hi is not None and hi <= market["domestic_cutoff"]:
                expected = "exit"
            elif hi is not None and hi <= market["export_cutoff"]:
                expected = "domestic_only"
            errors[path + "." + name] = float(row[name] != expected)
        check(path + ".draw_share", share, moment(0, lo) - (moment(0, hi) if hi else 0))
        probability += share
    errors["comparison.coverage"] = float(bool(missing))
    check("comparison.probability", probability, 1)
    worst = max(map(abs, errors.values()))
    return {
        "valid": worst <= TOLERANCE,
        "residual": worst,
        "tolerance": TOLERANCE,
        "residuals": errors,
    }
