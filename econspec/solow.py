"""Two exogenous saving rules with replacement investment and positive steady states."""

import itertools
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from math import isfinite

from .data_compute import number
from .model import NUMBER_PATTERN, SpecError, fields, rational

KIND = "growth.solow"
TOL = 1e-9
RATES = {"baseline": "baseline_saving_rate", "policy": "saving_rate"}
INPUTS = (
    "productivity",
    "alpha",
    "depreciation",
    "population_growth",
    "efficiency_growth",
    *RATES.values(),
)
EQUATIONS = {
    "production": "y = productivity * k**alpha",
    "saving": "i = s * y",
    "consumption": "c + i = y",
    "replacement": "J = (D - 1 + depreciation) * k",
    "transition": "D * next_k = (1-depreciation) * k + i",
    "growth": "growth * k = next_k - k   (k > 0)",
    "steady": "i = J   (k > 0)",
    "golden": "alpha * productivity * k_golden**(alpha-1) = D - 1 + depreciation",
    "dilution": "D = (1+population_growth) * (1+efficiency_growth)",
}
STEADY = ("k_star", "y_star", "i_star", "c_star", "k_golden")
FLOW = ("investment", "consumption", "next_capital", "growth")
_NUM = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_LIMIT = 201


def _obj(props, options=()):
    return {
        "type": "object",
        "properties": props,
        "required": [k for k in props if k not in options],
        "additionalProperties": False,
    }


def _array(value):
    return {"type": "array", "minItems": 1, "maxItems": _LIMIT, "items": value}


MODEL_SCHEMA = _obj(
    {
        "kind": {"const": KIND},
        "parameters": _obj(dict.fromkeys(INPUTS, _NUM)),
        "capital": _array(_NUM),
        "sources": _obj(
            {
                key: {"type": "string", "minLength": 1, "maxLength": 500}
                for key in (*INPUTS, *EQUATIONS)
            }
        ),
    },
    ("sources",),
)
_FLOW_SCHEMA = _obj(
    {**dict.fromkeys(FLOW[:-1], _NUM), "growth": {"anyOf": [_NUM, {"type": "null"}]}}
)
CANDIDATE_SCHEMA = _obj(
    {
        "steady": _obj(dict.fromkeys(RATES, _obj(dict.fromkeys(STEADY, _NUM)))),
        "comparison": _obj(dict.fromkeys(STEADY, _NUM)),
        "rows": _array(
            _obj(
                {
                    **dict.fromkeys(("capital", "output", "replacement", "sustainable"), _NUM),
                    **dict.fromkeys(RATES, _FLOW_SCHEMA),
                }
            )
        ),
    }
)


@dataclass(frozen=True)
class Economy:
    p: dict
    capital: tuple
    sources: dict

    def to_dict(self):
        return {
            "kind": KIND,
            "parameters": {k: str(v) for k, v in self.p.items()},
            "capital": list(map(str, self.capital)),
            **({"sources": self.sources.copy()} if self.sources else {}),
        }


