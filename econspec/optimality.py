"""Conditional best responses at first-order candidates of economy.system.

The curvature rules are sufficient, never inferred from sampling. Other agents
and prices are fixed. All conclusions still depend on numerical KKT residuals.
"""

from __future__ import annotations

import math
from fractions import Fraction

from .optimization import _affine_point, _pivots

_AFFINE = "affine"
_UNKNOWN = "undetermined"
_FLIP = {"concave": "convex", "convex": "concave", _AFFINE: _AFFINE, _UNKNOWN: _UNKNOWN}
_BITS = 2048
_STEPS = (1, -1, 0.1, -0.1, 0.01, -0.01, 2, -2, 10, -10)


def _add(left, right):
    if left == _AFFINE:
        return right
    if right == _AFFINE or left == right:
        return left
    return _UNKNOWN


def _polynomial(expr, controls, env, at_point=False):
    polynomial = _expand(expr, controls, env, at_point)
    if polynomial is None or any(
        max(c.numerator.bit_length(), c.denominator.bit_length()) > _BITS
        for c in polynomial.values()
    ):
        return None
    return polynomial


def _expand(expr, controls, env, at_point):
    """Expand through degree two. Preserve the parser's binary64 exponent."""
    if not expr.names().intersection(controls):
        # Freeze the same scalar coefficient (including its sign) as evaluate().
        return {(): Fraction(expr.evaluate(env)[0])}
    if expr.op == "var":
        return {(): Fraction(env[expr.atom])} if at_point else {(expr.atom,): Fraction(1)}
    if expr.op not in ("neg", "+", "-", "*", "/", "**"):
        return None
    a = _polynomial(expr.args[0], controls, env, at_point)
    if a is None:
        return None
    if expr.op == "neg":
        return {k: -v for k, v in a.items()}
    if expr.op == "**":
        # The parser guarantees an exogenous exponent. Rationally reinterpreting
        # it can turn an odd or fractional power into an even integer.
        power = expr.args[1].evaluate(env)[0]
        if power == 0:
            return {(): Fraction(1)}
        if power == 1:
            return a
        if a.keys() == {()} and power.is_integer():
            base = a[()]
            if not base and power < 0:
                return None
            if (
                abs(power) * max(base.numerator.bit_length() - 1, base.denominator.bit_length() - 1)
                > _BITS
            ):
                return None
            return {(): base ** int(power)}
        if power != 2:
            return None
        b = a
    else:
        b = _polynomial(expr.args[1], controls, env, at_point)
    if b is None:
        return None
    if expr.op in ("+", "-"):
        sign = 1 if expr.op == "+" else -1
        return {k: a.get(k, 0) + sign * b.get(k, 0) for k in a.keys() | b.keys()}
    if expr.op == "/":
        if b.keys() != {()} or not b[()]:
            return None
        return {k: v / b[()] for k, v in a.items()}
    out = {}
    for x, c in a.items():
        for y, d in b.items():
            if len(x) + len(y) > 2:
                return None
            k = tuple(sorted(x + y))
            out[k] = out.get(k, 0) + c * d
    return out


def _rational(expr, controls, env):
    """Also check cancellation in rational expressions at the supplied floats."""
    p = _polynomial(expr, controls, env, at_point=True)
    return None if p is None else p[()]


def _quadratic_stationarity(agent, env):
    """Recheck polynomial gradients before cancellation in floating-point sums."""
    grad = dict.fromkeys(agent.controls, Fraction())
    terms = [(agent.objective, Fraction(1))]
    terms.extend((c.slack, Fraction(env[c.multiplier])) for c in agent.constraints)
    for expr, weight in terms:
        if not weight:
            continue
        p = _polynomial(expr, agent.controls, env)
        if p is None:
            return None
        for term, coefficient in p.items():
            if len(term) == 1:
                grad[term[0]] += weight * coefficient
            elif len(term) == 2:
                x, y = term
                grad[x] += weight * coefficient * Fraction(env[y])
                grad[y] += weight * coefficient * Fraction(env[x])
    return not any(grad.values())


def _psd(matrix):
    """Exact Schur complements. A zero pivot requires the whole row to vanish."""
    a = [row.copy() for row in matrix]
    for k, row in enumerate(a):
        pivot = row[k]
        if pivot < 0 or (not pivot and any(row[k + 1 :])):
            return False
        if pivot:
            for i in range(k + 1, len(a)):
                for j in range(k + 1, len(a)):
                    a[i][j] -= a[i][k] * row[j] / pivot
    return True


