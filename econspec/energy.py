"""Energy-constrained market in section IV(9), with explicit rent accounting."""

from __future__ import annotations

from math import exp, inf, isfinite, log

from .data_compute import TOL, Parameters, bisect_zero, number, solve, storage, weights
from .model import SpecError


def _quantities(p: Parameters, s: float, k: float) -> dict[str, float]:
    d, K = s / p.chi_s, (1 - s) / p.chi_c
    K1, K2 = K * (1 - k), K * k
    n = p.N**p.theta * d**p.eta2 * K2 ** (1 - p.eta2)
    y = d**p.eta1 * (K1 / (p.N + n)) ** (1 - p.eta1)
    return {
        "L_s": s,
        "L_c": 1 - s,
        "K_c": K,
        "K_c1": K1,
        "K_c2": K2,
        "d": d,
        "kappa": k,
        "delta_N": n,
        "Y_v": y,
    }


def _at_margin(p: Parameters, beta: float) -> dict[str, float]:
    """Fix the producer margin β = ρ − ε p_e/p_v, solve the entrant's FOC."""
    q, rho = weights(p, "market")
    z = rho - beta

    def allocation(u: float) -> dict[str, float]:
        # u = ΔN (π₁ − ε p_e)/c is the expenditure share of innovation inputs.
        B = beta * (1 - p.eta1) + u * (1 - p.eta2)
        s = storage(p, beta * p.eta1 + u * p.eta2, B)
        return _quantities(p, s, u * (1 - p.eta2) / B)

    inactive = allocation(0)
    if z >= q * inactive["Y_v"]:
        return inactive

    def gap(log_share: float) -> float:
        # Dividing by r discards the spurious zero solution. As u tends
        # to zero, u/r tends to zero, since η₂ is strictly positive.
        u = q * exp(log_share)
        row = allocation(u)
        n, y = row["delta_N"], row["Y_v"]
        return (u + p.N * (u / n) if n > 0 else 0.0) + z / y - q

    # exp(-750) rounds to zero in double precision.
    u = q * exp(bisect_zero(gap, -750, 0))
    return allocation(u)


def _free_inputs(p: Parameters, cap: float, printed: bool) -> dict[str, float] | None:
    """At φ=0, a severe cap can drive all non-energy input prices to zero.

    The producer then faces ε p_e = ρ p_v. Positive entry needs q y = ρ.
    At the resulting (y, ΔN), minimize labor over s to assess feasibility.
    When two full-employment allocations exist, use the lower-data one.
    """
    y_limit = p.gamma - 1  # ρ/q
    y = min(cap / p.N, y_limit)
    n = max(0.0, cap - p.N * y_limit) / (1 if printed else p.gamma)
    a, b = p.eta1, p.eta2

    def requirements(s: float) -> tuple[float, float]:
        # Invert both technologies for the two compute labor requirements.
        # Saturate far above the unit endowment to avoid overflow near zero.
        d = s / p.chi_s
        L1 = log(p.chi_c * (p.N + n)) + (log(y) - a * log(d)) / (1 - a)
        L2 = log(p.chi_c) + (log(n) - p.theta * log(p.N) - b * log(d)) / (1 - b) if n else -inf
        return exp(min(L1, 300)), exp(min(L2, 300))

    def derivative(s: float) -> float:
        if not s:
            return -1.0
        L1, L2 = requirements(s)
        return s - a / (1 - a) * L1 - b / (1 - b) * L2

    def excess(s: float) -> float:
        return s + sum(requirements(s)) - 1 if s else 1.0

    if derivative(1) <= 0:
        return None
    minimum = bisect_zero(derivative, 0.0, 1.0)
    if excess(minimum) > 1e-13:
        return None
    s = minimum if excess(minimum) >= 0 else bisect_zero(excess, 0.0, minimum)
    L1, L2 = requirements(s)
    return _quantities(p, s, L2 / (L1 + L2))


def _use(p: Parameters, row: dict, epsilon: float, printed: bool) -> float:
    n = row["delta_N"]
    return epsilon * (n + (p.N if printed else p.N + n) * row["Y_v"])


def _allocation(p: Parameters, E: float, epsilon: float, printed: bool) -> tuple[dict, float]:
    _, rho = weights(p, "market")
    base = solve(p, "market")
    if _use(p, base, epsilon, printed) <= E:
        return base, rho
    if p.phi == 0:
        free = _free_inputs(p, E / epsilon, printed)
        if free is not None:
            return free, 0.0

    def excess(beta: float) -> float:
        if beta == 0:
            return -E
        row = base if beta == rho else _at_margin(p, beta)
        return _use(p, row, epsilon, printed) - E

    beta = bisect_zero(excess, 0.0, rho)
    if not 0 < beta < rho:
        raise ArithmeticError
    return _at_margin(p, beta), beta


