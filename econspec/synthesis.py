"""Appendix III. Candidate regimes for synthetic data, including nonbinding cases.

The appendix supplies marginal elasticities, not explicit level functions.
Use multiplicative D_f**zeta_i with unit productivity. Report candidates and
their inequalities separately, as equalities alone are not sufficient.
"""

from __future__ import annotations

from math import exp, isclose, isfinite, log, ulp

from .data_compute import TOL, Parameters, logit_root, number, sigmoid, storage, weights
from .model import SpecError

BRANCHES = ("compute", "storage", "both")


def solve_synthesis(p: Parameters, *, beta: float, zeta1: float, zeta2: float) -> dict:
    """Return all three cases of the appendix proposition, by binding input."""
    beta, zeta1, zeta2 = [
        number(v, name) for v, name in ((beta, "beta"), (zeta1, "zeta1"), (zeta2, "zeta2"))
    ]
    if min(beta, zeta1, zeta2) <= 0:
        raise SpecError("invalid_parameter", "synthesis", "Use positive beta, zeta1 and zeta2.")
    try:
        return {case: _candidate(p, case, beta, zeta1, zeta2) for case in BRANCHES}
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise SpecError("numeric_range", "synthesis", "Cannot resolve these parameters.") from exc


def _candidate(p: Parameters, case: str, beta: float, z1: float, z2: float) -> dict:
    q, b = weights(p, "market")
    J = b * (1 - p.eta1)
    kink = beta * p.chi_s / (p.chi_c + beta * p.chi_s)

    def inputs(r: float) -> tuple[float, float, float, float, float]:
        A = b * p.eta1 + q * r * p.eta2
        B = J + q * r * (1 - p.eta2)
        F = b * z1 + q * r * z2
        if case == "compute":
            s = storage(p, A, B + F)
        elif case == "storage":
            s = storage(p, A + F, B)
        else:
            s = kink
        d, K = s / p.chi_s, (1 - s) / p.chi_c
        Df = d if case == "storage" else beta * K
        return s, d, K, Df, q * r * (1 - p.eta2) / B

    def gap(t: float) -> float:
        _, d, K, Df, k = inputs(sigmoid(t))
        return (
            t
            + (1 - p.theta) * log(p.N)
            - z2 * log(Df)
            - p.eta2 * log(d)
            - (1 - p.eta2) * log(k * K)
        )

    t = logit_root(gap)
    s, d, K, Df, k = inputs(sigmoid(t))
    delta = p.N**p.theta * Df**z2 * d**p.eta2 * (K * k) ** (1 - p.eta2)
    r = delta / (p.N + delta)
    log_c = (
        p.Gamma * log(p.N + delta)
        + z1 * log(Df)
        + p.eta1 * log(d)
        + (1 - p.eta1) * log((1 - k) * K)
    )
    privacy = -0.5 * p.phi * d**2
    c = exp(log_c)
    A = b * p.eta1 + q * r * p.eta2
    B = J + q * r * (1 - p.eta2)
    F = b * z1 + q * r * z2
    lhs = A / s - B / (1 - s) - p.phi * d / p.chi_s
    marginal_storage = lhs + F / s
    marginal_compute = lhs - F / (1 - s)
    # A.8 omits r in one negative term. Keep its value alongside the KKT check.
    printed_a8 = marginal_storage - q * (1 - r) * (1 - p.eta2) / (1 - s)
    # Compare capacities in their own units. A tie belongs only to the kink.
    limit = beta * K
    at_kink = isclose(d, limit, rel_tol=TOL)
    if case == "both":
        error = s - kink
        a8_cost = (J + q * (1 - p.eta2)) / (1 - s) + p.phi * d / p.chi_s
        eligible = at_kink and (printed_a8 >= 0 or isclose((A + F) / s, a8_cost, rel_tol=TOL))
        p_fc = c * marginal_storage / (1 / (beta * p.chi_s) + 1 / p.chi_c)
    elif case == "storage":
        error = marginal_storage
        eligible = d < limit and not at_kink
        p_fc = 0.0
    else:
        error = marginal_compute
        eligible = d > limit and not at_kink
        p_fc = c * F / K
    # p_fc/β cannot exceed total marginal willingness to pay for synthetic
    # data: the multiplier on β K_fc ≤ K_s must be nonnegative.
    cap = c * beta * F / Df
    # A subnormal price can round to the cap despite a material overcharge.
    # Fail explicitly when even adjacent prices exceed the stated tolerance.
    if cap <= 0 or ulp(cap) / cap > TOL:
        raise ArithmeticError
    price_valid = -TOL <= p_fc / cap <= 1 + TOL
    residual = max(
        abs(error),
        abs(t - log(delta / p.N)),
        abs(s + p.chi_c * K - 1),
        abs(J * k - q * r * (1 - p.eta2) * (1 - k)),
    )
    if not all(map(isfinite, (log_c, c, privacy, p_fc, cap, residual))) or c <= 0 or residual > TOL:
        raise ArithmeticError
    alt = log_c + p.eta1 * log(Df / d)
    return {
        "D_f": Df,
        "d": d,
        "K_c": K,
        "K_fc": Df / beta,
        "K_c1": (1 - k) * K,
        "K_c2": k * K,
        "kappa": k,
        "delta_N": delta,
        "L_s": s,
        "c": c,
        "log_c": log_c,
        "privacy": privacy,
        "W": log_c + privacy,
        "residual": residual,
        "case_passed": eligible,
        "price_passed": price_valid,
        "p_fc": p_fc,
        "p_fc_upper": cap,
        "A8": printed_a8 if case == "both" else None,
        "log_c_using_Df_twice": alt,
        "W_using_Df_twice": alt + privacy,
    }
