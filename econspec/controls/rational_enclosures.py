"""Cross-check validated policy boxes using fractions and fixed-point logs.

Only the caller validates the record. This module neither parses untrusted
inputs nor uses the primary interval engine.
"""

from dataclasses import dataclass
from fractions import Fraction as F
from math import lcm

SCALE = 10**60
TERMS = 72


def _ceil(n, d):
    return -((-n) // d)


def _series(n, d):
    """Bounds on 2*atanh(n/d) with 0 <= n/d <= 1/3, in fixed-point units."""
    if not 0 <= 3 * n <= d or d <= 0:
        raise ValueError("Bad logarithm reduction")
    if n == 0:
        return 0, 0
    lo, hi = n * SCALE // d, _ceil(n * SCALE, d)
    a, b = lo * lo // SCALE, _ceil(hi * hi, SCALE)
    lower = upper = 0
    for k in range(1, 2 * TERMS, 2):
        lower += lo // k
        upper += _ceil(hi, k)
        lo, hi = lo * a // SCALE, _ceil(hi * b, SCALE)
    # For t<=1/3 the remaining sum is <= 2 t^145 / (145 (1-t^2)).
    if 18 * SCALE >= 8 * (2 * TERMS + 1) * 3 ** (2 * TERMS + 1):
        raise ArithmeticError("Series remainder exceeds one fixed-point unit")
    return 2 * lower, 2 * upper + 1


_LOG2 = _series(1, 3)


def _log(x):
    """Bound log(x/SCALE) using an integer binary exponent and the series."""
    if x <= 0:
        raise ArithmeticError("Nonpositive log argument")
    e = x.bit_length() - SCALE.bit_length()
    n, d = x << max(-e, 0), SCALE << max(e, 0)
    if n < d:
        n *= 2
        e -= 1
    lo, hi = _series(n - d, n + d)
    return lo + min(e * z for z in _LOG2), hi + max(e * z for z in _LOG2)


@dataclass(frozen=True, slots=True)
class Range:
    low: int
    high: int

    def __post_init__(self):
        if self.low > self.high:
            raise ArithmeticError("Disjoint enclosures")

    def __neg__(self):
        return Range(-self.high, -self.low)

    def __add__(self, r):
        return Range(self.low + r.low, self.high + r.high)

    def __sub__(self, r):
        return self + (-r)

    def __mul__(self, r):
        products = [a * b for a in (self.low, self.high) for b in (r.low, r.high)]
        return Range(min(products) // SCALE, _ceil(max(products), SCALE))

    def __truediv__(self, r):
        if r.low <= 0 <= r.high:
            raise ArithmeticError("Divisor includes zero")
        ratios = [(a * SCALE, b) for a in (self.low, self.high) for b in (r.low, r.high)]
        return Range(min(a // b for a, b in ratios), max(_ceil(a, b) for a, b in ratios))

    def __abs__(self):
        if self.low >= 0:
            return self
        if self.high <= 0:
            return -self
        return Range(0, max(-self.low, self.high))

    def log(self):
        return Range(_log(self.low)[0], _log(self.high)[1])

    def narrow(self, other):
        return Range(max(self.low, other.low), min(self.high, other.high))


def span(lo, hi=None):
    a = F(lo) * SCALE
    b = F(hi) * SCALE if hi is not None else a
    return Range(a.numerator // a.denominator, _ceil(b.numerator, b.denominator))


ONE = span(1)
TWO = span(2)


def _mix(q, x, y):
    endpoints = [Range(v, v) for v in (q.low, q.high)]
    amounts = [t * x + (ONE - t) * y for t in endpoints]
    return Range(min(t.low for t in amounts), max(t.high for t in amounts))


def _slope(interval):
    def at(z):
        if not z:
            return ONE
        point = Range(z, z)
        if abs(z) < 10**25:
            reciprocal = ONE / (ONE + point)
            return Range(min(SCALE, reciprocal.low), max(SCALE, reciprocal.high))
        return (ONE + point).log() / point

    return Range(at(interval.high).low, at(interval.low).high)


def _contained(interval, pair, name):
    if not F(pair[0]) * SCALE <= interval.low <= interval.high <= F(pair[1]) * SCALE:
        raise AssertionError((name, interval, pair))


def _brackets(calibration, regime, proof):
    """Prove log margins by series and check signs by exact powers where feasible."""
    (e, E), (f, Fmax), (tax, Tax), (phi, Phi) = (
        calibration[k] for k in ("eta1", "eta2", "rate", "phi")
    )
    g, N, theta, cs, cc = (calibration[k][0] for k in ("gamma", "N", "theta", "chi_s", "chi_c"))
    if regime == "planner":
        a, A, b = e + 1 / (g - 1), E + 1 / (g - 1), F(1)
    else:
        a = A = 1 / g
        b = 1 - a
    if regime != "policy":
        tax = Tax = F()
    low_B, high_B = b * (1 - E), b * (1 - e)
    low_D, high_D = a * (1 - Fmax) / (1 - tax), A * (1 - f) / (1 - Tax)
    low_r, high_r = map(F, proof["r"])
    if not 0 < low_r < high_r < 1:
        raise AssertionError("Entry bracket")
    for side, r in enumerate((low_r, high_r)):
        lo, hi = map(F, proof["s_at_r"][side])
        if not 0 < lo < hi < 1:
            raise AssertionError("Storage bracket")
        lower = (b * e + a * f * r - Phi * (lo / cs) ** 2) * (1 - lo) - (high_B + high_D * r) * lo
        upper = (b * E + A * Fmax * r - phi * (hi / cs) ** 2) * (1 - hi) - (low_B + low_D * r) * hi
        s1, s2 = map(F, proof["storage_signs"][2 * side : 2 * side + 2])
        if not lower >= s1 > 0 > s2 >= upper:
            raise AssertionError("Storage inequalities")
        # r is fixed here. Enclose the two bases independently, even though
        # they share storage and technology parameters. Check both f endpoints.
        data = r * cs / (hi if side else lo)
        compute = (
            cc * (r + (low_B / high_D if side else high_B / low_D)) / (1 - (lo if side else hi))
        )
        for weight in (f, Fmax):
            power = lcm(weight.denominator, theta.denominator)
            # The directed series below proves both margin and sign on every
            # input. When affordable we also prove the sign by exact powers.
            bits = sum(
                max(x.numerator.bit_length(), x.denominator.bit_length())
                for x in (N, data, compute, 1 - r)
            )
            if power <= 2000 and power * bits <= 600000:
                value = (
                    N ** int(power * (1 - theta))
                    * data ** int(power * weight)
                    * compute ** int(power * (1 - weight))
                    / (1 - r) ** power
                )
                if not (value > 1 if side else value < 1):
                    raise AssertionError("Entry sign")
            margin = (
                span(1 - theta) * span(N).log()
                - span(1 - r).log()
                + _mix(span(weight), span(data).log(), span(compute).log())
            )
            bound = F(proof["entry_signs"][side]) * SCALE
            if not (margin.low >= bound > 0 if side else margin.high <= bound < 0):
                raise AssertionError("Entry margin")
    return span(min(F(x[0]) for x in proof["s_at_r"]), max(F(x[1]) for x in proof["s_at_r"])), span(
        low_r, high_r
    )


def _state(cal, p, regime, proof):
    s, r = _brackets(cal, regime, proof)
    e, f, g = p["eta1"], p["eta2"], p["gamma"]
    gamma = e + ONE / (g - ONE)
    a, b = (gamma, ONE) if regime == "planner" else (ONE / g, (g - ONE) / g)
    q = ONE - p["rate"] if regime == "policy" else ONE
    B = b * (ONE - e)
    D = a * (ONE - f) / q
    ratio = D * r / B
    u = (ONE - s) / (ONE + ratio)
    k = ONE - ONE / (ONE + ratio)
    j = (ONE - s) * k
    d = s / p["chi_s"]
    wage = (B + D * r) / (ONE - s)
    W = (
        gamma * (p["N"] / (ONE - r)).log()
        + _mix(e, d.log(), (u / p["chi_c"]).log())
        - p["phi"] * d * d / TWO
    )
    for key, x in (("L_s", s), ("kappa", k), ("d", d), ("K_c2", j / p["chi_c"]), ("W", W)):
        _contained(x, proof[key], regime + "." + key)
    return s, r, j, u, wage, d, W


def audit_leaf(certificate, leaf):
    """Check the published sign and magnitude bounds on one validated leaf."""
    cal = {k: (F(x), F(x)) for k, x in certificate["base"]["parameters"].items()}
    cal["rate"] = (F(certificate["rate"]),) * 2
    cal.update({k: tuple(map(F, v)) for k, v in leaf["box"].items()})
    p = {k: span(*v) for k, v in cal.items()}
    states = {regime: _state(cal, p, regime, proof) for regime, proof in leaf["solutions"].items()}
    s, r, j, u, wage, d, W = states["market"]
    S, R, J, U, _, data, welfare = states["policy"]
    target = states["planner"][5]
    dd, dw = data - d, welfare - W
    e, f, g = p["eta1"], p["eta2"], p["gamma"]
    h = ONE - f
    q = ONE - p["rate"]
    b = (g - ONE) / g
    H = p["phi"] / (p["chi_s"] * p["chi_s"])
    M = r / (g * wage * s)
    n = h * r / ((g - ONE) * (ONE - e))
    z, t, i, y, risk = (
        S / s - ONE,
        ONE - U / u,
        J / j - ONE,
        R / r - ONE,
        (ONE - R) / (ONE - r) - ONE,
    )
    steps = leaf["secant"]["passes"]
    if type(steps) is not int or not 0 <= steps <= 8:
        raise ValueError("Bad secant step count")
    if not p["rate"].high:
        dd = dw = span(0)
    for _ in range(steps):
        i = i.narrow((ONE + y) * (ONE - t) / q - ONE)
        risk = risk.narrow(-r * y / (ONE - r))
        s0, s1, s2, s3, s4 = map(_slope, (i, z, -t, y, risk))
        weighted = _mix(r, s4, s3)
        L = (ONE - r) / weighted
        ratio = (S / U).narrow((s / u) * (ONE + z) / (ONE - t))
        coeff = ONE + H * (s + S) / wage + ratio - f * f * M * s1 * L
        v = (f * s0 * L - ratio) / coeff
        w = L * (s0 + f * M * s1 * v)
        denom = q - h * w + (ONE + y) * n * (ONE + v)
        if denom.low > 0 or denom.high < 0:
            i = i.narrow(p["rate"] / denom)
        z = z.narrow(h * M * v * i)
        t = t.narrow(n * (ONE + v) * i)
        y = y.narrow(h * w * i)
        G = (ONE + (g - ONE) * e) * s4 / weighted
        term = H * s / wage * (s1 - b * (ONE + z / TWO))
        factor = G * s0 - s2 + ((G - ONE) * f * M * s1 + s1 - s2 + term) * v
        dd = dd.narrow(j * i * v / p["chi_s"])
        dw = dw.narrow(wage * j * i * factor / b)
    if steps:
        for key, x in (
            ("v", v),
            ("inc_j", i),
            ("welfare_factor", factor),
            ("storage_divisor", coeff),
            ("innovation_divisor", denom),
        ):
            _contained(x, leaf["secant"][key], key)
    x, y = d - target, data - target
    x = x.narrow(y - dd)
    y = y.narrow(x + dd)
    gain = abs(x) - abs(y)
    if max(x.high, y.high) <= 0:
        gain = gain.narrow(dd)
    elif min(x.low, y.low) >= 0:
        gain = gain.narrow(-dd)
    else:
        gain = gain.narrow(Range(-abs(dd).high, abs(dd).high))
        total = abs(x) + abs(y)
        if total.low > 0:
            gain = gain.narrow(-dd * (x + y) / total)
    goal = dd if certificate["sharing"] == "higher_quantity" else gain
    for key, value in (
        ("market_gap", abs(x)),
        ("policy_gap", abs(y)),
        ("delta_W", dw),
        ("delta_d", dd),
        ("gap_gain", gain),
        ("sharing_gain", goal),
    ):
        _contained(value, leaf["bounds"][key], key)
    if leaf["joint"] is True and min(dw.low, goal.low) * 10**10 <= SCALE:
        raise AssertionError("Unconfirmed positive sign")
    if leaf["joint"] is False and min(dw.high, goal.high) * 10**10 >= -SCALE:
        raise AssertionError("Unconfirmed negative sign")
    objectives = (leaf["bounds"]["delta_W"], leaf["bounds"]["sharing_gain"])
    lower, upper = (min(F(pair[i]) for pair in objectives) for i in (0, 1))
    decision = True if lower > F(1, 10**10) else False if upper < F(-1, 10**10) else None
    if leaf["joint"] is not decision:
        raise AssertionError("Sign from published values")
