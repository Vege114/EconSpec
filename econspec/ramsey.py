"""Finite-horizon, deterministic Ramsey saving with an explicit terminal preference.

Solve the full boundary-value problem in log quantities. A separate decimal
audit evaluates the original equations in levels without running Newton.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from decimal import Context, Decimal, DivisionByZero, InvalidOperation, Overflow, localcontext
from fractions import Fraction
from sys import float_info

from .data_compute import number
from .model import NUMBER_PATTERN, SpecError, fields, rational

KIND = "growth.ramsey"
MAX_PERIODS = 512
MAX_ITERATIONS = 80
TOLERANCE = 1e-9
_STOP = 2e-13
_MAX_LOG = math.log(float_info.max)
_MIN_LOG = math.log(float_info.min)
_AUDIT = Context(prec=72, traps=[DivisionByZero, InvalidOperation, Overflow])
_PARAMETERS = ("alpha", "beta", "delta", "sigma", "initial_capital", "bequest_weight")
_PATHS = ("productivity", "baseline_productivity")
_SERIES = (
    "capital",
    "consumption",
    "output",
    "investment",
    "saving_rate",
    "wage",
    "rental",
    "gross_return",
)
_POSITIVE = ("consumption", "output", "wage", "rental", "gross_return")
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}


def _object(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _array(extra=0):
    return {
        "type": "array",
        "items": _NUMBER,
        "minItems": 1 + extra,
        "maxItems": MAX_PERIODS + extra,
    }


MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "parameters": _object(dict.fromkeys(_PARAMETERS, _NUMBER)),
        "productivity": {**_array(), "description": "Known at t=0. One positive level per date."},
        "baseline_productivity": {**_array(), "description": "Reference path of the same length."},
    }
)
CANDIDATE_SCHEMA = _object(
    {
        **{key: _array(int(key == "capital")) for key in _SERIES},
        "W": _NUMBER,
    }
)


def _range_error(path="model"):
    return SpecError(
        "numeric_range",
        path,
        "The time path cannot be evaluated reliably. Rescale levels or shorten the horizon.",
    )


def _parameter(original, name, path):
    x = rational(original, path, digits=400)
    if name == "beta":
        valid, note = 0 < x < 1, "(0, 1)"
    elif name == "alpha":
        valid, note = Fraction(1, 100) <= x <= Fraction(99, 100), "[0.01, 0.99]"
    elif name == "delta":
        valid, note = 0 <= x <= 1, "[0, 1]"
    elif name == "sigma":
        valid, note = Fraction(1, 10) <= x <= 10, "[0.1, 10]"
    elif name == "bequest_weight":
        valid, note = 0 <= x <= 10**6, "[0, 1e6]"
    else:
        valid, note = Fraction(1, 10**6) <= x <= 10**6, "[1e-6, 1e6]"
    if not valid:
        raise SpecError("invalid_parameter", path, f"Use a value in {note}.")
    value = number(x, path)
    if (x != 1 and value == 1) or (name == "delta" and x and 1 - value == 1):
        raise SpecError("precision_loss", path, "This value would erase a parameter distinction.")
    # Rounding either of these before subtracting it from one can alter
    # the user cost of capital or the surviving stock by an order of magnitude.
    return x if name in ("beta", "delta") else value


def _export_parameter(value):
    if isinstance(value, Fraction):
        rounded = float(value)
        return rounded if Fraction(str(rounded)) == value else str(value)
    return value


def _log_fraction(q: Fraction):
    if not q:
        return -math.inf
    # Near unity retain the exact complement. Close to zero take the log
    # of the small level itself, never its rounded complement.
    return math.log1p(-float(1 - q)) if q > Fraction(1, 2) else math.log(float(q))


def _decimal(q: Fraction):
    return Decimal(q.numerator) / q.denominator


@dataclass(frozen=True, slots=True)
class Economy:
    alpha: float
    beta: Fraction
    delta: Fraction
    sigma: float
    initial_capital: float
    bequest_weight: float
    productivity: tuple[float, ...]
    baseline_productivity: tuple[float, ...]

    def __post_init__(self):
        for key in _PARAMETERS:
            value = _parameter(getattr(self, key), key, "model.parameters." + key)
            object.__setattr__(self, key, value)
        for key in _PATHS:
            path = getattr(self, key)
            if not isinstance(path, (list, tuple)) or not 1 <= len(path) <= MAX_PERIODS:
                raise SpecError(
                    "invalid_horizon", "model." + key, f"Supply 1–{MAX_PERIODS} periods."
                )
        if len(self.productivity) != len(self.baseline_productivity):
            raise SpecError(
                "invalid_horizon", "model.baseline_productivity", "Match the productivity horizon."
            )
        paths = []
        for key in _PATHS:
            paths.append(
                tuple(
                    _parameter(x, key, f"model.{key}[{i}]")
                    for i, x in enumerate(getattr(self, key))
                )
            )
        for i, (a, b) in enumerate(zip(*paths, strict=True)):
            if a == b and rational(
                self.productivity[i], "model.productivity", digits=400
            ) != rational(self.baseline_productivity[i], "model.baseline_productivity", digits=400):
                raise SpecError(
                    "precision_loss", f"model.productivity[{i}]", "This shock rounds to zero."
                )
        for key, path in zip(_PATHS, paths, strict=True):
            object.__setattr__(self, key, path)
        last = self.periods if self.bequest_weight else self.periods - 1
        if last * _log_fraction(self.beta) < _MIN_LOG:
            raise _range_error("model.parameters.beta")
        if (
            self.bequest_weight
            and last * _log_fraction(self.beta) + math.log(self.bequest_weight) < _MIN_LOG
        ):
            raise _range_error("model.parameters.bequest_weight")

    @property
    def periods(self):
        return len(self.productivity)

    def to_dict(self):
        return {
            "kind": KIND,
            "parameters": {k: _export_parameter(getattr(self, k)) for k in _PARAMETERS},
            **{key: list(getattr(self, key)) for key in _PATHS},
        }


def parse(spec: dict) -> Economy:
    fields(spec, "model", ("kind", "parameters", *_PATHS))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    args = fields(spec["parameters"], "model.parameters", _PARAMETERS)
    for key in _PATHS:
        if not isinstance(spec[key], list):
            raise SpecError(
                "invalid_horizon", "model." + key, "Supply an array of productivity levels."
            )
    return Economy(**args, **{key: spec[key] for key in _PATHS})


_PREFERENCES = "Representative household with CRRA preferences and discounting"
_TECHNOLOGY = "Competitive Cobb–Douglas production with one unit of labor"
_TERMINAL = "EconSpec finite horizon, reversible investment and terminal preference"
_REFERENCE = "https://python.quantecon.org/cass_koopmans_1.html"


def compile_problem(m: Economy) -> dict:
    """Date ranges are inclusive. Each indexed row expands into one equation per date."""
    T = m.periods
    terminal = (
        "capital[T]^sigma = beta*bequest_weight*consumption[T-1]^sigma"
        if m.bequest_weight
        else "capital[T] = 0"
    )
    rows = [
        ("initial", "capital[0] = initial_capital", "Predetermined capital", 0, 0),
        ("production", "output[t] = productivity[t]*capital[t]^alpha", _TECHNOLOGY, 0, T - 1),
        ("labor_price", "wage[t] = (1-alpha)*output[t]", _TECHNOLOGY, 0, T - 1),
        ("capital_price", "rental[t]*capital[t] = alpha*output[t]", _TECHNOLOGY, 0, T - 1),
        ("return", "gross_return[t] = 1-delta+rental[t]", _TECHNOLOGY, 0, T - 1),
        ("goods", "consumption[t] + investment[t] = output[t]", _TERMINAL, 0, T - 1),
        (
            "accumulation",
            "capital[t+1] = (1-delta)*capital[t] + investment[t]",
            _TERMINAL,
            0,
            T - 1,
        ),
        ("saving", "saving_rate[t]*output[t] = investment[t]", "Gross investment share", 0, T - 1),
        (
            "euler",
            "(consumption[t+1]/consumption[t])^sigma = beta*gross_return[t+1]",
            _PREFERENCES,
            0,
            T - 2,
        ),
        ("terminal", terminal, _TERMINAL, T, T),
        (
            "welfare",
            "W = sum(t=0..T-1, beta^t*u(consumption[t]))"
            + (" + beta^T*bequest_weight*u(capital[T])" if m.bequest_weight else ""),
            _PREFERENCES,
            0,
            0,
        ),
        ("factor_income", "output[t] = wage[t] + rental[t]*capital[t]", _TECHNOLOGY, 0, T - 1),
        (
            "budget",
            "consumption[t] + capital[t+1] = wage[t] + gross_return[t]*capital[t]",
            _PREFERENCES,
            0,
            T - 1,
        ),
    ]
    redundant = {"budget", "factor_income"}
    equations = [
        {
            "id": key,
            "expression": text,
            "source": source,
            "first": start,
            "last": end,
            "count": end - start + 1,
            "used_for_closure": key not in redundant,
        }
        for key, text, source, start, end in rows
        if start <= end
    ]
    return {
        "kind": KIND,
        "model": m.to_dict(),
        "periods": T,
        "numeraire": "current consumption good",
        "reference": {"title": "Cass–Koopmans planning problem, QuantEcon", "url": _REFERENCE},
        "assumptions": [
            "Two separate perfect-foresight paths, each known at date zero, with identical preferences and initial capital.",
            "Labor is fixed at one. Installed capital can be converted back into the consumption good.",
            "No borrowing or aggregate uncertainty. Positive consumption and positive productive capital.",
        ],
        "objective": "Maximize W over consumption and next-period capital given the resource constraints.",
        "preferences": "u(z)=log(z) if sigma=1, otherwise (z^(1-sigma)-1)/(1-sigma).",
        "terminal": terminal,
        "variables": {**{k: T + int(k == "capital") for k in _SERIES}, "W": 1},
        "equations": equations,
        "scope": "Terminal utility determines the endpoint. A separate stationary reference assumes permanent final productivity.",
    }


def _logadd(x, y):
    return max(x, y) + math.log1p(math.exp(-abs(x - y)))


def _terminal_ratio(m):
    if not m.bequest_weight:
        return -math.inf
    return (_log_fraction(m.beta) + math.log(m.bequest_weight)) / m.sigma


def _system(m, x, y, *, jacobian):
    """Residuals and local log derivatives. The last-period split is exact."""
    log_alpha = math.log(m.alpha)
    log_beta = _log_fraction(m.beta)
    log_keep = _log_fraction(1 - m.delta)
    log_split = _logadd(0, _terminal_ratio(m))
    e = [0.0] * m.periods
    a, b, g, d = [], [], [], []
    norm = 0.0
    for t, A in enumerate(m.productivity):
        q = math.log(A) + m.alpha * x[t]
        f = _logadd(q, log_keep + x[t])
        mp = log_alpha + q - x[t]
        r = _logadd(log_keep, mp)
        final = t == m.periods - 1
        use = y[t] + log_split if final else _logadd(y[t], x[t + 1])
        h = use - f
        if t:
            e[t] = m.sigma * (y[t] - y[t - 1]) - log_beta - r
        norm = max(norm, abs(h), abs(e[t]))
        if jacobian:
            ratio = 1.0 if final else math.exp(use - y[t])
            a.append(math.exp(x[t] + r - f) * ratio)
            b.append(0.0 if final else math.exp(x[t + 1] - y[t]))
            g.append(h * ratio)
            d.append((1 - m.alpha) * math.exp(mp - r) / m.sigma)
    return norm, (a, b, g, d, e)


def _direction(m, a, b, g, d, e):
    """Eliminate log consumption, then solve the tridiagonal capital system.

    dy[t] = a[t] dx[t] - b[t] dx[t+1] - g[t]. Each pivot is a[t]
    plus a positive excess. Carry the excess separately to avoid cancellation.
    """
    T = m.periods
    pivots = [0.0] * T
    rhs = [0.0] * T
    excess = 0.0
    for i in range(1, T):
        reduction = 0.0 if i == 1 else a[i - 1] / pivots[i - 1]
        weight = 1.0 if i == 1 else excess / pivots[i - 1]
        excess = d[i] + b[i - 1] * weight
        pivots[i] = a[i] + excess
        rhs[i] = math.fsum((g[i], -g[i - 1], -e[i] / m.sigma, reduction * rhs[i - 1]))
    dx = [0.0] * (T + 1)
    for i in range(T - 1, 0, -1):
        dx[i] = (rhs[i] + b[i] * dx[i + 1]) / pivots[i]
    dy = [math.fsum((a[i] * dx[i], -b[i] * dx[i + 1], -g[i])) for i in range(T)]
    return dx[:-1], dy


def _newton(m):
    """Damped Newton on all dates. Never propagate one rounded initial guess forward."""
    x = [math.log(m.initial_capital)]
    y = []
    keep = _log_fraction(1 - m.delta)
    initial_fraction = min(0.95, max(0.1, m.alpha * m.beta))
    for t, A in enumerate(m.productivity):
        f = _logadd(math.log(A) + m.alpha * x[t], keep + x[t])
        if t == m.periods - 1:
            y.append(f - _logadd(0, _terminal_ratio(m)))
        else:
            y.append(f + math.log1p(-initial_fraction))
            x.append(f + math.log(initial_fraction))
    for iteration in range(MAX_ITERATIONS + 1):
        norm, coefficients = _system(m, x, y, jacobian=True)
        if norm <= _STOP:
            return (
                x,
                y,
                {"method": "log_path_newton", "iterations": iteration, "log_residual": norm},
            )
        if iteration == MAX_ITERATIONS:
            break
        dx, dy = _direction(m, *coefficients)
        step = 1.0
        for _ in range(24):
            trial_x = [u + step * v for u, v in zip(x, dx, strict=True)]
            trial_y = [u + step * v for u, v in zip(y, dy, strict=True)]
            if all(abs(z) < _MAX_LOG for z in (*trial_x, *trial_y)):
                new_norm, _ = _system(m, trial_x, trial_y, jacobian=False)
                if new_norm < norm * (1 - 1e-4 * step):
                    x, y = trial_x, trial_y
                    break
            step /= 2
        else:
            break
    raise SpecError("no_convergence", "model", "The full-path Newton residual did not converge.")


def _level(log_value):
    if not _MIN_LOG <= log_value <= _MAX_LOG:
        raise _range_error()
    return math.exp(log_value)


def _discounted(m, z):
    power = 1 - m.sigma
    beta = float(m.beta)

    def utility(value):
        log = math.log(value)
        return math.expm1(power * log) / power if power else log

    for t, c in enumerate(z["consumption"]):
        yield beta**t * utility(c)
    if m.bequest_weight:
        yield beta**m.periods * m.bequest_weight * utility(z["capital"][-1])


def _candidate(m, logs, choices):
    k = [m.initial_capital, *(_level(x) for x in logs[1:])]
    k.append(_level(choices[-1] + _terminal_ratio(m)) if m.bequest_weight else 0.0)
    c = [_level(y) for y in choices]
    z = {key: [] for key in _SERIES}
    z.update(capital=k, consumption=c)
    keep = 1 - m.delta
    for t, A in enumerate(m.productivity):
        y = A * k[t] ** m.alpha
        rental = m.alpha * y / k[t]
        investment = float(Fraction.from_float(k[t + 1]) - keep * Fraction.from_float(k[t]))
        if investment >= y or y - c[t] == y:
            raise _range_error()
        z["output"].append(y)
        z["investment"].append(investment)
        z["saving_rate"].append(investment / y)
        z["wage"].append((1 - m.alpha) * y)
        z["rental"].append(rental)
        z["gross_return"].append(float(keep) + rental)
    z["W"] = math.fsum(_discounted(m, z))
    if not all(math.isfinite(v) for key in _SERIES for v in z[key]) or not math.isfinite(z["W"]):
        raise _range_error()
    return z


def _read_candidate(m, candidate):
    fields(candidate, "candidate", (*_SERIES, "W"))
    row = {}
    for key in _SERIES:
        path = f"candidate.{key}"
        values = candidate[key]
        n = m.periods + int(key == "capital")
        if not isinstance(values, list) or len(values) != n:
            raise SpecError("invalid_horizon", path, f"Supply exactly {n} observations.")
        row[key] = []
        for i, raw in enumerate(values):
            at = f"{path}[{i}]"
            value = number(raw, at)
            if key == "saving_rate" and value >= 1:
                raise SpecError(
                    "invalid_candidate", at, "Positive consumption requires saving below one."
                )
            if key in _POSITIVE or key == "capital":
                can_zero = key == "capital" and i == m.periods and not m.bequest_weight
                if value < 0 or (not value and not can_zero):
                    raise SpecError(
                        "invalid_candidate", at, "Expected a positive level or terminal zero."
                    )
            row[key].append(Decimal.from_float(value))
    row["W"] = Decimal.from_float(number(candidate["W"], "candidate.W"))
    return row


def verify(m: Economy, candidate: dict) -> dict:
    """Recompute all level identities at higher precision, without the path solver."""
    z = _read_candidate(m, candidate)
    errors = {}
    first_failure = {}
    D = Decimal.from_float

    def check(key, t, left, right, scale=0):
        denom = max(abs(left), abs(right), scale)
        error = float(abs(left - right) / denom) if denom else 0.0
        errors[key] = max(errors.get(key, 0.0), error)
        if error > TOLERANCE:
            first_failure.setdefault(key, t)

    with localcontext(_AUDIT):
        alpha, sigma, b = map(D, (m.alpha, m.sigma, m.bequest_weight))
        beta, keep = _decimal(m.beta), _decimal(1 - m.delta)
        k, c = z["capital"], z["consumption"]

        def utility(q):
            return q.ln() if sigma == 1 else (q ** (1 - sigma) - 1) / (1 - sigma)

        check("initial", 0, k[0], D(m.initial_capital))
        W = Decimal(0)
        discount = Decimal(1)
        for t, A in enumerate(m.productivity):
            y = z["output"][t]
            w, r, R = z["wage"][t], z["rental"][t], z["gross_return"][t]
            inv = z["investment"][t]
            production = D(A) * k[t] ** alpha
            check("production", t, y, production)
            check("labor_price", t, w, (1 - alpha) * production)
            check("capital_price", t, r * k[t], alpha * production)
            check("return", t, R, keep + r)
            check("factor_income", t, y, w + r * k[t])
            check("goods", t, c[t] + inv, y, max(c[t], abs(inv)))
            # Investment can be much smaller than output. Test it on its own
            # scale, cancelling installed capital before rounding the difference.
            net = Fraction(k[t + 1]) - (1 - m.delta) * Fraction(k[t])
            check("accumulation", t, _decimal(net), inv)
            check("saving", t, z["saving_rate"][t] * y, inv)
            check("budget", t, c[t] + k[t + 1], w + R * k[t])
            check("budget", t, c[t] + k[t + 1], production + keep * k[t])
            if t:
                # Use next-period primitive marginal output, not an unverified price.
                check(
                    "euler",
                    t - 1,
                    (c[t] / c[t - 1]) ** sigma,
                    beta * (keep + alpha * production / k[t]),
                )
            W += discount * utility(c[t])
            discount *= beta
        if b:
            check("terminal", m.periods, (k[-1] / c[-1]) ** sigma, beta * b)
            W += discount * b * utility(k[-1])
        else:
            check("terminal", m.periods, k[-1], 0)
        check("welfare", 0, z["W"], W, 1)
    worst = max(errors.values())
    return {
        "valid": worst <= TOLERANCE,
        "residual": worst,
        "tolerance": TOLERANCE,
        "residuals": errors,
        "first_failure": first_failure,
    }


def _bellman_check(m, z):
    """Exact policy rule when utility is logarithmic and capital fully depreciates."""
    weight = m.bequest_weight
    continuation = []
    for _ in range(m.periods):
        continuation.append(m.beta * weight)
        weight = m.alpha * (1 + m.beta * weight)
    k = m.initial_capital
    worst = 0.0
    for i, A in enumerate(m.productivity):
        q = continuation.pop()
        c = A * k**m.alpha / (1 + q)
        k = q * c
        for x, y in ((k, z["capital"][i + 1]), (c, z["consumption"][i])):
            if x or y:
                worst = max(worst, abs(x - y) / max(x, y))
    if worst > TOLERANCE:
        raise SpecError(
            "analytic_mismatch", "model", "The Bellman policy disagrees with the solution."
        )
    return {"valid": True, "residual": worst, "method": "log_full_depreciation"}


def _checked(m):
    x, y, diagnostics = _newton(m)
    row = _candidate(m, x, y)
    checks = verify(m, row)
    if not checks["valid"]:
        raise SpecError("verification_failed", "model", "The independent path audit failed.")
    diagnostics["analytic_check"] = _bellman_check(m, row) if m.delta == m.sigma == 1 else None
    return row, checks, diagnostics


def _steady(m):
    """Stationary comparator if the last productivity level were permanent."""
    A = m.productivity[-1]
    result = {"productivity": A, "available": False}
    try:
        with localcontext(_AUDIT):
            D = Decimal.from_float
            alpha, productivity = D(m.alpha), D(A)
            beta, keep = _decimal(m.beta), _decimal(1 - m.delta)
            required = _decimal((1 - m.beta) / m.beta + m.delta)
            log_k = (alpha * productivity / required).ln() / (1 - alpha)
            if not _MIN_LOG <= float(log_k) <= _MAX_LOG:
                return result
            k = float(log_k.exp())
            # Audit the actual published stock. Comparing beta*R with 1 alone
            # can hide a large error in the small marginal product of capital.
            output = productivity * D(k) ** alpha
            rental = alpha * output / D(k)
            gross = keep + rental
            replacement = _decimal(m.delta) * D(k)
            y, c, R = float(output), float(output - replacement), float(gross)
            saving = float(replacement / output)
            error = float(
                max(abs(beta * gross - 1), abs(rental - required) / max(rental, required))
            )
        if (
            not all(float_info.min <= v <= float_info.max for v in (k, y, c, R))
            or not 0 <= saving < 1
            or (m.delta and not saving)
            or error > TOLERANCE
        ):
            return result
        return {
            "available": True,
            "productivity": A,
            "capital": k,
            "output": y,
            "consumption": c,
            "saving_rate": saving,
            "gross_return": R,
            "euler_residual": error,
        }
    except (ArithmeticError, ValueError):
        return result


def _comparison(m, scenario, baseline):
    changes = {
        f"delta_{key}": [a - b for a, b in zip(scenario[key], baseline[key], strict=True)]
        for key in _SERIES
    }
    change = math.fsum(
        a - b for a, b in zip(_discounted(m, scenario), _discounted(m, baseline), strict=True)
    )
    if not math.isfinite(change) or not all(
        math.isfinite(v) for row in changes.values() for v in row
    ):
        raise _range_error()
    scale = TOLERANCE * max(1, abs(scenario["W"]), abs(baseline["W"]))
    return {
        **changes,
        "delta_W": change,
        "sign_tolerance": scale,
        "welfare_direction": "higher"
        if change > scale
        else "lower"
        if change < -scale
        else "within_tolerance",
        "first_change": next(
            (i for i, A in enumerate(m.productivity) if A != m.baseline_productivity[i]), None
        ),
    }


def solve(m: Economy) -> dict:
    """Both experiments start with the same stock and know their entire paths at date zero."""
    baseline = replace(m, productivity=m.baseline_productivity)
    try:
        row, checks, solver = _checked(m)
        base, base_checks, base_solver = _checked(baseline)
        comparison = _comparison(m, row, base)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc
    return {
        "status": "verified",
        "converged": True,
        "periods": m.periods,
        "solver": solver,
        "candidate": row,
        "checks": checks,
        "baseline": base,
        "baseline_checks": base_checks,
        "baseline_solver": base_solver,
        "comparison": comparison,
        "steady_state": {"candidate": _steady(m), "baseline": _steady(baseline)},
    }
