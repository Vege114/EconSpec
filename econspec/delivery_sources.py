"""Track which solved quantities survive simple identities in a delivery.

Keep a sparse sum of terms alongside the *unchanged* numeric evaluation. A term
has a rational coefficient and named factors with integer powers. A sum inside
a product, or a nonlinear function, is one opaque factor: never expand products
of sums. Distinct paths are distinct symbols, even when both values are zero.
"""

from __future__ import annotations

import operator
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class _Factor:
    key: tuple
    records: frozenset[str]


_Term = frozenset[tuple[_Factor, int]]
_Form = dict[_Term, Fraction]
_UNIT = frozenset()
COMPARISONS = {"gt": operator.gt, "ge": operator.ge, "lt": operator.lt, "le": operator.le}


def constant(value: float) -> _Form:
    return {_UNIT: Fraction(str(value))} if value else {}


def _single(key, records):
    factor = _Factor(key, frozenset(records))
    return {frozenset(((factor, 1),)): Fraction(1)}


def reference(path: str) -> _Form:
    return _single(("path", path), [path.partition(".")[0]])


def records_used(form: _Form) -> set[str]:
    return {name for term in form for factor, _ in term for name in factor.records}


def _is_constant(form):
    return not form or (len(form) == 1 and _UNIT in form)


def _sum(op, forms):
    terms = {}
    for i, form in enumerate(forms):
        for term, coefficient in form.items():
            if op == "sub" and i:
                coefficient = -coefficient
            terms[term] = terms.get(term, 0) + coefficient
    return {term: c for term, c in terms.items() if c}


def _product(op, forms):
    if not all(forms):
        # Zero denominators have already failed the numeric check.
        return {}
    coefficient = Fraction(1)
    powers = Counter()
    for i, form in enumerate(forms):
        inverse = op == "div" and i == 1
        if len(form) == 1:
            term, scale = next(iter(form.items()))
            coefficient = coefficient / scale if inverse else coefficient * scale
        else:
            group = _Factor(("sum", frozenset(form.items())), frozenset(records_used(form)))
            term = ((group, 1),)
        for factor, power in term:
            powers[factor] += -power if inverse else power
    # Restore a sum scaled by a constant, so e.g. 2*(x+y)-2*x only uses y.
    active = [(f, p) for f, p in powers.items() if p]
    if len(active) == 1:
        factor, power = active[0]
        if power == 1 and factor.key[0] == "sum":
            return {term: c * coefficient for term, c in factor.key[1]}
    return {frozenset(active): coefficient}


def _plain_factor(form):
    """Return a single unscaled factor; do not distribute or change its sign."""
    if len(form) == 1:
        term, scale = next(iter(form.items()))
        if len(term) == 1 and scale == 1:
            factor, power = next(iter(term))
            if power == 1:
                return factor.key
    return None


def combine(op: str, forms: list[_Form], value: float) -> _Form:
    """Simplify dependencies, not the result or its arithmetic/domain checks."""
    if all(map(_is_constant, forms)):
        return constant(value)
    if op in ("add", "sub"):
        return _sum(op, forms)
    if op in ("mul", "div"):
        return _product(op, forms)
    if op in COMPARISONS:
        # Cancellation across the threshold must not count as a source. Encode
        # weak comparisons as complements for the same reason (x>y) + (x<=y) = 1.
        difference = _sum("sub", forms[::-1] if op in ("lt", "ge") else forms)
        if _is_constant(difference):
            return constant(value)
        test = _single(("gt", frozenset(difference.items())), records_used(difference))
        return _sum("sub", [constant(1), test]) if op in ("le", "ge") else test
    if op == "pow":
        base, exponent = forms
        if not exponent or not base or base == {_UNIT: 1}:
            return constant(value)
        if exponent == {_UNIT: 1}:
            return base
        n = exponent.get(_UNIT)
        if len(base) == len(exponent) == 1 and n and n.denominator == 1 and abs(n) <= 64:
            term, scale = next(iter(base.items()))
            # No exponentiation of large rational coefficients.
            if abs(scale) == 1:
                return {frozenset((f, p * int(n)) for f, p in term): scale ** int(n)}
    if op in ("exp", "log"):
        nested = _plain_factor(forms[0])
        if nested and (op, nested[0]) in (("exp", "log"), ("log", "exp")):
            return dict(nested[1][0])
    args = tuple(frozenset(form.items()) for form in forms)
    if op in ("min", "max"):
        # min(k, max(k, x)) == k, including when k is another source.
        distinct = frozenset(args)
        for form, arg in zip(forms, args):
            nested = _plain_factor(form)
            if (
                nested
                and (op, nested[0]) in (("min", "max"), ("max", "min"))
                and distinct.intersection(nested[1])
            ):
                distinct = distinct.difference([arg])
        if len(distinct) == 1:
            return dict(next(iter(distinct)))
        args = distinct
        forms = [dict(arg) for arg in args]
    names = set().union(*(records_used(form) for form in forms))
    return _single((op, args), names)
