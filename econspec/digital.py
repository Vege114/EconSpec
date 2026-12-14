"""Four-way labor allocation in appendix VII and figure 9 of Xie et al. (2026)."""

from __future__ import annotations

from math import exp, isfinite, log, log1p

from .data_compute import TOL, Parameters, logit_root, number, sigmoid, storage
from .model import SpecError


def _intensity(value: float, name: str) -> float:
    result = number(value, name)
    if not 0 < result <= 1:
        raise SpecError("invalid_parameter", name, "Use a digital intensity in (0, 1].")
    return result


def solve_digital(
    p: Parameters,
    regime: str,
    intensity: float,
    *,
    beta2: float = 0.5,
    literal: bool = False,
) -> dict[str, float]:
    """Solve with production intensity β₁ and innovation intensity β₂.

    The default follows the marginal revenue equations. Set literal=True to
    omit the production labor markup factor as printed in the market proposition.
    W_chart is a separate diagnostic and never affects the allocation or W.
    """
    if regime not in ("planner", "market"):
        raise SpecError("invalid_regime", "regime", "Use 'planner' or 'market'.")
    if not isinstance(literal, bool):
        raise SpecError("invalid_parameter", "literal", "Use a Boolean.")
    u = _intensity(intensity, "intensity")
    b = _intensity(beta2, "beta2")
    try:
        result = _allocation(p, regime == "market", u, b, literal)
        if (
            not all(map(isfinite, result.values()))
            or result["c"] <= 0
            or not 0 < result["kappa"] < 1
            or result["residual"] > TOL
        ):
            raise ArithmeticError
        return result
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise SpecError(
            "numeric_range", "model.parameters", "Digital solution outside reliable numeric range."
        ) from exc


def _allocation(p: Parameters, market: bool, u: float, b: float, literal: bool) -> dict[str, float]:
    gamma_prime = 1 / (p.gamma - 1) + u * p.eta1
    alpha = 1 / p.gamma if market else gamma_prime
    beta = (p.gamma - 1) / p.gamma if market else 1.0
    # Elasticities of ΔN with respect to shared data, computing and direct labor.
    ed, ec, el = b * p.eta2, b * (1 - p.eta2), 1 - b
    production = beta * u * (1 - p.eta1)
    employment = (1.0 if literal else beta) * (1 - u)

    def factors(r: float) -> tuple[float, float]:
        a = beta * u * p.eta1 + alpha * r * ed
        other = production + employment + alpha * r * (ec + el)
        s = storage(p, a, other)
        return s, other / (1 - s)

    # r = ΔN / (N + ΔN). Factor r out of K_c2 and L_2 to discard the
    # zero-innovation root without dividing by a tiny allocation.
    constant = (p.theta - 1) * log(p.N) + ec * log(ec / p.chi_c)
    if el:
        constant += el * log(el)

    def fixed_point(t: float) -> float:
        s, wage = factors(sigmoid(t))
        return (
            log1p(exp(t))
            - ed * log1p(exp(-t))
            - constant
            - ed * log(s / p.chi_s)
            - (ec + el) * log(alpha / wage)
        )

    t = logit_root(fixed_point)
    r = sigmoid(t)
    s, wage = factors(r)
    d = s / p.chi_s
    L1, L2 = employment / wage, alpha * r * el / wage
    K1, K2 = production / (wage * p.chi_c), alpha * r * ec / (wage * p.chi_c)
    Lc = p.chi_c * (K1 + K2)
    knowledge = p.N**p.theta * d**ed * K2**ec
    delta = knowledge * L2**el
    # Re-evaluate the innovation fraction from the production function.
    innovation = alpha * delta / (p.N + delta)
    privacy = -0.5 * p.phi * d**2
    production_log = u * (p.eta1 * log(d) + (1 - p.eta1) * log(K1))
    if u < 1:
        production_log += (1 - u) * log(L1)
    log_c = gamma_prime * log(p.N + delta) + production_log

    # The chart is consistent with substituting 1−η₂ for 1−β₂ *only*
    # when evaluating welfare. This hypothesis is not uniquely identified.
    delta_chart = knowledge * L2 ** (1 - p.eta2)
    W_chart = gamma_prime * log(p.N + delta_chart) + production_log + privacy
    residual = max(
        abs(s + Lc + L1 + L2 - 1),
        abs(t + log(p.N) - log(delta)),
        abs(wage * s - beta * u * p.eta1 - innovation * ed + p.phi * d**2),
        abs(wage * p.chi_c * K1 - production),
        abs(wage * p.chi_c * K2 - innovation * ec),
        abs(wage * L1 - employment),
        abs(wage * L2 - innovation * el),
    )
    return {
        "beta1": u,
        "beta2": b,
        "Gamma_prime": gamma_prime,
        "L_1": L1,
        "L_2": L2,
        "L_s": s,
        "L_c": Lc,
        "d": d,
        "K_c": K1 + K2,
        "K_c1": K1,
        "K_c2": K2,
        "kappa": K2 / (K1 + K2),
        "delta_N": delta,
        "log_c": log_c,
        "c": exp(log_c),
        "privacy": privacy,
        "W": log_c + privacy,
        "delta_N_chart": delta_chart,
        "W_chart": W_chart,
        "production_wedge": wage * L1 - beta * (1 - u),
        "residual": residual,
    }
