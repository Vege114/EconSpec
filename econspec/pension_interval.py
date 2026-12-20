"""Outward-rounded welfare bounds for the cohort born when PAYG changes.

A box covers all capital shares in a closed interval. No sampled equilibrium
or floating-point proposal is used. See docs/pension-interval.md.
"""

from collections import deque
from fractions import Fraction

from . import olg
from .enclosures import _I, _NEAR, ONE, PRECISION, ZERO
from .model import SpecError, rational

MAX_LEAVES = 256
MAX_DEPTH = 24
ITERATIONS = 14


def _exp(x: _I) -> _I:
    # Decimal.exp is correctly rounded to nearest. Widen each monotone
    # endpoint by one representable value, as for ln in enclosures.py.
    return _I(
        _NEAR.next_minus(_NEAR.exp(x.lo)),
        _NEAR.next_plus(_NEAR.exp(x.hi)),
    )


def _case(m, a, tax, *, derivative):
    """Bound log capital, normalized lifetime welfare and its total derivative."""
    A, beta = _I.exact(m.productivity), _I.exact(m.beta)
    B, D = (ONE - a) * A, a * A
    q = _I.exact(1 - m.depreciation)
    L = _I.exact(m.initial_capital).ln()
    C = ONE + beta
    nu = _I.exact(m.beta / (1 + m.beta))
    levy, take = _I.exact(tax) * B, _I.exact(1 - tax)
    log_h = (_I.exact(m.beta / (1 + m.population_growth)) * take * B).ln() + a * L

    # At the solution, l = log H - log(C + t). Initially 0 <= t <= levy / D.
    # Each intersection thus retains all exact positive roots over the box.
    capital = log_h - (C + _I(ZERO.lo, (levy / D).hi)).ln()
    for _ in range(ITERATIONS):
        power = q * _exp((ONE - a) * capital)
        t = levy / (D + power)
        refined = capital.cap(log_h - (C + t).ln())
        if refined == capital:
            break
        capital = refined
    xpow = _exp((ONE - a) * capital)
    z = q * xpow
    t = levy / (D + z)
    gross = q + D / xpow
    # Euler gives c_old = beta*R*c_young. Common log wage and beta terms
    # cancel between the two tax rates.
    value = (take * (ONE + t) / (C + t)).ln() + nu * gross.ln()
    if not derivative:
        return value, None, None

    # The logarithmic elasticity of t is only used multiplied by t, so the
    # formulas below extend to zero contributions by continuity.
    p = (ONE - D / (D + z)).cap(z / (D + z))
    d = ONE - p
    rho = (ONE - C / (C + t)).cap(t / (C + t))
    h = L - ONE / (ONE - a)
    b = p * capital - ONE / (ONE - a) - d / a
    slope = (h - rho * b) / (ONE - rho * p * (ONE - a))
    log_t_prime = b - p * (ONE - a) * slope
    log_r_prime = d * (ONE / a + capital - (ONE - a) * slope)
    sensitivity = t * beta / ((ONE + t) * (C + t))
    return value, sensitivity * log_t_prime + nu * log_r_prime, _exp(capital)


def _bound(m, lo, hi):
    if m.payroll_tax == m.baseline_tax:
        return {"sign": "zero", "consumption_equivalent": ["0", "0"]}
    a = _I(_I.exact(lo).lo, _I.exact(hi).hi)
    mid = _I.exact((lo + hi) / 2)
    base, db, kb = _case(m, a, m.baseline_tax, derivative=True)
    policy, dp, kp = _case(m, a, m.payroll_tax, derivative=True)
    centre = (
        _case(m, mid, m.payroll_tax, derivative=False)[0]
        - _case(m, mid, m.baseline_tax, derivative=False)[0]
    )
    slope = dp - db
    # Both the direct enclosure and the mean-value enclosure hold uniformly.
    log_ratio = (policy - base).cap(centre + (a - mid) * slope)
    effect = _exp(log_ratio) - ONE
    return {
        "sign": "positive" if effect.lo > 0 else "negative" if effect.hi < 0 else "unresolved",
        "consumption_equivalent": effect.pair(),
        "capital": {"baseline": kb.pair(), "policy": kp.pair()},
        "log_ratio_at_midpoint": centre.pair(),
        "log_ratio_derivative": slope.pair(),
    }


def enclose(model: dict, lower: Fraction, upper: Fraction, *, max_leaves: int = 128) -> dict:
    """Split unresolved alpha boxes breadth-first and keep every leaf, including failures."""
    m = olg.parse(model)
    left, right = rational(lower, "lower"), rational(upper, "upper")
    if not 0 < left < right < 1:
        raise SpecError("invalid_interval", "alpha", "Require 0 < lower < upper < 1.")
    if type(max_leaves) is not int or not 1 <= max_leaves <= MAX_LEAVES:
        raise SpecError("work_limit", "max_leaves", f"Use 1 to {MAX_LEAVES} leaves.")

    pending = deque([(left, right, 0)])
    leaves = []
    counts = dict.fromkeys(("positive", "negative", "zero", "unresolved"), 0)
    while pending:
        lo, hi, depth = pending.popleft()
        try:
            row = _bound(m, lo, hi)
        except ArithmeticError:
            row = {"sign": "unresolved", "consumption_equivalent": None, "reason": "arithmetic"}
        if row["sign"] == "unresolved":
            if depth < MAX_DEPTH and len(leaves) + len(pending) + 2 <= max_leaves:
                mid = (lo + hi) / 2
                pending.extend(((lo, mid, depth + 1), (mid, hi, depth + 1)))
                continue
            row["limit"] = "max_depth" if depth == MAX_DEPTH else "max_leaves"
        counts[row["sign"]] += 1
        leaves.append({"lower": str(lo), "upper": str(hi), **row})

    leaves.sort(key=lambda r: Fraction(r["lower"]))
    unresolved = []
    cursor = left
    width = Fraction(0)
    for leaf in leaves:
        lo, hi = Fraction(leaf["lower"]), Fraction(leaf["upper"])
        if cursor != lo or not lo < hi <= right:
            raise SpecError("invalid_cover", "alpha", "Discontinuous interval partition.")
        cursor = hi
        if leaf["sign"] == "unresolved":
            width += hi - lo
            if unresolved and leaf["lower"] == unresolved[-1]["upper"]:
                unresolved[-1]["upper"] = leaf["upper"]
            else:
                unresolved.append({"lower": leaf["lower"], "upper": leaf["upper"]})
    if cursor != right:
        raise SpecError("invalid_cover", "alpha", "Incomplete interval partition.")
    return {
        "scope": "birth_zero_alpha",
        "parameter": "alpha",
        "metric": "consumption_equivalent",
        "range": [str(left), str(right)],
        "status": "partial" if unresolved else "complete",
        "coverage": True,
        "counts": counts,
        "certified_fraction": str(1 - width / (right - left)),
        "unresolved_intervals": unresolved,
        "leaves": leaves,
        "method": {
            "arithmetic": "outward_decimal",
            "precision": PRECISION,
            "max_leaves": max_leaves,
            "max_depth": MAX_DEPTH,
            "iterations": ITERATIONS,
        },
        "uniqueness_proved": False,
        "lean_checked": False,
    }
