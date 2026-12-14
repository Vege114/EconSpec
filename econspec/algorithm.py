"""Algorithm diffusion (Appendix IX, Figure 10). See docs/algorithm.md."""

from __future__ import annotations

from math import exp, isfinite, log

from .data_compute import TOL, Parameters, allocation, number, weights
from .model import SpecError


def _gap(left: float, right: float) -> float:
    """Relative discrepancy of two positive sides of an equation."""
    return abs(left - right) / max(left, right)


def _compute(p: Parameters, opened: bool, q: float, A: float, variant: str) -> dict[str, float]:
    alpha, beta = weights(p, "market")
    b1, b2 = 1 - p.eta1, 1 - p.eta2
    rho = beta * b1

    # A.31 gives κ_cn / κ_co = (ΔN / N) ξ. The three readings are documented
    # separately so neither the chart inference nor the FOC rederivation is silent.
    printed_xi = 1.0 if opened else q**rho
    xi = printed_xi
    if not opened and variant == "figure":
        xi = b1 * q**beta
    if not opened and variant == "foc":
        xi = q ** (rho / (1 - rho))

    productivity = A if opened else 1.0
    # The printed A.30 uses η₂ on both sides, while A.28 uses 1−η₂ on the right.
    printed_cost = b2 if opened else p.eta2
    cost = b2 if variant == "foc" else printed_cost
    s, k = allocation(p, alpha, beta, log_scale=log(productivity) + log(xi), labor_compute=cost)
    d, K = s / p.chi_s, (1 - s) / p.chi_c
    delta = productivity * p.N**p.theta * d**p.eta2 * (k * K) ** b2
    weight = delta * xi
    kn = (1 - k) * weight / (p.N + weight)
    ko = (1 - k) * p.N / (p.N + weight)
    if min(ko, kn, k, d, K, delta) <= 0:
        raise ArithmeticError

    # A.26 aggregates per-firm outputs. Incumbents can use q only when open.
    yo = d**p.eta1 * ((q if opened else 1) * ko * K / p.N) ** b1
    yn = d**p.eta1 * (q * kn * K / delta) ** b1
    old, new = p.N * yo**beta, delta * yn**beta
    log_c = log(old + new) / beta
    c = exp(log_c)
    privacy = -0.5 * p.phi * d**2
    share = kn / (kn + ko)
    revenue_share = new / (old + new)

    # Re-evaluate the conditions in the original shares. The FOC check uses
    # CES revenues, independent of the chosen interpretation of A.30–A.31.
    resource = max(abs(ko + kn + k - 1), abs(p.chi_s * d + p.chi_c * K - 1))

    def labor(r: float, coefficient: float) -> float:
        return _gap(
            (beta * p.eta1 + alpha * p.eta2 * r) / s,
            (beta * b1 + alpha * coefficient * r) / (1 - s) + p.phi * d / p.chi_s,
        )

    def conditions(coefficient: float, factor: float) -> float:
        return max(
            resource,
            labor(share, coefficient),
            _gap(kn * p.N, ko * delta * factor),
            _gap(beta * b1 * k, alpha * b2 * kn),
        )

    # Three normalized marginal revenues for one unit of computing power.
    old_mr = beta * b1 * old / (old + new) / ko
    new_mr = beta * b1 * revenue_share / kn
    innovation_mr = alpha * b2 * revenue_share / k
    return {
        "L_s": s,
        "d": d,
        "K_c": K,
        "K_c1": (1 - k) * K,
        "K_c2": k * K,
        "kappa": k,
        "kappa_cn": kn,
        "kappa_co": ko,
        "delta_N": delta,
        "log_c": log_c,
        "c": c,
        "privacy": privacy,
        "W": log_c + privacy,
        "profit": alpha * revenue_share * c,  # ΔN πₙ, before innovation input costs
        "residual": conditions(cost, xi),
        "printed_residual": conditions(printed_cost, printed_xi),
        "foc_residual": max(
            resource,
            labor(revenue_share, b2),
            _gap(old_mr, new_mr),
            _gap(new_mr, innovation_mr),
        ),
    }


def solve_algorithm(
    p: Parameters,
    regime: str,
    efficiency: float,
    *,
    A: float = 2.0,
    variant: str = "printed",
) -> dict[str, float]:
    """Solve 'open' or 'closed' at q_c ≥ 1. A=2 is a figure-based assumption.

    'printed' uses A.28–A.32 verbatim, 'figure' changes the grouping in A.31,
    and 'foc' imposes marginal revenue equalization from A.26. No variant
    overrides p.chi_s or p.chi_c. The boundary q_c=A=1 is allowed as a check.
    """
    if regime not in ("open", "closed"):
        raise SpecError("invalid_regime", "regime", "Choose open or closed.")
    if variant not in ("printed", "figure", "foc"):
        raise SpecError("invalid_variant", "variant", "Choose printed, figure or foc.")
    q = number(efficiency, "efficiency")
    A = number(A, "A")
    if q < 1 or A < 1:
        raise SpecError("invalid_parameter", "efficiency" if q < 1 else "A", "Use a value ≥ 1.")
    try:
        result = _compute(p, regime == "open", q, A, variant)
        if (
            not all(map(isfinite, result.values()))
            or result["c"] <= 0
            or result["residual"] > TOL
            or (variant == "foc" and result["foc_residual"] > TOL)
        ):
            raise ArithmeticError
        return result
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise SpecError(
            "numeric_range", "model.parameters", "The algorithm model exceeds floating-point range."
        ) from exc
