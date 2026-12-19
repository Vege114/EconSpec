"""Appendix II of Xie, Wei & Li (2026) — data resale and Table 3.

Solve the *displayed equations* branch by branch.  Corner price inequalities
are independent checks.  No published outcomes enter the root finder.
"""

from __future__ import annotations

from math import exp, isclose, isfinite, log, tanh

from .data_compute import METRICS, TOL, Parameters, bisect_zero, number, solve, storage, weights
from .model import SpecError

_BRANCHES = ("production", "mixed", "innovation", "protected")


def _shares(p: Parameters) -> tuple[float, float, float]:
    q, beta = weights(p, "market")
    return q, beta * p.eta1, beta * (1 - p.eta1)


def _mixed_identity(p: Parameters, kappa: float, delta: float) -> dict:
    """Eliminate ψ between the last two mixed equations, without using D."""
    q, _, B = _shares(p)
    b = p.eta2

    def left(k: float) -> float:
        return B * k / ((1 - b) * (1 - k))

    def right(dn: float) -> float:
        return q * dn / (p.N + (1 - b) * dn)

    # Both sides increase in their own argument. These are bounds assuming
    # independent rounding of κ and ΔN to four places as in Table 3.
    h = 0.00005
    low = left(max(0.0, kappa - h))
    high = left(kappa + h) if kappa + h < 1 else None
    right_range = [right(max(0.0, delta - h)), right(delta + h)]
    return {
        "left": left(kappa),
        "right": right(delta),
        "gap": left(kappa) - right(delta),
        "left_range": [low, high],
        "right_range": right_range,
        "rounding_compatible": low <= right_range[1] and (high is None or right_range[0] <= high),
    }


def audit_row(p: Parameters, branch: str, row: dict) -> dict:
    """Recompute equalities and corner tests from a printed or computed row.

    A missing mixed ψ is deduced from (8), never fitted to the FOCs.
    Production and innovation margins are dimensionless and must be positive
    for the respective *strict* price inequalities. See docs/resale.md.
    """
    if branch not in _BRANCHES:
        raise SpecError("unknown_branch", "resale.branch", "未知的数据转售分支。")
    try:
        result = _audit(p, branch, row)
        if not all(map(isfinite, result["residuals"].values())):
            raise ValueError
        return result
    except SpecError:
        raise
    except (TypeError, ValueError, ArithmeticError, KeyError) as exc:
        raise SpecError("invalid_row", "resale.row", "请提供可行的表 3 七项指标。") from exc


def _audit(p: Parameters, branch: str, row: dict) -> dict:
    d, K, k, dn, log_c, privacy, W = (number(row[key], f"resale.row.{key}") for key in METRICS)
    s = p.chi_s * d
    if not (0 < s < 1 and K > 0 and 0 <= k < 1 and dn >= 0):
        raise ValueError
    if branch == "mixed" and (k == 0 or dn == 0):
        raise ValueError
    q, A, B = _shares(p)
    b = p.eta2
    r = dn / (p.N + dn)
    K1, K2 = (1 - k) * K, k * K
    # D₂ is innovator input. With protection *both* sectors get all the data,
    # so no exclusive allocation fraction ψ is defined for that column.
    if branch == "mixed":
        if row.get("psi") is not None:
            psi = number(row["psi"], "resale.row.psi")
            if not 0 < psi < 1:
                raise ValueError
        else:
            psi = exp((log(dn) - p.theta * log(p.N) - (1 - b) * log(K2)) / b - log(d))
    else:
        psi = {"production": 0.0, "innovation": 1.0, "protected": None}[branch]
    D2 = d if psi is None else psi * d
    P = q if psi is None else q + A * psi  # π₁ divided by revenue per variety
    u = r * P
    data_revenue = {
        "production": A,
        "mixed": A,
        "innovation": b * u,
        "protected": A + b * u,
    }[branch]
    # Keep all equations defined at κ = 0. Scale the first equation by s
    # and the allocation equation by κ(1−κ).
    errors = {
        "labor": s + p.chi_c * K - 1,
        "storage": data_revenue - s * (B + (1 - b) * u) / (1 - s) - p.phi * d**2,
        "compute": B * k - (1 - b) * u * (1 - k),
        "knowledge": dn - p.N**p.theta * D2**b * K2 ** (1 - b),
        "log_c": log_c - (p.Gamma * log(p.N + dn) + p.eta1 * log(d) + (1 - p.eta1) * log(K1)),
        "privacy": privacy + 0.5 * p.phi * d**2,
        "welfare": W - log_c - privacy,
        "budget": 1 - B / (p.chi_c * K1) - P * (1 - r) - p.phi * d**2,
    }
    extra = {}
    if branch == "production":
        errors["storage"] = A - s * B / (1 - s) - p.phi * d**2
        errors["compute"] = k
        # At the highest admissible innovation data price, how much value
        # does a cost-minimizing entrant earn per unit of expenditure?
        ratio = q * p.N ** (p.theta - 1) * (b * d / A) ** b * ((1 - b) * K / B) ** (1 - b)
        extra["entry_ratio"] = ratio
        margin = 1 - ratio
        # A strict corner requires a price gap distinguishable from a tie.
        passed = margin > 0 and not isclose(ratio, 1.0, rel_tol=TOL)
        note = (
            "存在满足严格价差且可阻止进入的数据价格。"
            if passed
            else "给定价格下若可同时购买两种投入，严格价差不足以阻止进入。此列依赖文中所述的交易协调限制。"
        )
    elif branch == "mixed":
        margin = A * psi - b * u
        errors["data_price"] = margin
        passed = 0 < psi < 1 and A * psi > 0 and isclose(A * psi, b * u, rel_tol=TOL)
        extra["mixed_identity"] = _mixed_identity(p, k, dn)
        extra["implied_profit_share"] = extra["mixed_identity"]["left"] / r
        note = "两部门的边际数据收入相等。" if passed else "代入后两部门的边际数据收入未配平。"
    elif branch == "innovation":
        # No direct purchase by producers requires M p_D1 d/c ≥ A.
        # The intermediary requires M p_D1 < p_D2, where p_D2 d/c = b u.
        margin = b * u - A
        passed = margin > 0 and not isclose(b * u, A, rel_tol=TOL)
        note = (
            "存在与生产商零直接购买相容的严格价差。"
            if passed
            else "中介要求的严格价差与式（A.1）中生产商零直接购买的边际条件不相容。"
        )
    else:
        margin, passed = None, None
        note = "数据权保护列沿用基准市场解，两部门均获完整数据。"
    if branch in ("production", "innovation") and margin > 0 and not passed:
        note = "价差在相对容差范围内，无法确认严格价差。"
    return {
        "psi": psi,
        "D1": d if psi is None else (1 - psi) * d,
        "D2": D2,
        "profit_share": P,
        "residual": max(map(abs, errors.values())),
        "residuals": errors,
        "price_margin": margin,
        "price_test_passed": passed,
        "note": note,
        **extra,
    }