def _market(p: Parameters, E: float, epsilon: float, printed: bool) -> dict:
    q, rho = weights(p, "market")
    row, beta = _allocation(p, E, epsilon, printed)
    n, y, d = row["delta_N"], row["Y_v"], row["d"]
    K1, K2 = row["K_c1"], row["K_c2"]
    M = p.N + n
    pv = M ** (1 / (p.gamma - 1))
    c = M * pv * y
    t = (rho - beta) * pv
    pe = t / epsilon if epsilon else 0.0
    pi = q * pv * y
    p1 = p.eta1 * beta * pv * y / d
    p2 = p.eta2 * max(0.0, pi - t) * n / d if beta else 0.0
    pc = (1 - p.eta1) * beta * c / K1
    w = pc / p.chi_c
    pd = c * p.phi * d
    use = _use(p, row, epsilon, printed)
    full = _use(p, row, epsilon, False)
    # All firms pay for output in the objective on p. 54. When only N
    # are counted in clearing, account for the extra fee separately.
    rent = pe * use
    extra = t * n * y if printed else 0.0
    income = w + pd * d + p.N * pi + rent
    privacy = -p.phi * d**2 / 2
    log_c = log(c)
    errors = {}

    def check(name: str, left: float, right: float) -> None:
        errors[name] = (left - right) / max(1.0, abs(left), abs(right))

    check("labor", p.chi_s * d + p.chi_c * (K1 + K2), 1)
    check("production", y, d**p.eta1 * (K1 / M) ** (1 - p.eta1))
    check("knowledge", n, p.N**p.theta * d**p.eta2 * K2 ** (1 - p.eta2))
    check("consumption", c, (M * y**rho) ** (1 / rho))
    check("demand", pv, (c / y) ** q)
    check("consumer", pd / c, p.phi * d)
    check("processor", pc, p.chi_c * w)
    check("profit", pi, pv * y - p1 * d - pc * K1 / M - t * y)
    check("producer_data", p1 * d, p.eta1 * (rho * pv - t) * y)
    check("producer_compute", pc * K1 / M, (1 - p.eta1) * (rho * pv - t) * y)
    check("entrant_data", p2 * d, p.eta2 * (pi - t) * n)
    check("entrant_compute", pc * K2, (1 - p.eta2) * (pi - t) * n)
    check("entry_condition", max(0.0, t - pi if n else pi - t), 0)
    check("intermediary", (M * p1 + p2) * d, (w * p.chi_s + pd) * d)
    check("budget", c, income + extra)
    errors["energy"] = ((use if pe else max(E, use)) - E) / max(E, use)
    check("energy_payments", t * (n + M * y), rent + extra)
    if not all(map(isfinite, errors.values())) or max(map(abs, errors.values())) > TOL:
        raise ArithmeticError
    row.update(
        E=E,
        epsilon=epsilon,
        variant="printed" if printed else "all",
        status="slack" if not pe and use < E else ("binding" if n else "no_entry"),
        zero_factor_prices=beta == 0,
        log_c=log_c,
        c=c,
        privacy=privacy,
        W=log_c + privacy,
        p_v=pv,
        pi=pi,
        p_D1=p1,
        p_D2=p2,
        common_data_price_gap=p1 - p2 if n else None,
        p_Kc=pc,
        p_d=pd,
        w=w,
        p_e=pe,
        energy_use=use,
        energy_all=full,
        energy_slack=max(0.0, E - use),
        full_energy_feasible=full <= E * (1 + TOL),
        energy_rent=rent,
        extra_transfer=extra,
        budget_gap_before_transfer=c - income,
        residual=max(map(abs, errors.values())),
        residuals=errors,
    )
    if not all(isfinite(x) for x in row.values() if isinstance(x, float)):
        raise ArithmeticError
    return row


def solve_energy(p: Parameters, *, E: float, epsilon: float, variant: str = "all") -> dict:
    """Market with household energy ownership and free disposal.

    'all' counts every product line. 'printed' counts N lines in energy
    clearing as on p. 54 and rebates the otherwise unassigned payments on
    new lines. See docs/energy.md for the limitations of this interpretation.
    """
    if variant not in ("all", "printed"):
        raise SpecError("invalid_variant", "variant", "Use all or printed.")
    cap = number(E, "E")
    rate = number(epsilon, "epsilon")
    if cap <= 0:
        raise SpecError("invalid_parameter", "E", "Use a positive energy endowment.")
    if rate < 0:
        raise SpecError("invalid_parameter", "epsilon", "Use nonnegative energy intensity.")
    try:
        return _market(p, cap, rate, variant == "printed")
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise SpecError(
            "numeric_range", "model.parameters", "未能在可靠的数值范围内核实能源市场出清。"
        ) from exc
