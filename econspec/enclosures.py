"""Uniform interval certificates for the interior innovation subsidy model.

All proof arithmetic uses exact rational inputs and outward Decimal bounds.
Approximate proposals are accepted only by independent interval tests. See
docs/enclosures.md for the monotonicity and finite-difference arguments.
"""

from __future__ import annotations

import json
import math
from collections import deque
from dataclasses import dataclass
from decimal import (
    ROUND_CEILING,
    ROUND_FLOOR,
    ROUND_HALF_EVEN,
    Clamped,
    Context,
    Decimal,
    DivisionByZero,
    FloatOperation,
    InvalidOperation,
    Overflow,
    Subnormal,
    Underflow,
)
from fractions import Fraction

from . import data_compute as dc
from .jsonio import MAX_INPUT, encode_json
from .model import NAME_PATTERN, NUMBER_PATTERN, SpecError, fields, identifier, rational
from .records import make_record

PRECISION = 36
DISPLAY_DIGITS = 16
MAX_REGIONS = 8
MAX_LEAVES = 512
MAX_DEPTH = 24
SIGN_TOL = Decimal("1e-10")
AXES = ("eta1", "eta2", "rate", "phi")
SHARING = ("closer_to_planner", "higher_quantity")
REGIMES = ("market", "planner", "policy")
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_PAIR = {"type": "array", "items": _NUMBER, "minItems": 2, "maxItems": 2}


def _object(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


SCHEMA = _object(
    {
        "base": _object(
            {
                "kind": {"const": dc.KIND},
                "parameters": _object(dict.fromkeys(dc.PARAMETERS, _NUMBER)),
            },
            ("kind", "parameters"),
        ),
        "rate": _NUMBER,
        "sharing": {"enum": list(SHARING)},
        "boxes": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_REGIONS,
            "items": _object(
                {"id": {"type": "string", "pattern": NAME_PATTERN}, **dict.fromkeys(AXES, _PAIR)},
                ("id", "eta1", "eta2"),
            ),
        },
        "max_depth": {"type": "integer", "minimum": 0, "maximum": MAX_DEPTH},
        "max_leaves": {"type": "integer", "minimum": 1, "maximum": MAX_LEAVES},
    },
    ("base", "rate", "boxes"),
)


def _context(mode, digits=PRECISION):
    return Context(
        prec=digits,
        rounding=mode,
        Emin=-999999,
        Emax=999999,
        clamp=0,
        capitals=1,
        traps=[
            InvalidOperation,
            Overflow,
            Underflow,
            DivisionByZero,
            Subnormal,
            Clamped,
            FloatOperation,
        ],
    )


_DOWN = _context(ROUND_FLOOR)
_UP = _context(ROUND_CEILING)
_NEAR = _context(ROUND_HALF_EVEN)
_DISPLAY_DOWN = _context(ROUND_FLOOR, DISPLAY_DIGITS)
_DISPLAY_UP = _context(ROUND_CEILING, DISPLAY_DIGITS)
_D0, _D1 = Decimal(0), Decimal(1)


class _Unresolved(ArithmeticError):
    """Insufficient enclosure. Never interpret this as policy failure."""


def _log(x: Decimal, *, lower: bool) -> Decimal:
    if x <= 0:
        raise _Unresolved("log_domain")
    if x == 1:
        return _D0
    # Decimal.ln is correctly rounded to nearest even, regardless of mode.
    # Widen by one representable value in the desired direction.
    y = x.ln(context=_NEAR)
    return _NEAR.next_minus(y) if lower else _NEAR.next_plus(y)