def _innovation_value(p: Parameters, mixed: bool) -> float | None:
    """Solve for u = ΔN π₁ / c after dividing out the spurious zero root."""
    q, A, B = _shares(p)
    b = p.eta2
    e = 1 - b

    def gap(u: float) -> float:
        # ΔN = N u / z.  After cancellation, x = D₂/u and y = Kc₂/u.
        z = e * (q / e - u) if mixed else q + A - u
        if z <= 0:
            return -1.0
        compute = B + e * u
        if mixed:
            s = storage(p, A, compute)
            x = b * s / (A * p.chi_s)
        elif u == 0:
            # Continuous limit as s/u → b/B.
            s, x = 0.0, b / (B * p.chi_s)
        else:
            s = storage(p, b * u, compute)
            x = s / (u * p.chi_s)
        y = e * (1 - s) / (compute * p.chi_c)
        # tanh keeps the logarithmic discrepancy bounded, including at z = 0.
        return tanh(log(z) + (p.theta - 1) * log(p.N) + b * log(x) + e * log(y))

    upper = min(A / b, q / e) if mixed else q + A
    # The continuous function is decreasing. Endpoints are not interior
    # candidates, including the mixed solution with ψ = 1.
    if gap(0) <= 1e-14 or gap(upper) >= -1e-14:
        return None
    root = bisect_zero(gap, 0.0, upper)
    if not 0 < root < upper:
        raise ArithmeticError
    return root


def _candidate(p: Parameters, branch: str) -> dict:
    if branch == "protected":
        row = solve(p, "market")
    else:
        _, A, B = _shares(p)
        b = p.eta2
        u = 0.0 if branch == "production" else _innovation_value(p, branch == "mixed")
        if u is None:
            return {
                **dict.fromkeys(METRICS),
                "available": False,
                "psi": None,
                "residual": None,
                "residuals": {},
                "price_margin": None,
                "price_test_passed": None,
                "note": "该组参数下未找到此分支要求的严格正内点解。",
            }
        compute = B + (1 - b) * u
        k = (1 - b) * u / compute
        psi = 1.0 if branch == "innovation" else b * u / A
        s = storage(p, b * u if branch == "innovation" else A, compute)
        d, K = s / p.chi_s, (1 - s) / p.chi_c
        K1, K2 = (1 - k) * K, k * K
        dn = p.N**p.theta * (d * psi) ** b * K2 ** (1 - b)
        log_c = p.Gamma * log(p.N + dn) + p.eta1 * log(d) + (1 - p.eta1) * log(K1)
        privacy = -0.5 * p.phi * d**2
        row = {
            "L_s": s,
            "L_c": 1 - s,
            "d": d,
            "K_c": K,
            "K_c1": K1,
            "K_c2": K2,
            "kappa": k,
            "psi": psi,
            "delta_N": dn,
            "log_c": log_c,
            "c": exp(log_c),
            "privacy": privacy,
            "W": log_c + privacy,
        }
    checks = _audit(p, branch, row)
    if (
        not all(map(isfinite, row.values()))
        or not all(map(isfinite, checks["residuals"].values()))
        or checks["residual"] > TOL
        or row["c"] <= 0
    ):
        raise ArithmeticError
    return {**row, "available": True, **checks}


def solve_all(p: Parameters) -> dict[str, dict]:
    """Return the four Table 3 candidates and their separate price tests."""
    try:
        return {branch: _candidate(p, branch) for branch in _BRANCHES}
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise SpecError(
            "numeric_range", "model.parameters", "数据转售分支超出可靠的浮点计算范围。"
        ) from exc
