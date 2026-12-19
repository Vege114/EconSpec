"""Data, storage, compute and entry in Xie, Wei & Li (2026), equations (1)–(18).

Two decision rules use the same technology and the same welfare metric. All
numbers here are floating point, unlike the exact pure-exchange backend.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import asdict, dataclass
from dataclasses import fields as data_fields
from decimal import Decimal
from fractions import Fraction

from .model import SpecError, fields, rational

KIND = "data_compute.xie_wei_li_2026"
REGIMES = ("planner", "market")
METRICS = ("d", "K_c", "kappa", "delta_N", "log_c", "privacy", "W")
TOL = 1e-9


def _range_error() -> SpecError:
    return SpecError(
        "numeric_range",
        "model.parameters",
        "The interior solution is outside reliable floating-point range. Move parameters away from boundary values.",
    )


def number(value: object, path: str) -> float:
    """Accept the same input notation as EconSpec, including JSON Decimal."""
    try:
        if isinstance(value, bool):
            raise TypeError
        parsed = (
            value
            if isinstance(value, (float, Decimal, int, Fraction))
            else rational(value, path, digits=400)
        )
        result = float(parsed)
        if not math.isfinite(result) or (not result and parsed != 0):
            raise ValueError
        return result
    except (OverflowError, ValueError, TypeError) as exc:
        raise SpecError("invalid_number", path, "Use a finite number or a fraction.") from exc


@dataclass(frozen=True, slots=True)
class Parameters:
    """Table 1. eta1 and eta2 are elasticities, chi_s and chi_c are unit labor costs."""

    eta1: float = 0.65
    eta2: float = 0.65
    chi_s: float = 0.2
    chi_c: float = 0.2
    gamma: float = 2.5
    N: float = 1.0
    theta: float = 0.85
    phi: float = 0.1

    def __post_init__(self) -> None:
        for entry in data_fields(self):
            name = entry.name
            path = f"model.parameters.{name}"
            original = getattr(self, name)
            value = number(original, path)
            object.__setattr__(self, name, value)
            if name in ("eta1", "eta2"):
                valid, expected = 0 < value < 1, "in (0, 1)"
            elif name == "theta":
                # Enforce the closed upper end before rounding a long decimal to 1.0.
                upper_ok = value < 1 or (value == 1 and rational(original, path, digits=400) <= 1)
                valid, expected = 0 <= value and upper_ok, "in [0, 1]"
            elif name == "phi":
                valid, expected = value >= 0, "nonnegative"
            elif name == "gamma":
                valid, expected = value > 1, "greater than 1"
            else:
                valid, expected = value > 0, "positive"
            if not valid:
                raise SpecError("invalid_parameter", path, f"{name} must be {expected}.")
            if value and not 1e-100 <= value <= 1e100:
                raise _range_error()

    @property
    def Gamma(self) -> float:
        return 1 / (self.gamma - 1) + self.eta1

    def to_dict(self) -> dict:
        return {"kind": KIND, "parameters": asdict(self)}


PARAMETERS = tuple(entry.name for entry in data_fields(Parameters))


def parse_spec(model: dict) -> Parameters:
    fields(model, "model", ("kind", "parameters"))
    if model["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    overrides = fields(model["parameters"], "model.parameters", (), PARAMETERS)
    return Parameters(**overrides)


def bisect_zero(f: Callable[[float], float], low: float, high: float) -> float:
    """Bracketed root. Stop when the bracket has no representable midpoint."""
    a, b = f(low), f(high)
    if not (math.isfinite(a) and math.isfinite(b)):
        raise _range_error()
    if a == 0:
        return low
    if b == 0:
        return high
    if (a < 0) == (b < 0):
        raise SpecError("no_bracket", "model.parameters", "No sign change across the root bracket.")
    for _ in range(100):
        mid = low + (high - low) / 2
        if mid == low or mid == high:
            break
        value = f(mid)
        if not math.isfinite(value):
            raise _range_error()
        if value == 0:
            return mid
        if (value < 0) == (a < 0):
            low, a = mid, value
        else:
            high, b = mid, value
    return low if abs(a) <= abs(b) else high


def sigmoid(t: float) -> float:
    z = math.exp(-abs(t))
    return 1 / (1 + z) if t >= 0 else z / (1 + z)


def logit_root(f: Callable[[float], float]) -> float:
    for width in (4, 8, 16, 32, 64, 128, 256, 512):
        a, b = f(-width), f(width)
        if a == 0 or b == 0 or (a < 0) != (b < 0):
            return bisect_zero(f, -width, width)
    raise _range_error()


def storage(p: Parameters, a: float, b: float) -> float:
    """Unique zero of a/s − b/(1−s) − φs/χ_s², with 0 < s < 1."""
    if a <= 0 or b <= 0:
        raise _range_error()
    cost = p.phi / p.chi_s**2
    if not cost:
        s = a / (a + b)
    else:
        # Clear positive denominators to avoid evaluating poles. The root
        # lies below both a/(a+b) and sqrt(a/cost).
        upper = min(a / (a + b), math.sqrt(a / cost))

        def gap(x: float) -> float:
            return (a - cost * x * x) * (1 - x) - b * x

        if not math.isfinite(cost):
            raise _range_error()
        s = bisect_zero(gap, 0.0, upper if gap(upper) <= 0 else 1.0)
    if not 0 < s < 1:
        raise _range_error()
    return s


def weights(p: Parameters, regime: str) -> tuple[float, float]:
    if regime == "planner":
        return p.Gamma, 1.0
    if regime == "market":
        return 1 / p.gamma, (p.gamma - 1) / p.gamma
    raise SpecError("invalid_regime", "regime", "Use 'planner' or 'market'.")


def allocation(
    p: Parameters,
    alpha: float,
    beta: float,
    *,
    log_scale: float = 0.0,
    labor_compute: float | None = None,
) -> tuple[float, float]:
    """Solve for (labor in storage, innovation share of compute).

    r = ΔN / (N + ΔN). Conditional on r, the compute FOC gives κ/r
    directly. Cancel r**(1−η₂) before taking logs to exclude the spurious
    no-entry boundary. The two optional offsets support Appendix IX.
    """
    h = 1 - p.eta2
    g = h if labor_compute is None else labor_compute
    b = beta * (1 - p.eta1)

    def conditional(r: float) -> tuple[float, float]:
        s = storage(p, beta * p.eta1 + alpha * r * p.eta2, b + alpha * r * g)
        return s, alpha * h / (b + alpha * r * h)

    def gap(t: float) -> float:
        s, k_over_r = conditional(sigmoid(t))
        # t = log(ΔN/N), log r via a stable log-sigmoid.
        log_r = min(0.0, t) - math.log1p(math.exp(-abs(t)))
        return (
            t
            - h * log_r
            - (p.theta - 1) * math.log(p.N)
            - p.eta2 * math.log(s / p.chi_s)
            - h * (math.log((1 - s) / p.chi_c) + math.log(k_over_r))
            - log_scale
        )

    r = sigmoid(logit_root(gap))
    s, k_over_r = conditional(r)
    k = r * k_over_r
    if not 0 < k < 1:
        raise _range_error()
    return s, k


QUANTITIES = ("L_s", "L_c", "K_c1", "K_c2", "c", "Y_v", *METRICS)
PRICES = ("p_v", "pi", "p_D1", "p_D2", "p_Kc", "p_d", "w")


def solve(p: Parameters, regime: str) -> dict[str, float]:
    """Return the symmetric interior solution. Consumption is the numeraire."""
    alpha, beta = weights(p, regime)
    try:
        s, k = allocation(p, alpha, beta)
        d = s / p.chi_s
        K = (1 - s) / p.chi_c
        K1, K2 = K * (1 - k), K * k
        delta = p.N**p.theta * d**p.eta2 * K2 ** (1 - p.eta2)
        M = p.N + delta
        log_c = p.Gamma * math.log(M) + p.eta1 * math.log(d) + (1 - p.eta1) * math.log(K1)
        c = math.exp(log_c)
        privacy = -0.5 * p.phi * d**2
        row = {
            "L_s": s,
            "L_c": 1 - s,
            "kappa": k,
            "d": d,
            "K_c": K,
            "K_c1": K1,
            "K_c2": K2,
            "delta_N": delta,
            "c": c,
            "log_c": log_c,
            "privacy": privacy,
            "W": log_c + privacy,
            "Y_v": d**p.eta1 * (K1 / M) ** (1 - p.eta1),
        }
        if regime == "market":
            # Entrants receive profits on new lines, households on the original N.
            pi = c / (p.gamma * M)
            p_Kc = beta * (1 - p.eta1) * c / K1
            row.update(
                p_v=M ** (1 / (p.gamma - 1)),
                pi=pi,
                p_D1=beta * p.eta1 * c / (M * d),
                p_D2=pi * delta * p.eta2 / d,
                p_Kc=p_Kc,
                w=p_Kc / p.chi_c,
                p_d=c * p.phi * d,
            )
        if not all(map(math.isfinite, row.values())):
            raise _range_error()
        check = verify(p, regime, row)
        if not check["valid"]:
            raise _range_error()
        row["residual"] = check["residual"]
        return row
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def verify(p: Parameters, regime: str, candidate: dict) -> dict:
    """Check a joint quantity and price candidate without calling a root finder.

    Re-evaluate CES output from individual production. Check both FOCs in the
    printed form, the levels, and (for the market) the underlying decisions.
    """
    alpha, beta = weights(p, regime)
    required = QUANTITIES + (PRICES if regime == "market" else ())
    fields(candidate, "candidate", required, ("residual",))
    z = {key: number(candidate[key], f"candidate.{key}") for key in required}
    s, k, d, K = z["L_s"], z["kappa"], z["d"], z["K_c"]
    K1, K2, c, y, delta = (z[key] for key in ("K_c1", "K_c2", "c", "Y_v", "delta_N"))
    if not (0 < s < 1 and 0 < k < 1 and min(d, K, K1, K2, c, y, delta, z["L_c"]) > 0):
        raise SpecError("invalid_candidate", "candidate", "Expected an interior allocation.")
    if regime == "market" and (z["p_d"] < 0 or any(z[key] <= 0 for key in PRICES if key != "p_d")):
        raise SpecError(
            "invalid_candidate", "candidate", "Expected positive prices and profit, with p_d ≥ 0."
        )
    residuals = {}

    def check(name: str, lhs: float, rhs: float) -> None:
        if not (math.isfinite(lhs) and math.isfinite(rhs)):
            raise _range_error()
        # A tiny positive entry flow must still match its own scale. Signed
        # log utility, in contrast, can vanish by cancellation.
        unit = 1.0 if name in ("ces_4", "consumption", "welfare_13") else 0.0
        scale = max(unit, abs(lhs), abs(rhs))
        residuals[name] = (lhs - rhs) / scale if scale else 0.0

    try:
        M = p.N + delta
        r = delta / M
        check("labor", s + z["L_c"], 1.0)
        check("storage", d * p.chi_s, s)
        check("compute", K * p.chi_c, z["L_c"])
        check("compute_split", K1 + K2, K)
        check("innovation_share", K2 / K, k)
        check("entry_8", delta, p.N**p.theta * d**p.eta2 * K2 ** (1 - p.eta2))
        check("production_6", y, d**p.eta1 * (K1 / M) ** (1 - p.eta1))
        rho = (p.gamma - 1) / p.gamma
        check("ces_4", math.log(c), math.log(y) + math.log(M) / rho)
        check("consumption", math.log(c), z["log_c"])
        check("privacy", z["privacy"], -0.5 * p.phi * d**2)
        check("welfare_13", z["W"], z["log_c"] + z["privacy"])
        check(
            "labor_foc_15" if regime == "planner" else "labor_foc_17",
            (alpha * r * p.eta2 + beta * p.eta1) / s,
            p.phi * d / p.chi_s + (alpha * r * (1 - p.eta2) + beta * (1 - p.eta1)) / (1 - s),
        )
        check(
            "compute_foc_16" if regime == "planner" else "compute_foc_18",
            alpha * r * (1 - p.eta2) / k,
            beta * (1 - p.eta1) / (1 - k),
        )
        if regime == "market":
            pv, pi, p1, p2, pc, pd, w = (z[key] for key in PRICES)
            check("budget_2", c, w + p.N * pi + pd * d)
            check("supply_3", pd / c, p.phi * d)
            check("final_demand_5", pv, (c / y) ** (1 / p.gamma))
            check("profit_7", pi, pv * y - p1 * d - pc * K1 / M)
            check("firm_data", p1 * d, rho * pv * y * p.eta1)
            check("firm_compute", pc * K1 / M, rho * pv * y * (1 - p.eta1))
            check("entrant_data", p2 * d, pi * delta * p.eta2)
            check("entrant_compute", pc * K2, pi * delta * (1 - p.eta2))
            check("entry_profit_9", pi * delta, p2 * d + pc * K2)
            check("processor_10", pc, w * p.chi_c)
            check("intermediary_12", (M * p1 + p2) * d, w * s + pd * d)
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc
    residual = max(map(abs, residuals.values()))
    return {
        "valid": residual <= TOL,
        "residual": residual,
        "tolerance": TOL,
        "residuals": residuals,
    }


def compile_spec(p: Parameters) -> dict:
    """Expose the reduced system, weights and normalization to machine clients."""
    return {
        "model": p.to_dict(),
        "numeric": "binary64",
        "numeraire": "consumption",
        "unknowns": ["L_s", "kappa"],
        "domain": "0 < L_s < 1, 0 < kappa < 1",
        "Gamma": p.Gamma,
        "weights": {
            name: dict(zip(("alpha", "beta"), weights(p, name), strict=True)) for name in REGIMES
        },
        "definitions": {
            "d": "L_s / chi_s",
            "K_c": "(1 - L_s) / chi_c",
            "K_c1": "(1 - kappa) * K_c",
            "K_c2": "kappa * K_c",
            "delta_N": "N**theta * d**eta2 * K_c2**(1 - eta2)",
            "r": "delta_N / (N + delta_N)",
            "log_c": "Gamma * log(N + delta_N) + eta1 * log(d) + (1 - eta1) * log(K_c1)",
            "privacy": "-phi * d**2 / 2",
            "W": "log_c + privacy",
        },
        "zero_residuals": {
            "15_or_17": "(alpha*r*eta2 + beta*eta1)/L_s - phi*d/chi_s - (alpha*r*(1-eta2) + beta*(1-eta1))/(1-L_s)",
            "16_or_18": "alpha*r*(1-eta2)/kappa - beta*(1-eta1)/(1-kappa)",
        },
    }


def conditional_kappa(p: Parameters, s: float, alpha: float, beta: float) -> float:
    """Optimal innovation share conditional on any fixed storage labor share."""
    if not 0 < s < 1:
        raise SpecError("invalid_share", "L_s", "Use a share strictly between 0 and 1.")
    h = 1 - p.eta2
    d, K = s / p.chi_s, (1 - s) / p.chi_c
    # Substitute the production function into the compute FOC. Both
    # sides are well defined even at the endpoints after cancelling κ^h.
    m = alpha * h
    b = beta * (1 - p.eta1)
    log_scale = (p.theta - 1) * math.log(p.N) + p.eta2 * math.log(d) + h * math.log(K)
    limit = m / (m + b)
    # Solve (m − (m+b)κ) scale = b κ^η₂. The logit of κ/limit
    # resolves tiny positive roots when η₂ is small.
    offset = math.log(m / b) + log_scale - p.eta2 * math.log(limit)

    def remainder(t: float) -> float:
        return offset - math.log1p(math.exp(t)) + p.eta2 * math.log1p(math.exp(-t))

    return limit * sigmoid(logit_root(remainder))


def experiment(p: Parameters) -> dict:
    """Compare allocations and isolate the gain from reallocating existing compute first."""
    rows = {name: solve(p, name) for name in REGIMES}
    planner, market = rows["planner"], rows["market"]
    try:
        s, d, K = (market[key] for key in ("L_s", "d", "K_c"))
        k = conditional_kappa(p, s, *weights(p, "planner"))
        if not 0 < k < 1:
            raise _range_error()
        delta = p.N**p.theta * d**p.eta2 * (K * k) ** (1 - p.eta2)
        W = (
            p.Gamma * math.log(p.N + delta)
            + p.eta1 * math.log(d)
            + (1 - p.eta1) * math.log(K * (1 - k))
            + market["privacy"]
        )
        gap = planner["W"] - market["W"]
        if not math.isfinite(W) or not market["W"] - TOL <= W <= planner["W"] + TOL:
            raise _range_error()
        return {
            "model": p.to_dict(),
            "Gamma": p.Gamma,
            **rows,
            "checks": {name: verify(p, name, row) for name, row in rows.items()},
            "planner_minus_market": {key: planner[key] - market[key] for key in METRICS},
            "consumption_equivalent": math.expm1(gap),
            "fixed_market_data": {
                "d": d,
                "K_c": K,
                "kappa": k,
                "delta_N": delta,
                "W": W,
                "reallocation_gain": W - market["W"],
                "storage_adjustment_gain": planner["W"] - W,
            },
        }
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def scan(p: Parameters, parameter: str, values: list) -> dict:
    """Vary one primitive at a time, always solving both regimes afresh."""
    if parameter not in PARAMETERS:
        raise SpecError("invalid_parameter", "parameter", "Choose a Table 1 parameter.")
    if not isinstance(values, list) or not 1 <= len(values) <= 201:
        raise SpecError("invalid_grid", "values", "Supply 1 to 201 parameter values.")
    points = []
    for i, value in enumerate(values):
        try:
            point = Parameters(**{**asdict(p), parameter: value})
            rows = {r: solve(point, r) for r in REGIMES}
            points.append(
                {
                    "x": getattr(point, parameter),
                    **{r: {key: z[key] for key in (*METRICS, "residual")} for r, z in rows.items()},
                }
            )
        except SpecError as exc:
            raise SpecError(exc.code, f"values[{i}]", exc.message) from exc
    return {"model": p.to_dict(), "parameter": parameter, "points": points}
