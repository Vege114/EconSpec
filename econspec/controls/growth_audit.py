"""Short-run independent controls for the knowledge-economy examples.

Enumerate issuance calendars. Shoot forward in consumption levels between
issuance dates. Value claims from all future rents and solve the household's
relaxed present-value problem. No imports from the model or its solver.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from pathlib import Path

SCENARIOS = ("candidate", "baseline", "permanent", "temporary", "announced", "corrective")
MAX_PREFIX = 8
TOL = 1e-9


@dataclass(frozen=True)
class _Inputs:
    beta: float
    sigma: float
    alpha: float
    A: float
    xi: float
    survival: float
    K0: float
    periods: int
    taxes: tuple[float, ...]  # Last entry repeats forever.

    @property
    def rent(self):
        return self.alpha * self.A

    @property
    def T(self):
        return len(self.taxes) - 1

    def cap(self, t):
        return (1 - self.taxes[t]) / self.xi


def _inputs(spec, case):
    if case not in SCENARIOS or spec["kind"] != "growth.knowledge_compute":
        raise ValueError("Expected a knowledge-economy fixture and a known scenario.")
    raw = spec["parameters"]
    policy = spec["policy"]

    def num(x):
        return float(Fraction(str(x)))

    beta, sigma, alpha, A, xi, delta, K0 = (
        num(raw[k])
        for k in (
            "beta",
            "sigma",
            "alpha",
            "productivity",
            "innovation_efficiency",
            "depreciation",
            "initial_knowledge",
        )
    )
    timing = policy.get("timing", "announced_temporary") if case == "candidate" else case
    rate = num(policy["rate"])
    delay, duration = policy["delay"], policy["duration"]
    if not (
        0 < alpha < 1
        and 0 < beta < 1
        and min(sigma, A, xi, K0) > 0
        and 0 <= delta <= 1
        and 0 <= rate < 1
    ):
        raise ValueError("Invalid calibration.")
    if (
        type(delay) is not int
        or type(duration) is not int
        or not 0 <= delay < 80
        or not 1 <= duration < 80
    ):
        raise ValueError("Invalid policy dates.")
    taxes = {
        "baseline": (0.0,),
        "permanent": (rate,),
        "announced": (0.0,) * delay + (rate,),
        "temporary": (rate,) * duration + (0.0,),
        "announced_temporary": (0.0,) * delay + (rate,) * duration + (0.0,),
        "corrective": (1 - alpha,),
    }[timing]
    if not any(taxes):
        taxes = (0.0,)
    periods = spec["periods"]
    if (
        type(periods) is not int
        or not max(2, len(taxes)) <= periods <= 80
        or len(taxes) > MAX_PREFIX + 1
    ):
        raise ValueError("Display the terminal regime and use a transition of at most eight dates.")
    return _Inputs(beta, sigma, alpha, A, xi, 1 - delta, K0, periods, taxes)


def _tail(m):
    """Clear the asset market by bisection in the share of output reinvested."""
    b, w, s = m.beta, m.survival, m.sigma

    def growth(share):
        return w + m.xi * m.A * share

    def gap(share):
        price = m.cap(m.T)
        return price * growth(share) ** s - b * (m.rent + w * price)

    if gap(1) <= 0:
        raise ArithmeticError("No positive consumption in the balanced tail.")
    if gap(0) >= 0:
        share = 0.0
    else:
        low, high = 0.0, 1.0
        for _ in range(70):
            mid = (low + high) / 2
            if gap(mid) > 0:
                high = mid
            else:
                low = mid
        share = (low + high) / 2
    g = growth(share)
    if not g > 0 or b * g ** (1 - s) >= 1:
        raise ArithmeticError("The utility tail is not finite.")
    # A patent issued at T starts paying at T+1. The surviving fraction is w.
    # Sum its rents, independently of replacement cost.
    price = m.rent * b * g ** (-s) / (1 - w * b * g ** (-s))
    if share and abs(price / m.cap(m.T) - 1) > TOL:
        raise ArithmeticError("Tail rental valuation is too sensitive at this precision.")
    return share, g, price


def _shoot(m, mask, share, tail_price):
    """Forward propagation under one hypothesized set of positive issue dates."""
    b, w, s = m.beta, m.survival, m.sigma
    if not w and not all(mask):
        return None
    first = next((t for t, active in enumerate(mask) if active), None)

    def trace(first_consumption):
        levels = []
        K = m.K0
        last = None
        for t in range(m.T + 1):
            Y = m.A * K
            if t < m.T and not mask[t]:
                C = Y
            elif last is None:
                C = Y * (1 - share) if t == m.T else first_consumption
            else:
                # Deliverables on the last newly issued patent consist of
                # intervening rents, then a rent and a sale at date t.
                interim = math.fsum(
                    b ** (u - last) * w ** (u - last - 1) * m.rent * levels[u][1] ** (-s)
                    for u in range(last + 1, t)
                )
                due = m.cap(last) * levels[last][1] ** (-s) - interim
                if due <= 0:
                    return None
                p = tail_price if t == m.T else m.cap(t)
                C = (b ** (t - last) * w ** (t - last - 1) * (m.rent + w * p) / due) ** (1 / s)
            if t == m.T:
                target = (1 - share) * Y
                return C / target - 1, [*levels, (K, target)]
            if mask[t]:
                if C >= Y:
                    return None
                last = t
            levels.append((K, C))
            K = w * K + m.xi * (Y - C)
        raise AssertionError("Missing tail")

    if first is None:
        return trace(None)[1]
    lo, hi = 0.0, m.A * m.K0 * w**first
    best = None
    for _ in range(65):
        c = (lo + hi) / 2
        if c == lo or c == hi:
            break
        trial = trace(c)
        if trial is not None and (best is None or abs(trial[0]) < abs(best[0])):
            best = trial
        # Higher initial consumption lowers subsequent knowledge. It raises
        # the required next active-date consumption or violates feasibility.
        if trial is None or trial[0] > 0:
            hi = c
        else:
            lo = c
    if best is None or abs(best[0]) > TOL:
        return None
    return best[1]


def _values(m, levels, g, tail_price):
    """Present value of every remaining rent, even at dates without issuance."""
    b, w, s, T = m.beta, m.survival, m.sigma, m.T
    prices = []
    for t, (_, c) in enumerate(levels[:-1]):
        prefix = math.fsum(
            b ** (u - t) * w ** (u - t - 1) * m.rent * (c / levels[u][1]) ** s
            for u in range(t + 1, T)
        )
        last = b ** (T - t) * w ** (T - t - 1) * m.rent * (c / levels[T][1]) ** s
        prices.append(prefix + last / (1 - b * w * g ** (-s)))
    return [*prices, tail_price]


def _admissible(m, mask, levels, prices):
    for t, p in enumerate(prices):
        cap = m.cap(t)
        if not 0 < p <= cap * (1 + TOL):
            return False
        if t < m.T and mask[t]:
            k, c = levels[t]
            if abs(p / cap - 1) > TOL or c >= m.A * k:
                return False
    return True


def _household(m, levels, prices, g):
    """A complete dated-goods relaxation of the household's trading problem."""
    b, s, w = m.beta, m.sigma, m.survival
    dated = [1.0]
    for t, p in enumerate(prices[:-1]):
        dated.append(dated[-1] * p / (m.rent + w * prices[t + 1]))
    tail_step = prices[-1] / (m.rent + w * prices[-1])
    next_ratio = (b / tail_step) ** (1 / s)
    if max(g, next_ratio) * tail_step >= 1:
        raise ArithmeticError("Dated goods have infinite present value.")

    def total(seq, factor):
        return math.fsum(p * x for p, x in zip(dated[:-1], seq[:-1])) + dated[-1] * seq[-1] / (
            1 - factor * tail_step
        )

    labor_net = [
        (1 - m.alpha) * m.A * k - rate * (m.A * k - c) for (k, c), rate in zip(levels, m.taxes)
    ]
    wealth = (m.rent + w * prices[0]) * m.K0 + total(labor_net, g)
    expenditure = total([c for _, c in levels], g)
    shape = [(b**t / p) ** (1 / s) for t, p in enumerate(dated)]
    c0 = wealth / total(shape, next_ratio)
    error = max(abs((c0 * h) / c - 1) for h, (_, c) in zip(shape, levels))
    if s == 1:
        # Uniformly price a lifetime of log consumption at the computed
        # state prices. Sum log prices on the geometric tail analytically.
        mass = math.fsum(b**t * math.log(p) for t, p in enumerate(dated[:-1]))
        mass += b**m.T * (math.log(dated[-1]) / (1 - b) + b * math.log(tail_step) / (1 - b) ** 2)
        W = math.log(c0) / (1 - b) + b * math.log(b) / (1 - b) ** 2 - mass
        ce = math.exp((1 - b) * W)
    elif abs(1 - s) < 1e-4:
        # Near log utility, sum changes in the normalized expenditure index
        # instead of subtracting two nearly equal present values.
        a = 1 - s
        extra = math.fsum(b**t * math.expm1(a * math.log(x)) for t, x in enumerate(shape[:-1]))
        gain = b * math.expm1(a * math.log(next_ratio))
        last = math.expm1(a * math.log(shape[-1]))
        extra += b**m.T * (last + gain / (1 - b)) / (1 - b - gain)
        log_ce = math.log(c0) + math.log1p((1 - b) * extra) / a
        ce = math.exp(log_ce)
        W = math.expm1(a * log_ce) / (a * (1 - b))
    else:
        power = wealth * c0 ** (-s)
        W = (power - 1 / (1 - b)) / (1 - s)
        ce = ((1 - b) * power) ** (1 / (1 - s))
    return {
        "W": W,
        "equivalent_consumption": ce,
        "lifetime_wealth": wealth,
        "initial_demand": c0,
        "present_value_gap": abs(expenditure / wealth - 1),
        "demand_error": error,
    }


