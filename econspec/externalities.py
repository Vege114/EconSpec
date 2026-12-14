"""Illustrations of Appendices V and VI. Extra parameters are user inputs."""

from __future__ import annotations

from math import exp, isfinite, log, log1p

from .data_compute import (
    TOL,
    Parameters,
    allocation,
    bisect_zero,
    conditional_kappa,
    number,
    weights,
)
from .model import SpecError


def _row(
    p: Parameters,
    regime: str,
    s: float,
    k: float,
    *,
    exponent: float = 0.0,
    log_prod: float = 0.0,
    log_entry: float = 0.0,
    extra_cost: float = 0.0,
) -> dict:
    a, b = weights(p, regime)
    d, K = s / p.chi_s, (1 - s) / p.chi_c
    K1, K2 = (1 - k) * K, k * K
    delta = exp(log_entry) * p.N**p.theta * d**p.eta2 * K2 ** (1 - p.eta2)
    r = delta / (p.N + delta)
    log_c = log_prod + p.Gamma * log(p.N + delta) + p.eta1 * log(d) + (1 - p.eta1) * log(K1)
    cost = 0.5 * p.phi * d**2 * (1 + K) ** exponent
    # Equal derivatives in K_c1 and K_c2 cancel in A.20, but not in A.19.
    effect = cost * exponent / (1 + K) / p.chi_c
    labor_gap = (
        (a * r * p.eta2 + b * p.eta1) / s
        - 2 * cost / s
        - (a * r * (1 - p.eta2) + b * (1 - p.eta1)) / (1 - s)
        + (effect if regime == "planner" else 0)
    )
    compute_gap = a * r * (1 - p.eta2) / k - b * (1 - p.eta1) / (1 - k)
    return {
        "L_s": s,
        "kappa": k,
        "K_c": K,
        "K_c1": K1,
        "K_c2": K2,
        "d": d,
        "delta_N": delta,
        "log_c": log_c,
        "c": exp(log_c),
        "privacy": -cost - extra_cost,
        "external_privacy": -extra_cost,
        "W": log_c - cost - extra_cost,
        "compute_effect": effect,
        "labor_gap": labor_gap,
        "residual": max(abs(labor_gap), abs(compute_gap)),
    }


def _numeric() -> SpecError:
    return SpecError(
        "numeric_range", "externality", "No reliable interior root for these parameters."
    )


def _checked(row: dict) -> dict:
    if not all(map(isfinite, row.values())) or row["c"] <= 0 or row["residual"] > TOL:
        raise _numeric()
    return row


def solve_privacy(p: Parameters, regime: str, *, exponent: float) -> dict:
    """For illustration set ϕ = φd²(1+K_c)^exponent / 2.

    Bracket stationary candidates by sign changes. A grid cannot certify
    uniqueness or exclude tangencies for a nonconcave privacy technology.
    """
    a, b = weights(p, regime)
    exponent = number(exponent, "exponent")
    try:

        def at(s: float) -> dict:
            return _row(p, regime, s, conditional_kappa(p, s, a, b), exponent=exponent)

        def gap(s: float) -> float:
            return at(s)["labor_gap"]

        grid = [1e-9, *(i / 128 for i in range(1, 128)), 1 - 1e-9]
        values = [gap(t) for t in grid]
        roots = []
        for i, start in enumerate(grid[:-1]):
            if values[i] == 0 or ((values[i] < 0) != (values[i + 1] < 0)):
                s = bisect_zero(gap, start, grid[i + 1])
                if not roots or abs(s - roots[-1]["L_s"]) > 1e-10:
                    roots.append(_checked(at(s)))
        if not roots:
            raise _numeric()
        if len(roots) > 1 and regime == "market":
            raise SpecError(
                "multiple_roots", "exponent", "Multiple market roots. Refine the scenario."
            )
        return {**max(roots, key=lambda z: z["W"]), "detected_roots": len(roots)}
    except SpecError:
        raise
    except (ValueError, ArithmeticError) as exc:
        raise _numeric() from exc


def solve_uncontrolled(
    p: Parameters, *, D_hat: float, eta1_hat: float, eta2_hat: float, phi_hat: float
) -> dict:
    """Appendix VI, market solution for unpriced additional data."""
    D, h1, h2, ph = [
        number(x, key)
        for x, key in (
            (D_hat, "D_hat"),
            (eta1_hat, "eta1_hat"),
            (eta2_hat, "eta2_hat"),
            (phi_hat, "phi_hat"),
        )
    ]
    if min(D, h1, h2, ph) < 0:
        raise SpecError("invalid_parameter", "uncontrolled", "Use nonnegative extra inputs.")
    try:
        scale = h2 * log1p(D)
        s, k = allocation(p, *weights(p, "market"), log_scale=scale)
        return _checked(
            _row(
                p,
                "market",
                s,
                k,
                log_prod=h1 * log1p(D),
                log_entry=scale,
                extra_cost=0.5 * ph * D**2,
            )
        )
    except SpecError:
        raise
    except (ValueError, ArithmeticError) as exc:
        raise _numeric() from exc
