"""Algorithm R&D in Appendix VIII. A.25 and the welfare optimum are distinct."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from heapq import heappop, heappush
from math import exp, hypot, isfinite, log, log1p, sqrt

from .data_compute import TOL, Parameters, bisect_zero, logit_root, number, sigmoid
from .model import SpecError


@dataclass(frozen=True, slots=True)
class _Point:
    labor: float
    d: float
    k: float
    delta_A: float
    delta_N: float
    log_c: float
    W: float
    base: float  # welfare excluding Γ log(N + ΔN)


def _point(p: Parameters, A: float, w: float, r: float, labor: float, d: float) -> _Point:
    """Feasible allocation, including both technologies, evaluated in levels."""
    if not 0 < labor < 1 or d <= 0:
        raise ArithmeticError
    b1, b2 = 1 - p.eta1, 1 - p.eta2
    k = p.Gamma * r * b2 / (b1 + p.Gamma * r * b2)
    K = (1 - labor) / p.chi_c
    da = A**p.theta * d**w * labor ** (1 - w)
    effective = (A + da) * d
    dn = p.N**p.theta * effective**p.eta2 * (k * K) ** b2
    production = p.eta1 * log(effective) + b1 * log((1 - k) * K)
    log_c = p.Gamma * log(p.N + dn) + production
    loss = 0.5 * p.phi * d**2
    return _Point(labor, d, k, da, dn, log_c, log_c - loss, production - loss)


def _conditional(p: Parameters, A: float, w: float, r: float) -> _Point:
    """Maximize the entropy representation at fixed entry weight r."""
    h = p.eta1 + p.Gamma * r * p.eta2
    g = (1 - p.eta1) + p.Gamma * r * (1 - p.eta2)

    def choices(v: float) -> tuple[float, float]:
        labor_weight = h * (1 - w) * v
        return labor_weight / (g + labor_weight), sqrt(h * (1 + w * v) / p.phi)

    def gap(t: float) -> float:
        # v = ΔA/(A+ΔA). At fixed r the RHS elasticity w.r.t. v is < 1.
        labor, d = choices(sigmoid(t))
        return t - (p.theta - 1) * log(A) - w * log(d) - (1 - w) * log(labor)

    v = sigmoid(logit_root(gap))
    return _point(p, A, w, r, *choices(v))


def _planner(p: Parameters, A: float, w: float) -> tuple[_Point, float]:
    """Find a stationary allocation and bound possible gains elsewhere.

    log(N + ΔN) = max_r [(1-r)log N + r log ΔN + H(r)]. Once H is
    removed, maximizing over policies gives a convex function of r, bounded
    above by each local secant. See docs/knowledge.md for the derivation.
    """

    @cache
    def at(r: float) -> _Point:
        return _conditional(p, A, w, r)

    def gap(t: float) -> float:
        return t + log(p.N) - log(at(sigmoid(t)).delta_N)

    def convex(r: float) -> float:
        x = at(r)
        weighted = r * log(x.delta_N) if r else 0.0
        return x.base + p.Gamma * ((1 - r) * log(p.N) + weighted)

    def bound(a: float, b: float) -> float:
        left = convex(a)
        slope = (convex(b) - left) / (b - a)
        r = min(b, max(a, sigmoid(slope / p.Gamma)))
        entropy = -r * log(r) - (1 - r) * log1p(-r) if 0 < r < 1 else 0.0
        return left + (r - a) * slope + p.Gamma * entropy

    star = sigmoid(logit_root(gap))
    # Explore the largest bound first, including cases with several stationary points.
    pending = [(-bound(0.0, 1.0), 0.0, 1.0)]
    for _ in range(4096):
        negative_upper, a, b = heappop(pending)
        error = -negative_upper - at(star).W
        if error <= TOL:
            return at(star), max(0.0, error)
        # A disjoint interval may contain a second, better local maximum.
        if not a <= star <= b:
            lo = log(a) - log1p(-a) if a else -512.0
            hi = log(b) - log1p(-b) if b < 1 else 512.0
            if gap(lo) <= 0 <= gap(hi):
                other = sigmoid(bisect_zero(gap, lo, hi))
                if at(other).W > at(star).W:
                    star = other
        mid = (a + b) / 2
        if not a < mid < b:
            break
        heappush(pending, (-bound(a, mid), a, mid))
        heappush(pending, (-bound(mid, b), mid, b))
    raise SpecError("bound_unresolved", "model.parameters", "Could not bound the welfare optimum.")


def _printed(p: Parameters, A: float, w: float) -> _Point:
    """Solve the three equations exactly as typeset in A.25 for an interior root."""

    def at(t: float) -> _Point:
        r = sigmoid(t)
        left = p.Gamma * r * w * p.eta2 + (1 - w) * p.eta1
        right = (1 - p.eta2) * p.N * exp(t) + (1 - p.eta1)
        labor = left / (left + right)
        c = p.Gamma * r * (1 + w) * p.eta2 / labor
        d = (c + hypot(c, 2 * sqrt(p.phi * w * p.eta1))) / (2 * p.phi)
        return _point(p, A, w, r, labor, d)

    def gap(t: float) -> float:
        return t + log(p.N) - log(at(t).delta_N)

    # Unlike the welfare problem, A.25 can have equal signs at both tails.
    # Search for an interior sign change without assuming existence or uniqueness.
    low = -256.0
    sign = gap(low)
    for high in (-128, -64, *range(-32, 33), 64, 128, 256):
        other = gap(high)
        if sign * other <= 0:
            return at(bisect_zero(gap, low, high))
        low, sign = high, other
    raise SpecError("no_bracket", "variant", "No sign-changing root found for the printed A.25.")


def _residuals(p: Parameters, A: float, w: float, x: _Point) -> tuple[float, float]:
    def diff(left: float, right: float) -> float:
        return abs(left - right) / max(left, right)

    l_a, d, k = x.labor, x.d, x.k
    v = x.delta_A / (A + x.delta_A)
    gr = p.Gamma * x.delta_N / (p.N + x.delta_N)
    h = p.eta1 + gr * p.eta2
    b1, b2 = 1 - p.eta1, 1 - p.eta2
    compute = diff(gr * b2 / k, b1 / (1 - k))
    foc = max(
        compute,
        diff((1 - w) * v * h / l_a, (b1 + gr * b2) / (1 - l_a)),
        diff(h * (1 + w * v) / d, p.phi * d),
    )
    printed = max(
        compute,
        diff((gr * w * p.eta2 + (1 - w) * p.eta1) / l_a, (b2 * x.delta_N + b1) / (1 - l_a)),
        diff(gr * (1 + w) * p.eta2 / l_a + w * p.eta1 / d, p.phi * d),
    )
    return foc, printed


def solve_knowledge(
    p: Parameters, *, A: float, omega: float, variant: str = "foc"
) -> dict[str, float]:
    """Appendix VIII with D₃ = D = d, positive A and 0 < omega < 1.

    'foc' maximizes the stated objective. 'printed' solves A.25 as printed.
    global_gap is a floating-point upper bound on forgone welfare.
    """
    if variant not in ("foc", "printed"):
        raise SpecError("invalid_variant", "variant", "Choose foc or printed.")
    A = number(A, "A")
    w = number(omega, "omega")
    if A <= 0:
        raise SpecError("invalid_parameter", "A", "Initial algorithm knowledge must be positive.")
    if not 0 < w < 1:
        raise SpecError("invalid_parameter", "omega", "Use an elasticity strictly between 0 and 1.")
    if p.phi == 0:
        raise SpecError(
            "unbounded_welfare",
            "model.parameters.phi",
            "Without storage or privacy costs, d has no finite optimum.",
        )
    try:
        optimum, error = _planner(p, A, w)
        x = optimum if variant == "foc" else _printed(p, A, w)
        foc, printed = _residuals(p, A, w, x)
        K = (1 - x.labor) / p.chi_c
        result = {
            "L_a": x.labor,
            "L_c": 1 - x.labor,
            "d": x.d,
            "K_c": K,
            "K_c1": K * (1 - x.k),
            "K_c2": K * x.k,
            "kappa": x.k,
            "delta_N": x.delta_N,
            "delta_A": x.delta_A,
            "log_c": x.log_c,
            "c": exp(x.log_c),
            "privacy": -0.5 * p.phi * x.d**2,
            "W": x.W,
            "residual": foc if variant == "foc" else printed,
            "printed_residual": printed,
            "foc_residual": foc,
            "global_gap": max(0.0, optimum.W - x.W) + error,
        }
        if not all(map(isfinite, result.values())) or result["c"] <= 0 or result["residual"] > TOL:
            raise ArithmeticError
        return result
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise SpecError(
            "numeric_range",
            "model.parameters",
            "The algorithm R&D model exceeds floating-point range.",
        ) from exc
