"""Balanced growth and feasibility diagnostics for appendix IV, (A.10)–(A.16)."""

from __future__ import annotations

from math import exp, isfinite, log

from .data_compute import TOL
from .model import SpecError, rational


def balanced_growth(
    *, n: float, rho: float, delta: float, eta: float, beta: float, alpha: float
) -> dict:
    """Apply the published rate rule and check a separate shadow-price candidate.

    All six parameters are explicit. Stocks and flows are per person, equivalent
    to levels at L(0) = 1. The returned primary path follows the paper even if
    infeasible. Check feasible and kkt_consistent before interpreting it.
    """
    inputs = {"n": n, "rho": rho, "delta": delta, "eta": eta, "beta": beta, "alpha": alpha}
    # Keep strict open-interval decisions exact at the investment boundaries.
    p = {key: rational(value, key, digits=64) for key, value in inputs.items()}
    for key, value in p.items():
        if key in ("eta", "beta"):
            valid, expected = 0 < value < 1, "in (0, 1)"
        elif key == "delta":
            valid, expected = value >= 0, "nonnegative"
        else:
            valid, expected = value > 0, "positive"
        if not valid:
            raise SpecError("invalid_parameter", key, f"{key} must be {expected}.")
    n, rho, delta = p["n"], p["rho"], p["delta"]
    eta, beta, alpha = p["eta"], p["beta"], p["alpha"]
    z = n + delta
    A, B = z + rho, n + rho
    e, f = eta * beta, (1 - eta) * beta
    # The hatted and primed shares immediately below (A.16).
    ss = alpha * z / n
    sc = (A * alpha - B) / (e * n - B) * f * z / A
    full = 0 < ss < 1 and 0 < sc < 1
    threshold = e * n / A
    parameters = {k: float(v) for k, v in p.items()}

    def path(keep_all: bool) -> dict:
        storage, compute = (ss, sc) if keep_all else (e * z / A, f * z / A)
        q = (e * n / alpha - A) / (B - e * n) if keep_all else 0
        return _path(
            **parameters,
            full=keep_all,
            s_s=float(storage),
            s_c=float(compute),
            consumption_share=float(1 - storage - compute),
            shadow=float(q),
        )

    try:
        return {
            "parameters": parameters,
            "paper_full_rates": {"s_s": float(ss), "s_c": float(sc)},
            **path(full),
            "alpha_threshold": float(threshold),
            "kkt_candidate": path(alpha <= threshold),
        }
    except (ArithmeticError, ValueError) as exc:
        raise SpecError(
            "numeric_range", "parameters", "Growth path outside reliable numeric range."
        ) from exc


def _path(
    *,
    n: float,
    rho: float,
    delta: float,
    eta: float,
    beta: float,
    alpha: float,
    full: bool,
    s_s: float,
    s_c: float,
    consumption_share: float,
    shadow: float,
) -> dict:
    # On the D = K_s path, K_i / Y = s_i / (n + δ). Solve the production
    # function in logarithms before checking the level equations independently.
    z = n + delta
    e, f = eta * beta, (1 - eta) * beta
    log_y = (e * log(s_s / z) + f * log(s_c / z)) / (1 - beta)
    y = exp(log_y)
    I_s, I_c = s_s * y, s_c * y
    D = K_s = I_s / z
    K_c = I_c / z
    d, c = alpha * y, consumption_share * y
    if min(y, I_s, I_c, K_s, K_c, d) <= 0:
        raise ArithmeticError
    retention = n * D / d
    residuals = {
        "consumption_domain_A10": max(0.0, -consumption_share),
        "resource_A11": (c + I_s + I_c) / y - 1,
        "production_A11": (D**eta * K_c ** (1 - eta)) ** beta / y - 1,
        "storage_A12": (n * K_s + delta * K_s) / I_s - 1,
        "compute_A13": (n * K_c + delta * K_c) / I_c - 1,
        "generation_A14": d / (alpha * y) - 1,
        "stock_limit_A15": max(0.0, D / K_s - 1),
        "flow_limit_A16": max(0.0, n * D / min(n * K_s, d) - 1),
    }
    residual = max(map(abs, residuals.values()))
    feasible = c > 0 and residual <= TOL

    # Additional necessary conditions on D = K_s. The multiplier on
    # I_s <= αY + δK_s is measured in units of marginal consumption utility.
    A, B = z + rho, n + rho
    premium = 1 + alpha * shadow
    kkt = {
        "storage": (A + B * shadow) * K_s / y - premium * e,
        "compute": A * K_c / y - premium * f,
        "complementarity": shadow * (1 - retention) / max(1.0, abs(shadow)),
        "nonnegative_multiplier": max(0.0, -shadow),
    }
    kkt_residual = max(map(abs, kkt.values()))
    utility = log(c) / rho if feasible else None
    if not all(
        map(
            isfinite,
            (
                y,
                c,
                I_s,
                I_c,
                K_s,
                K_c,
                d,
                retention,
                shadow,
                utility or 0,
                *residuals.values(),
                *kkt.values(),
            ),
        )
    ):
        raise ArithmeticError
    return {
        "regime": "full" if full else "partial",
        "growth_rate": n,
        "s_s": s_s,
        "s_c": s_c,
        "consumption_share": consumption_share,
        "retention": retention,
        "y": y,
        "c": c,
        "I_s": I_s,
        "I_c": I_c,
        "K_s": K_s,
        "K_c": K_c,
        "D": D,
        "d": d,
        "utility": utility,
        "residuals": residuals,
        "residual": residual,
        "feasible": feasible,
        "shadow": shadow,
        "kkt_residuals": kkt,
        "kkt_residual": kkt_residual,
        "kkt_consistent": feasible and kkt_residual <= TOL,
    }