def _shape(expr, controls, env, positive, evidence=None):
    """Known curvature always includes a convex effective domain."""
    if evidence is not None:
        evidence["method"] = "composition"
    if not expr.names().intersection(controls):
        return _AFFINE
    coef = _polynomial(expr, controls, env)
    if coef is not None:
        h = [
            [(1 + (x == y)) * coef.get(tuple(sorted((x, y))), Fraction()) for x in controls]
            for y in controls
        ]
        if not any(any(row) for row in h):
            if evidence is not None:
                evidence["method"] = "affine"
            return _AFFINE
        if evidence is not None:
            evidence.update(method="quadratic", hessian=[[str(x) for x in row] for row in h])
        if _psd([[-v for v in row] for row in h]):
            return "concave"
        if _psd(h):
            return "convex"
        return _UNKNOWN
    arg = expr.args[0]
    left = _shape(arg, controls, env, positive)
    if expr.op in ("sqrt", "log"):
        return "concave" if left in (_AFFINE, "concave") else _UNKNOWN
    if expr.op == "exp":
        return "convex" if left in (_AFFINE, "convex") else _UNKNOWN
    if expr.op == "neg":
        return _FLIP[left]
    other = expr.args[1]
    if expr.op in ("+", "-"):
        right = _shape(other, controls, env, positive)
        return _add(left, right if expr.op == "+" else _FLIP[right])
    if expr.op in ("*", "/"):
        if not other.names().intersection(controls):
            factor = other.evaluate(env)[0]
            if expr.op == "/" and not factor:
                return _UNKNOWN
            return left if factor >= 0 else _FLIP[left]
        if expr.op == "*" and not arg.names().intersection(controls):
            right = _shape(other, controls, env, positive)
            return right if arg.evaluate(env)[0] >= 0 else _FLIP[right]
    if expr.op == "**":
        exponent = other.evaluate(env)[0]
        if exponent == 1:
            return left
        # Zero powers still evaluate their base, e.g. (1/x)**0 excludes x=0.
        if exponent == 0:
            return _AFFINE if left != _UNKNOWN else _UNKNOWN
        # Nonintegral powers exclude negative bases in algebra.evaluate.
        # An integer power may span both signs even if this point is positive.
        one_sided = not exponent.is_integer() or (arg.op == "var" and arg.atom in positive)
        if 0 < exponent < 1 and left in (_AFFINE, "concave"):
            return "concave"
        if exponent < 0 and one_sided and left in (_AFFINE, "concave"):
            return "convex"
        if exponent > 1 and left == _AFFINE and (exponent % 2 == 0 or one_sided):
            return "convex"
    return _UNKNOWN


def _directions(agent, env):
    """Probe coordinate directions and the nullspace of equality gradients."""
    controls = agent.controls
    rows = []
    for c in agent.constraints:
        if c.inequality:
            continue
        _, grad = c.slack.evaluate(env, set(controls))
        rows.append([Fraction(grad.get(k, 0)) for k in controls] + [Fraction()])
    pivots = _pivots(rows)
    for i in range(len(controls)):
        seed = tuple(Fraction(i == j) for j in range(len(controls)))
        yield seed
        if pivots and i not in pivots:
            vec = _affine_point(pivots, seed)
            if tuple(vec) != seed:
                yield vec
    if len(controls) == 2:
        # A pure cross-term is flat along either axis at the origin.
        yield (Fraction(1), Fraction(1))
        yield (Fraction(1), Fraction(-1))


def _violated(c, slack):
    return slack < 0 if c.inequality else slack != 0


def _witness(agent, env, trial, positive, initial, initial_exact):
    """Check the original private problem, never the linearized constraints."""
    if any(not math.isfinite(v) or (k in positive and v <= 0) for k, v in trial.items()):
        return None
    new = env | trial
    value = agent.objective.evaluate(new)[0]
    gain = value - initial
    if not math.isfinite(gain) or gain <= 1e-9 * max(abs(initial), abs(value)):
        return None
    if initial_exact is not None:
        after = _rational(agent.objective, agent.controls, new)
        if after is None or after <= initial_exact:
            return None
    margins = {}
    for c in agent.constraints:
        a = c.left.evaluate(new)[0]
        b = c.right.evaluate(new)[0]
        slack = a - b if c.sense == ">=" else b - a
        if not math.isfinite(slack) or _violated(c, slack):
            return None
        # No feasibility tolerance for an equality. A tiny coefficient or a
        # large constant could otherwise make a pinned choice look adjustable.
        exact = _rational(c.slack, agent.controls, new)
        if exact is None:
            if not c.inequality or slack <= 1e-12 * max(abs(a), abs(b), 1.0):
                return None
        elif _violated(c, exact):
            return None
        margins[c.id] = slack
    return {"controls": trial, "value": value, "gain": gain, "slacks": margins}