def audit(spec: dict, case: str = "candidate") -> dict:
    """Enumerate a short prefix and return the unique numerically admissible plan."""
    m = _inputs(spec, case)
    share, g, p_tail = _tail(m)
    solutions = []
    for mask in product((False, True), repeat=m.T):
        levels = _shoot(m, mask, share, p_tail)
        if levels is None:
            continue
        prices = _values(m, levels, g, p_tail)
        if _admissible(m, mask, levels, prices):
            solutions.append((mask, levels, prices))
    if len(solutions) != 1:
        raise ArithmeticError(
            f"Found {len(solutions)} admissible calendars at the audit precision."
        )
    mask, levels, prices = solutions[0]
    household = _household(m, levels, prices, g)
    if (
        not all(map(math.isfinite, household.values()))
        or max(household["present_value_gap"], household["demand_error"]) > TOL
    ):
        raise ArithmeticError("The lifetime household check failed.")
    path = []
    for t in range(m.periods):
        if t < m.T:
            k, c = levels[t]
            active = mask[t]
            rate, price = m.taxes[t], prices[t]
        else:
            k, c = (x * g ** (t - m.T) for x in levels[-1])
            active = share > 0
            rate, price = m.taxes[-1], p_tail
        path.append(
            {
                "t": t,
                "knowledge": k,
                "consumption": c,
                "innovation_compute": m.A * k - c if t < m.T else share * m.A * k,
                "asset_price": price,
                "rate": rate,
                "branch": "active" if active else "idle",
            }
        )
    return {
        "case": case,
        "calendars": 2**m.T,
        "tail_start": m.T,
        "growth_factor": g,
        "long_run_growth": g - 1,
        "path": path,
        **household,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Enumerate short knowledge-investment calendars.")
    parser.add_argument("model", type=Path)
    parser.add_argument("--case", choices=SCENARIOS, default="candidate")
    args = parser.parse_args()
    raw = json.loads(args.model.read_text(encoding="utf-8"))
    print(json.dumps(audit(raw, args.case), indent=2, allow_nan=False))