@dataclass(frozen=True, slots=True)
class _I:
    lo: Decimal
    hi: Decimal

    def __post_init__(self):
        if not self.lo.is_finite() or not self.hi.is_finite() or self.lo > self.hi:
            raise _Unresolved("invalid_interval")

    @classmethod
    def exact(cls, x: Fraction):
        n, d = Decimal(x.numerator), Decimal(x.denominator)
        return cls(_DOWN.divide(n, d), _UP.divide(n, d))

    def __neg__(self):
        return _I(self.hi.copy_negate(), self.lo.copy_negate())

    def __add__(self, other):
        return _I(_DOWN.add(self.lo, other.lo), _UP.add(self.hi, other.hi))

    def __sub__(self, other):
        return _I(_DOWN.subtract(self.lo, other.hi), _UP.subtract(self.hi, other.lo))

    def __mul__(self, other):
        a, b, c, d = self.lo, self.hi, other.lo, other.hi
        if a >= 0:
            if c >= 0:
                return _I(_DOWN.multiply(a, c), _UP.multiply(b, d))
            if d <= 0:
                return _I(_DOWN.multiply(b, c), _UP.multiply(a, d))
            return _I(_DOWN.multiply(b, c), _UP.multiply(b, d))
        if b <= 0:
            return (-self) * (-other)
        if c >= 0:
            return _I(_DOWN.multiply(a, d), _UP.multiply(b, d))
        if d <= 0:
            return _I(_DOWN.multiply(b, c), _UP.multiply(a, c))
        return _I(
            min(_DOWN.multiply(a, d), _DOWN.multiply(b, c)),
            max(_UP.multiply(a, c), _UP.multiply(b, d)),
        )

    def __truediv__(self, other):
        if other.lo <= 0 <= other.hi:
            raise _Unresolved("zero_divisor")
        return self * _I(_DOWN.divide(_D1, other.hi), _UP.divide(_D1, other.lo))

    def __abs__(self):
        if self.lo >= 0:
            return self
        if self.hi <= 0:
            return -self
        return _I(_D0, max(self.lo.copy_negate(), self.hi))

    def ln(self):
        return _I(_log(self.lo, lower=True), _log(self.hi, lower=False))

    def cap(self, other):
        return _I(max(self.lo, other.lo), min(self.hi, other.hi))

    def pair(self):
        return [
            _NEAR.to_sci_string(_DISPLAY_DOWN.plus(self.lo)),
            _NEAR.to_sci_string(_DISPLAY_UP.plus(self.hi)),
        ]


def _point(x: Decimal):
    return _I(x, x)


ZERO, ONE, HALF = _point(_D0), _point(_D1), _point(Decimal("0.5"))


def _secant(x: _I):
    """L(x)=log(1+x)/x, positive and decreasing on (-1,infinity)."""

    def endpoint(z):
        if not z:
            return ONE
        t = _point(z)
        if z.copy_abs() < Decimal("1e-16"):
            inv = ONE / (ONE + t)
            return _I(min(_D1, inv.lo), max(_D1, inv.hi))
        return (ONE + t).ln() / t

    if x.lo <= -1:
        raise _Unresolved("secant_domain")
    return _I(endpoint(x.hi).lo, endpoint(x.lo).hi)


def _parameter(raw, key, path):
    x = rational(raw, path, digits=128)
    if key in ("eta1", "eta2"):
        valid = 0 < x < 1
    elif key in ("chi_s", "chi_c", "N"):
        valid = x > 0
    elif key == "phi":
        valid = x >= 0
    elif key == "theta":
        valid = 0 <= x <= 1
    elif key == "gamma":
        valid = x > 1
    else:
        valid = 0 <= x < 1
    if not valid:
        raise SpecError("invalid_parameter", path, f"Value outside the domain of {key}.")
    return x