def _probe(agent, env, positive, initial):
    initial_exact = _rational(agent.objective, agent.controls, env)
    count = 0
    for direction in _directions(agent, env):
        scale = max(map(abs, direction))
        for step in _STEPS:
            choice = {
                k: env[k] + step * float(d / scale)
                for k, d in zip(agent.controls, direction, strict=True)
            }
            count += 1
            try:
                result = _witness(agent, env, choice, positive, initial, initial_exact)
            except (ArithmeticError, ValueError):
                continue
            if result:
                return result, count
    return None, count


def _private_residuals(agent, residuals):
    ids = [f"stationarity.{agent.id}.{key}" for key in agent.controls]
    ids.append("tangent." + agent.id)
    for c in agent.constraints:
        ids.append(c.id)
        if c.inequality:
            ids.extend(("dual." + c.id, "complementarity." + c.id))
    return {k: residuals[k] for k in ids if residuals[k] != 0}


def _assess_agent(model, agent, env, value, residuals):
    controls = agent.controls
    evidence = {}
    objective = _shape(agent.objective, controls, env, model.positive, evidence)
    nonzero = _private_residuals(agent, residuals)
    polynomial_check = _quadratic_stationarity(agent, env)
    constraints, issues = [], []
    if objective not in ("concave", _AFFINE):
        issues.append("objective_concavity")
    if nonzero:
        issues.append("nonzero_private_residuals")
    if polynomial_check is False:
        issues.append("quadratic_stationarity")
    for c in agent.constraints:
        proof = {}
        shape = _shape(c.slack, controls, env, model.positive, proof)
        convex = shape == _AFFINE or (c.inequality and shape == "concave")
        if not convex:
            issues.append("constraint_shape." + c.id)
        margin = c.slack.evaluate(env)[0]
        price = env[c.multiplier]
        exact = _rational(c.slack, controls, env)
        # Recheck before scaling. A normalized residual can underflow to zero.
        for slack in (margin, exact):
            if slack is None:
                continue
            if _violated(c, slack) or (c.inequality and (price < 0 or (slack and price))):
                issues.append("private_feasibility_or_complementarity." + c.id)
                break
        constraints.append(
            {
                "id": c.id,
                "relation": c.sense,
                "slack": margin,
                "multiplier": price,
                "slack_curvature": shape,
                "curvature_check": proof,
                "convex_set_certified": convex,
            }
        )
    # Even with concavity, a residual inside the system tolerance can hide
    # a genuine improvement. Keep numerical evidence separate from the theorem.
    deviation, count = _probe(agent, env, model.positive, value)
    if deviation:
        status = "profitable_deviation"
        reason = "A private choice improves the objective with the other variables fixed."
    elif issues:
        status = "unresolved"
        reason = "See unresolved_checks. Finite trials cannot establish optimality."
    else:
        status = "sufficient_if_exact"
        reason = "The objective is concave on a convex feasible set. Exact KKT would suffice."
    return {
        "agent": agent.id,
        "status": status,
        "reason": reason,
        "fixed": {k: env[k] for k in model.initial if k not in controls},
        "controls": {k: env[k] for k in controls},
        "positive_controls": [k for k in controls if k in model.positive],
        "value": value,
        "objective_curvature": objective,
        "curvature_check": evidence,
        "constraints": constraints,
        "nonzero_private_residuals": nonzero,
        "quadratic_stationarity_zero": polynomial_check,
        "unresolved_checks": issues,
        "trials": count,
        "deviation": deviation,
    }


def assess(model, env, objectives, residuals):
    """Inspect an individually verified candidate. Reject no first-order rows here."""
    rows = [
        _assess_agent(model, agent, env, objectives[agent.id], residuals) for agent in model.agents
    ]
    statuses = {r["status"] for r in rows}
    return {
        "status": "profitable_deviation"
        if "profitable_deviation" in statuses
        else ("unresolved" if "unresolved" in statuses else "sufficient_if_exact"),
        "scope": "Private best responses only. Floating-point KKT checks cannot prove exact optimality, existence or uniqueness.",
        "agents": rows,
    }