def parse(raw):
    fields(raw, "model", ("kind", "parameters", "capital"), ("sources",))
    if raw["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    params = fields(raw["parameters"], "model.parameters", INPUTS)
    p = {k: rational(params[k], "model.parameters." + k) for k in INPUTS}
    if not (
        p["productivity"] > 0
        and 0 < p["alpha"] < 1
        and 0 < p["depreciation"] <= 1
        and all(0 < p[k] <= 1 for k in RATES.values())
        and min(p["population_growth"], p["efficiency_growth"]) >= 0
    ):
        raise SpecError(
            "domain_violation",
            "model.parameters",
            "Use positive productivity, alpha in (0,1), depreciation and saving rates in (0,1], nonnegative growth.",
        )
    grid = raw["capital"]
    if not isinstance(grid, list) or not 1 <= len(grid) <= _LIMIT:
        raise SpecError("invalid_grid", "model.capital", f"Use 1 to {_LIMIT} capital values.")
    capital = tuple(rational(x, f"model.capital[{i}]") for i, x in enumerate(grid))
    if min(capital) < 0 or any(a >= b for a, b in itertools.pairwise(capital)):
        raise SpecError(
            "invalid_grid", "model.capital", "Capital must be nonnegative and strictly increasing."
        )
    sources = {}
    if "sources" in raw:
        sources = fields(raw["sources"], "model.sources", (*INPUTS, *EQUATIONS))
        for k, text in sources.items():
            if not isinstance(text, str) or not text.strip() or len(text) > 500:
                raise SpecError("invalid_source", "model.sources." + k, "Provide a concise source.")
    return Economy(p, capital, sources.copy())


def compile_problem(m):
    return {
        "kind": KIND,
        "model": m.to_dict(),
        "equations": [
            {
                "id": k,
                "expression": v,
                "field": "model.parameters",
                "source": m.sources.get(k, "Solow accumulation in efficiency units"),
            }
            for k, v in EQUATIONS.items()
        ],
        "scope": "Savings are imposed. The positive fixed point is reported separately from the absorbing origin.",
    }


def _dec(q):
    return Decimal(q.numerator) / Decimal(q.denominator)


def _publish(x):
    y = float(x)
    if not isfinite(y) or (not y and x):
        raise ArithmeticError("Not representable.")
    return y


def _allocate(m):
    p = {k: _dec(v) for k, v in m.p.items()}
    A, a, d = p["productivity"], p["alpha"], p["depreciation"]
    D = (1 + p["population_growth"]) * (1 + p["efficiency_growth"])
    r = D - 1 + d
    golden = (a * A / r) ** (1 / (1 - a))
    ss = {}
    for name, key in RATES.items():
        k = (p[key] * A / r) ** (1 / (1 - a))
        y = A * k**a
        ss[name] = dict(zip(STEADY, (k, y, p[key] * y, (1 - p[key]) * y, golden), strict=True))
    rows = []
    for stock in m.capital:
        k = _dec(stock)
        y = A * k**a if k else Decimal(0)
        row = {
            key: _publish(value)
            for key, value in {
                "capital": k,
                "output": y,
                "replacement": r * k,
                "sustainable": y - r * k,
            }.items()
        }
        for name, key in RATES.items():
            i = p[key] * y
            nxt = ((1 - d) * k + i) / D
            row[name] = {
                "investment": _publish(i),
                "consumption": _publish(y - i),
                "next_capital": _publish(nxt),
                "growth": _publish((i - r * k) / (D * k)) if k else None,
            }
        rows.append(row)
    return {
        "rows": rows,
        "steady": {s: {k: _publish(v) for k, v in z.items()} for s, z in ss.items()},
        "comparison": {k: _publish(ss["policy"][k] - ss["baseline"][k]) for k in STEADY},
    }


def solve(m):
    try:
        with localcontext(Context(prec=64)):
            candidate = _allocate(m)
        checks = verify(m, candidate)
    except (ArithmeticError, ValueError) as err:
        raise SpecError(
            "numeric_range",
            "model.parameters",
            "Cannot publish the positive steady states at this scale.",
        ) from err
    if not checks["valid"]:
        raise SpecError(
            "numeric_range", "model.parameters", "The published path fails its independent audit."
        )
    return {"status": "verified", "converged": True, "candidate": candidate, "checks": checks}


def verify(m, candidate):
    """Read only the published quantities. Test the level equations and fixed points."""
    fields(candidate, "candidate", ("steady", "comparison", "rows"))
    rows = candidate["rows"]
    if not isinstance(rows, list) or len(rows) != len(m.capital):
        raise SpecError("invalid_grid", "candidate.rows", "Give one row per capital level.")
    fields(candidate["steady"], "candidate.steady", tuple(RATES))
    fields(candidate["comparison"], "candidate.comparison", STEADY)
    errors = {}

    def power(k):
        # Recompute the production technology at the published binary64
        # stock. Use a separate decimal context to avoid platform pow drift.
        with localcontext(Context(prec=48)):
            return float(Decimal.from_float(k) ** _dec(m.p["alpha"])) if k else 0.0

    def compare(key, x, y, *scales):
        delta = abs(x - y) / max(abs(x), abs(y), *map(abs, scales), 1e-300)
        if not isfinite(delta):
            raise ArithmeticError
        errors[key] = delta

    p = {k: float(v) for k, v in m.p.items()}
    A, a, d = p["productivity"], p["alpha"], p["depreciation"]
    # Expand the dilution factor directly to retain small rates.
    n, g = p["population_growth"], p["efficiency_growth"]
    replacement = n + g + n * g + d
    try:
        for i, (x, row) in enumerate(zip(m.capital, rows, strict=True)):
            at = f"candidate.rows[{i}]"
            keys = ("capital", "output", "replacement", "sustainable")
            fields(row, at, (*keys, *RATES))
            k, y, J, c = (number(row[key], at + "." + key) for key in keys)
            if k != float(x) or k < 0:
                return {"valid": False, "reason": "capital", "path": at}
            compare(at + ".output", y, A * power(k))
            compare(at + ".replacement", J, replacement * k)
            compare(at + ".sustainable", c + J, y, J, c)
            for s, key in RATES.items():
                base = at + "." + s
                z = fields(row[s], base, FLOW)
                inv, cons, nxt = (number(z[f], base + "." + f) for f in FLOW[:-1])
                compare(base + ".investment", inv, p[key] * y)
                compare(base + ".consumption", cons + inv, y)
                compare(base + ".transition", nxt * (1 + n) * (1 + g) + d * k, k + inv)
                if k:
                    rate = number(z["growth"], base + ".growth")
                    compare(base + ".growth", k * rate, nxt - k, k, nxt)
                elif z["growth"] is not None:
                    return {"valid": False, "reason": "undefined_growth", "path": base}
        steady = {}
        for s, key in RATES.items():
            at = "candidate.steady." + s
            raw = fields(candidate["steady"][s], at, STEADY)
            z = steady[s] = {f: number(raw[f], at + "." + f) for f in STEADY}
            k, y, i, c, h = (z[f] for f in STEADY)
            if min(k, y, i, h) <= 0 or c < 0:
                return {"valid": False, "reason": "positive_branch", "path": at}
            compare(at + ".production", y, A * power(k))
            compare(at + ".saving", i, p[key] * y)
            compare(at + ".steady", i, replacement * k)
            compare(at + ".consumption", c + i, y)
            compare(at + ".golden", a * A * power(h), replacement * h)
        for k in STEADY:
            key = "candidate.comparison." + k
            base, other = steady["baseline"][k], steady["policy"][k]
            compare(key, number(candidate["comparison"][k], key), other - base, base, other)
    except ArithmeticError:
        return {"valid": False, "reason": "numeric_range"}
    peak = max(errors.values())
    return {
        "valid": peak <= TOL,
        "residual": peak,
        "tolerance": TOL,
        "conditions": len(errors),
        "worst": max(errors, key=errors.get),
    }