def _parse(spec):
    fields(spec, "enclose", ("base", "rate", "boxes"), ("sharing", "max_depth", "max_leaves"))
    raw = fields(spec["base"], "base", ("kind", "parameters"))
    if raw["kind"] != dc.KIND:
        raise SpecError("unsupported_kind", "base.kind", f"Expected {dc.KIND}.")
    overrides = fields(raw["parameters"], "base.parameters", (), dc.PARAMETERS)
    base = dc.Parameters().to_dict()["parameters"]
    p = {k: _parameter(overrides.get(k, v), k, "base.parameters." + k) for k, v in base.items()}
    p["rate"] = _parameter(spec["rate"], "rate", "rate")
    sharing = spec.get("sharing", SHARING[0])
    if sharing not in SHARING:
        raise SpecError("unsupported_assumption", "sharing", f"Choose from {SHARING}.")
    rows = spec["boxes"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_REGIONS:
        raise SpecError("invalid_count", "boxes", f"Provide 1–{MAX_REGIONS} boxes.")
    boxes = {}
    for n, row in enumerate(rows):
        path = f"boxes[{n}]"
        fields(row, path, ("id", "eta1", "eta2"), ("rate", "phi"))
        name = identifier(row["id"], path + ".id")
        if name in boxes:
            raise SpecError("duplicate_box", path + ".id", "Use each box ID once.")
        box = {}
        for key in AXES:
            if key not in row:
                continue
            bounds = row[key]
            where = path + "." + key
            if not isinstance(bounds, list) or len(bounds) != 2:
                raise SpecError("invalid_box", where, "Provide [lower, upper].")
            lo, hi = (_parameter(x, key, f"{where}[{k}]") for k, x in enumerate(bounds))
            if lo >= hi:
                raise SpecError(
                    "invalid_box", where, "The closed interval must have positive width."
                )
            box[key] = (lo, hi)
        boxes[name] = box
    depth = spec.get("max_depth", 16)
    leaves = spec.get("max_leaves", MAX_LEAVES)
    for key, val, minimum, maximum in (
        ("max_depth", depth, 0, MAX_DEPTH),
        ("max_leaves", leaves, len(boxes), MAX_LEAVES),
    ):
        if type(val) is not int or not minimum <= val <= maximum:
            raise SpecError("invalid_budget", key, f"Use an integer in [{minimum}, {maximum}].")
    return p, boxes, sharing, depth, leaves


def _parameters(p, box):
    return {
        k: _I(_I.exact(box[k][0]).lo, _I.exact(box[k][1]).hi) if k in box else _I.exact(v)
        for k, v in p.items()
    }


def _text(box):
    return {k: [str(lo), str(hi)] for k, (lo, hi) in box.items()}


@dataclass(frozen=True, slots=True)
class _Equations:
    """Reduced system, with all parameter ranges already rounded out."""

    A: _I
    B: _I
    C: _I
    D: _I
    H: _I
    f: _I
    cs: _I
    cc: _I
    origin: _I

    def storage_gap(self, s, r):
        return (self.A + self.C * r - self.H * s * s) * (ONE - s) - (self.B + self.D * r) * s

    def entry_gap(self, r, s):
        # F = log(lhs/r)-log(rhs/r), with both sides strictly positive.
        data = (r * self.cs / s).ln()
        compute = (self.cc * (r + self.B / self.D) / (ONE - s)).ln()
        return self.origin - (ONE - r).ln() + _mix(self.f, data, compute)


def _mix(w, x, y):
    # A linear function of w takes its extrema at the two endpoints.
    left, right = _point(w.lo), _point(w.hi)
    a = left * x + (ONE - left) * y
    b = right * x + (ONE - right) * y
    return _I(min(a.lo, b.lo), max(a.hi, b.hi))


def _equations(p, name):
    e, f = p["eta1"], p["eta2"]
    g = p["gamma"]
    a, b = (e + ONE / (g - ONE), ONE) if name == "planner" else (ONE / g, (g - ONE) / g)
    q = ONE - p["rate"] if name == "policy" else ONE
    cs, cc = p["chi_s"], p["chi_c"]
    return _Equations(
        b * e,
        b * (ONE - e),
        a * f,
        a * (ONE - f) / q,
        p["phi"] / (cs * cs),
        f,
        cs,
        cc,
        (ONE - p["theta"]) * p["N"].ln(),
    )


def _propose(eq):
    """Cheap guesses only. No floating-point comparison qualifies as evidence."""
    a, b, c, d, h, f, cs, cc, o = (
        (float(z.lo), float(z.hi))
        for z in (eq.A, eq.B, eq.C, eq.D, eq.H, eq.f, eq.cs, eq.cc, eq.origin)
    )

    def storage(r, side):
        A = a[side] + c[side] * r
        B = b[1 - side] + d[1 - side] * r
        H = h[1 - side]
        low, high = 0.0, 1.0
        for _ in range(47):
            s = (low + high) / 2
            if (A - H * s * s) * (1 - s) > B * s:
                low = s
            else:
                high = s
        return low if side == 0 else high

    roots = []
    for side in (0, 1):
        low, high = 0.0, 1.0
        for step in range(400):
            r = (low + high) / 2
            x = math.log(r * cs[1 - side] / storage(r, side))
            y = math.log(cc[1 - side] * (r + b[1 - side] / d[side]) / (1 - storage(r, 1 - side)))
            value = (
                o[1 - side]
                - math.log1p(-r)
                + (max if side == 0 else min)(w * x + (1 - w) * y for w in f)
            )
            if value < 0:
                low = r
            else:
                high = r
            # Very small positive entry shares require a relative bracket.
            if step >= 41 and (low > 1e-7 or high - low <= low * 1e-10):
                break
        if low <= 1e-7:
            candidate = Decimal(f"{low * (1 - 1e-6) if side == 0 else high * (1 + 1e-6):.12e}")
        else:
            rg = int(low * 1e10) - 2 if side == 0 else int(high * 1e10) + 3
            candidate = Decimal(f"{rg}e-10")
        r = float(candidate)
        if not 0 < r < 1:
            raise _Unresolved("entry_proposal")
        roots.append(
            (
                candidate,
                Decimal(f"{int(storage(r, 0) * 1e13) - 2}e-13"),
                Decimal(f"{int(storage(r, 1) * 1e13) + 3}e-13"),
            )
        )
    return roots


def _check_roots(eq, roots):
    """For both r endpoints, certify an s bracket and the opposite entry signs."""
    if (
        min(eq.A.lo, eq.B.lo, eq.C.lo, eq.D.lo, eq.cs.lo, eq.cc.lo) <= 0
        or eq.H.lo < 0
        or not 0 < eq.f.lo <= eq.f.hi < 1
    ):
        raise _Unresolved("coefficient_domain")
    if len(roots) != 2 or not 0 < roots[0][0] < roots[1][0] < 1:
        raise _Unresolved("entry_bracket")
    entry, storage = [], []
    for side, (r, lo, hi) in enumerate(roots):
        if not 0 < lo < hi < 1:
            raise _Unresolved("storage_bracket")
        r = _point(r)
        at_lo = eq.storage_gap(_point(lo), r).lo
        at_hi = eq.storage_gap(_point(hi), r).hi
        if not at_lo > 0 > at_hi:
            raise _Unresolved("storage_sign")
        storage.extend(
            [
                _NEAR.to_sci_string(_DISPLAY_DOWN.plus(at_lo)),
                _NEAR.to_sci_string(_DISPLAY_UP.plus(at_hi)),
            ]
        )
        gap = eq.entry_gap(r, _I(lo, hi))
        if side == 0:
            if gap.hi >= 0:
                raise _Unresolved("entry_lower")
            entry.append(_NEAR.to_sci_string(_DISPLAY_UP.plus(gap.hi)))
        else:
            if gap.lo <= 0:
                raise _Unresolved("entry_upper")
            entry.append(_NEAR.to_sci_string(_DISPLAY_DOWN.plus(gap.lo)))
    # The storage polynomial is affine in r for fixed s, so the hull of
    # these two conditional brackets covers all intermediate roots.
    r = _I(roots[0][0], roots[1][0])
    s = _I(min(x[1] for x in roots), max(x[2] for x in roots))
    certificate = {
        "r": [_NEAR.to_sci_string(r.lo), _NEAR.to_sci_string(r.hi)],
        "s_at_r": [[_NEAR.to_sci_string(lo), _NEAR.to_sci_string(hi)] for _, lo, hi in roots],
        "storage_signs": storage,
        "entry_signs": entry,
    }
    return s, r, certificate


@dataclass(frozen=True, slots=True)
class _Solution:
    s: _I
    r: _I
    j: _I
    u: _I
    wage: _I
    d: _I
    W: _I
    certificate: dict


def _solve(p, name, roots=None):
    eq = _equations(p, name)
    s, r, cert = _check_roots(eq, _propose(eq) if roots is None else roots)
    n = eq.D * r / eq.B
    u = (ONE - s) / (ONE + n)
    k = ONE / (ONE + ONE / n)
    j = (ONE - s) * k
    wage = (eq.B + eq.D * r) / (ONE - s)
    gamma = p["eta1"] + ONE / (p["gamma"] - ONE)
    d = s / eq.cs
    W = (
        gamma * (p["N"] / (ONE - r)).ln()
        + _mix(p["eta1"], d.ln(), (u / eq.cc).ln())
        - HALF * eq.H * s * s
    )
    cert.update(
        {
            "L_s": s.pair(),
            "kappa": k.pair(),
            "d": d.pair(),
            "K_c2": (j / eq.cc).pair(),
            "W": W.pair(),
        }
    )
    return _Solution(s, r, j, u, wage, d, W, cert)


def _finite_changes(p, x, y):
    """Enclose exact secant identities between the market and policy optima.

    No division by the policy effect, which may be zero. Each intersection
    is applied to a relation that holds at every common parameter vector.
    """
    e, f = p["eta1"], p["eta2"]
    h, q = ONE - f, ONE - p["rate"]
    a, b = ONE / p["gamma"], (p["gamma"] - ONE) / p["gamma"]
    H = p["phi"] / (p["chi_s"] * p["chi_s"])
    s, j, u, r, lam = x.s, x.j, x.u, x.r, x.wage
    M = a * r / (lam * s)
    n = a * h * r / (b * (ONE - e))
    vratio = y.s / y.u
    gain = y.W - x.W
    change = y.d - x.d
    z = y.s / s - ONE
    t = ONE - y.u / u
    inc = y.j / j - ONE
    yr = y.r / r - ONE
    risk = (ONE - y.r) / (ONE - r) - ONE
    proof = {"passes": 0}
    for step in range(8):
        inc = inc.cap((ONE + yr) * (ONE - t) / q - ONE)
        risk = risk.cap(-yr * r / (ONE - r))
        J, S, U, R, T = map(_secant, (inc, z, -t, yr, risk))
        P = _mix(r, T, R)
        L = (ONE - r) / P
        ratio = vratio.cap(s / u * (ONE + z) / (ONE - t))
        coeff = ONE + H * (s + y.s) / lam + ratio - f * f * M * S * L
        if coeff.lo <= 0 <= coeff.hi:
            break
        v = (f * J * L - ratio) / coeff
        w = L * (J + f * M * S * v)
        denom = q - h * w + (ONE + yr) * n * (ONE + v)
        if not denom.lo <= 0 <= denom.hi:
            inc = inc.cap(p["rate"] / denom)
        z = z.cap(h * M * v * inc)
        t = t.cap(n * (ONE + v) * inc)
        yr = yr.cap(h * w * inc)
        G = (ONE + (p["gamma"] - ONE) * e) * T / P
        factor = (
            G * J
            - U
            + ((G - ONE) * f * M * S + S - U + H * s / lam * (S - b * (ONE + HALF * z))) * v
        )
        change = change.cap(j * inc * v / p["chi_s"])
        gain = gain.cap(lam / b * j * inc * factor)
        proof = {
            "passes": step + 1,
            "storage_divisor": coeff.pair(),
            "innovation_divisor": denom.pair(),
            "inc_j": inc.pair(),
            "v": v.pair(),
            "welfare_factor": factor.pair(),
        }
        if (gain.lo > SIGN_TOL or gain.hi < SIGN_TOL.copy_negate()) and (
            change.lo > SIGN_TOL or change.hi < SIGN_TOL.copy_negate()
        ):
            break
    return gain, change, proof


def _metrics(p, solutions, sharing):
    market, planner, policy = (solutions[k] for k in REGIMES)
    dW, dd, proof = _finite_changes(p, market, policy)
    before = market.d - planner.d
    after = policy.d - planner.d
    before = before.cap(after - dd)
    after = after.cap(before + dd)
    gain = abs(before) - abs(after)
    if before.hi <= 0 and after.hi <= 0:
        gain = gain.cap(dd)
    elif before.lo >= 0 and after.lo >= 0:
        gain = gain.cap(-dd)
    else:
        mag = abs(dd).hi
        gain = gain.cap(_I(mag.copy_negate(), mag))
        total = abs(before) + abs(after)
        if total.lo > 0:
            gain = gain.cap(-dd * (before + after) / total)
    value = gain if sharing == SHARING[0] else dd
    return {
        "delta_W": dW,
        "delta_d": dd,
        "market_gap": abs(before),
        "policy_gap": abs(after),
        "gap_gain": gain,
        "sharing_gain": value,
    }, proof


def _split(box):
    # Fraction midpoints give a gap-free cover even for nonterminating decimals.
    key = max(box, key=lambda k: box[k][1] - box[k][0])
    lo, hi = box[key]
    mid = (lo + hi) / 2
    return {**box, key: (lo, mid)}, {**box, key: (mid, hi)}


def _signs(bounds):
    """Mathematical signs, separate from the research decision tolerance."""
    if bounds is None:
        return None

    def sign(pair):
        lo, hi = map(Decimal, pair)
        if lo > 0:
            return "positive"
        if hi < 0:
            return "negative"
        return "zero" if lo == hi == 0 else "undetermined"

    return {key: sign(bounds[key]) for key in ("delta_W", "delta_d", "gap_gain")}


def _leaf(p, box, sharing, path, brackets=None):
    cell = {"path": path, "depth": len(path), "box": _text(box)}
    try:
        params = _parameters(p, box)
        solutions = {
            key: _solve(params, key, None if brackets is None else brackets[key]) for key in REGIMES
        }
        if not params["rate"].hi:
            before = abs(solutions["market"].d - solutions["planner"].d)
            metrics = {
                "delta_W": ZERO,
                "delta_d": ZERO,
                "market_gap": before,
                "policy_gap": before,
                "gap_gain": ZERO,
                "sharing_gain": ZERO,
            }
            proof = {"passes": 0, "identity": "zero_policy"}
        else:
            metrics, proof = _metrics(params, solutions, sharing)
        bounds = {k: v.pair() for k, v in metrics.items()}
        # Judge only from the serialized, outward-rounded bounds.
        objectives = [bounds[k] for k in ("delta_W", "sharing_gain")]
        if all(Decimal(lo) > SIGN_TOL for lo, _ in objectives):
            status, joint = "joint_improvement", True
        elif any(Decimal(hi) < SIGN_TOL.copy_negate() for _, hi in objectives):
            status, joint = "joint_failure", False
        else:
            status, joint = "undetermined", None
        reason = "sign_overlap"
        if not params["rate"].hi:
            reason = "zero_policy"
        elif all(Decimal(lo) >= SIGN_TOL.copy_negate() for lo, _ in objectives) and any(
            Decimal(hi) <= SIGN_TOL for _, hi in objectives
        ):
            # No point here can meet either decision margin under further splitting.
            reason = "below_sign_tolerance"
        return {
            **cell,
            "bounds": bounds,
            "signs": _signs(bounds),
            "status": status,
            "joint": joint,
            "solutions": {key: z.certificate for key, z in solutions.items()},
            "secant": proof,
            **({"reason": reason} if joint is None else {}),
        }
    except (ArithmeticError, ValueError) as exc:
        reason = str(exc) if isinstance(exc, _Unresolved) else "numeric_range"
        return {
            **cell,
            "status": "undetermined",
            "joint": None,
            "bounds": None,
            "signs": None,
            "reason": reason,
        }


def _counts(rows):
    return {
        "leaves": len(rows),
        **{
            s: sum(x["status"] == s for x in rows)
            for s in ("joint_improvement", "joint_failure", "undetermined")
        },
    }


def _region(name, box, rows):
    counts = _counts(rows)
    if counts["joint_improvement"] == len(rows):
        status, joint = "joint_improvement", True
    elif counts["joint_failure"] == len(rows):
        status, joint = "joint_failure", False
    elif counts["joint_improvement"] and counts["joint_failure"]:
        status, joint = "mixed", None
    else:
        status, joint = "undetermined", None
    bounds = None
    if all(row["bounds"] is not None for row in rows):
        bounds = {
            key: [
                min((r["bounds"][key][0] for r in rows), key=Decimal),
                max((r["bounds"][key][1] for r in rows), key=Decimal),
            ]
            for key in rows[0]["bounds"]
        }
    # Disjoint interiors, with common faces counted once in volume calculations.
    certified = sum(Fraction(1, 2 ** r["depth"]) for r in rows if r["joint"] is not None)
    return {
        "id": name,
        "box": _text(box),
        "status": status,
        "joint": joint,
        "bounds": bounds,
        "signs": _signs(bounds),
        "counts": counts,
        "certified_fraction": str(certified),
        "leaves": rows,
    }


def _summary(base, boxes, sharing, depth, limit, leaves):
    regions = [_region(name, box, leaves[name]) for name, box in boxes.items()]
    counts = _counts([r for group in leaves.values() for r in group])
    return {
        "scope": "continuous_box",
        "status": "partial" if counts["undetermined"] else "complete",
        "base": {
            "kind": dc.KIND,
            "parameters": {k: str(v) for k, v in base.items() if k != "rate"},
        },
        "rate": str(base["rate"]),
        "sharing": sharing,
        "settings": {
            "max_depth": depth,
            "max_leaves": limit,
            "sign_tolerance": _NEAR.to_sci_string(SIGN_TOL),
            "decimal_digits": PRECISION,
            "display_digits": DISPLAY_DIGITS,
        },
        "method": {
            "branch": "unique_positive_entry_interior",
            "closure": "innovation_compute_subsidy_lump_sum",
            "coverage": "exact_rational_longest_edge_bisection",
            "root_test": "affine_storage_brackets_and_monotone_entry",
            "change_test": "interval_log_secants",
            "arithmetic": "directed_decimal_with_one_neighbor_log_widening",
            "basis": "Hand-derived identities and executable interval tests, docs/enclosures.md.",
            "lean_checked": False,
        },
        "counts": {"regions": len(regions), **counts},
        "regions": regions,
    }


def run(spec: dict) -> dict:
    """Prove signs on closed boxes, retaining a full partition if limits bind."""
    base, boxes, sharing, depth, limit = _parse(spec)
    queue = deque((name, box, "") for name, box in boxes.items())
    leaves = {name: [] for name in boxes}
    count = len(boxes)
    while queue:
        name, box, path = queue.popleft()
        row = _leaf(base, box, sharing, path)
        if row["joint"] is None and row["reason"] not in ("zero_policy", "below_sign_tolerance"):
            if len(path) < depth and count < limit:
                for side, child in enumerate(_split(box)):
                    queue.append((name, child, path + str(side)))
                count += 1
                continue
            row["limit"] = "max_depth" if len(path) >= depth else "max_leaves"
        leaves[name].append(row)
    result = _summary(base, boxes, sharing, depth, limit, leaves)
    if (
        len(encode_json(make_record("certify_box", spec, result), pretty=True).encode()) + 1
        > MAX_INPUT
    ):
        raise SpecError(
            "record_too_large", "max_leaves", "Reduce the leaf budget or shorten endpoints."
        )
    return result


def _read_brackets(proof):
    def point(token):
        if not isinstance(token, str) or len(token) > 64:
            raise ValueError("Malformed bracket")
        value = Decimal(token)
        if not value.is_finite() or not 0 < value < 1 or value.adjusted() < -512:
            raise ValueError("Outside branch")
        return value

    return [
        (point(r), point(lo), point(hi))
        for r, (lo, hi) in zip(proof["r"], proof["s_at_r"], strict=True)
    ]


def verify(spec: dict, certificate: dict) -> dict:
    """Check a complete certificate from supplied brackets without root searches.

    This checks coverage, primitive sign tests, secant identities and summaries.
    It shares interval arithmetic with run and is not a formal proof checker.
    """
    base, boxes, sharing, depth, limit = _parse(spec)
    try:
        if certificate["status"] != "complete":
            return {"valid": False, "reason": "incomplete"}
        groups = certificate["regions"]
        if not isinstance(groups, list) or len(groups) != len(boxes):
            return {"valid": False, "reason": "coverage"}
        leaves = {}
        total = 0
        for (name, root), region in zip(boxes.items(), groups):
            rows = region["leaves"]
            if not isinstance(rows, list) or not rows or total + len(rows) > limit:
                return {"valid": False, "reason": "coverage"}
            total += len(rows)
            paths = [row["path"] for row in rows]
            if any(
                not isinstance(path, str) or len(path) > depth or set(path) - {"0", "1"}
                for path in paths
            ):
                return {"valid": False, "reason": "invalid_path"}
            nodes = set(paths)
            if (
                len(nodes) != len(rows)
                or any(path[:i] in nodes for path in paths for i in range(len(path)))
                or sum(2 ** (depth - len(path)) for path in paths) != 2**depth
            ):
                return {"valid": False, "reason": "coverage"}
            leaves[name] = []
            for path, row in zip(paths, rows):
                box = root
                for digit in path:
                    box = _split(box)[int(digit)]
                roots = {k: _read_brackets(row["solutions"][k]) for k in REGIMES}
                checked = _leaf(base, box, sharing, path, roots)
                if checked["joint"] is None:
                    return {"valid": False, "reason": "unproved_leaf", "region": name, "path": path}
                leaves[name].append(checked)
        expected = _summary(base, boxes, sharing, depth, limit, leaves)
        if json.dumps(certificate, sort_keys=True, allow_nan=False) != json.dumps(
            expected, sort_keys=True
        ):
            return {"valid": False, "reason": "mismatch"}
        return {"valid": True, "leaves": total}
    except (KeyError, TypeError, ArithmeticError, IndexError, ValueError, RecursionError):
        return {"valid": False, "reason": "malformed"}
