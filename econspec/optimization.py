"""Small separable maximization problems with affine constraints.

Enumerate faces and solve linear KKT systems exactly, otherwise use damped Newton steps.
Neither a failed search nor a stationary point of a nonconcave objective
settles the global optimization problem.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from math import fsum, isfinite, log, sqrt

from .model import NAME_PATTERN, NUMBER_PATTERN, SpecError, fields, identifier, rational

KIND = "optimization.separable"
MAX_VARIABLES = 4
MAX_CONSTRAINTS = 6
TOLERANCE = 1e-8
_CANDIDATE_DIGITS = 80
_CANDIDATE_LIMIT = 10**48
_BASES = ("linear", "quadratic", "log", "sqrt")
_SENSES = ("=", "<=", ">=")
_ID = {"type": "string", "pattern": NAME_PATTERN}
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_VECTOR = {"type": "object", "additionalProperties": _NUMBER}
_SOURCE = {"type": "string", "minLength": 1, "maxLength": 300}
_Scalar = float | Fraction


def _schema(required, **properties):
    return {
        "type": "object",
        "properties": {**properties, "source": _SOURCE},
        "required": required,
        "additionalProperties": False,
    }


MODEL_SCHEMA = _schema(
    ["kind", "variables", "objective", "constraints"],
    kind={"type": "string", "const": KIND},
    variables={
        "type": "array",
        "minItems": 1,
        "maxItems": MAX_VARIABLES,
        "items": _schema(["id", "start"], id=_ID, start=_NUMBER, lower=_NUMBER, upper=_NUMBER),
    },
    objective={
        "type": "object",
        "description": "Maximize the sum of linear*x + quadratic*x² + log*ln(x) + sqrt*√x.",
        "minProperties": 1,
        "maxProperties": MAX_VARIABLES,
        "additionalProperties": {
            **_schema([], **{k: _NUMBER for k in _BASES}),
            "anyOf": [{"required": [k]} for k in _BASES],
        },
    },
    constraints={
        "type": "array",
        "maxItems": MAX_CONSTRAINTS,
        "items": _schema(
            ["id", "coefficients", "sense", "rhs"],
            id=_ID,
            coefficients=_VECTOR,
            sense={"type": "string", "enum": list(_SENSES)},
            rhs=_NUMBER,
        ),
    },
)
CANDIDATE_SCHEMA = {
    "type": "object",
    "properties": {"values": _VECTOR, "multipliers": _VECTOR},
    "required": ["values", "multipliers"],
    "additionalProperties": False,
}


def _number(value, path: str, *, candidate=False, exact=False) -> _Scalar:
    q = rational(value, path, digits=_CANDIDATE_DIGITS if candidate else 32)
    limit = _CANDIDATE_LIMIT if candidate else 10**9
    if q and (abs(q) > limit or abs(q) * limit < 1):
        raise SpecError(
            "numeric_range", path, f"Rescale nonzero magnitudes to [1/{limit:g}, {limit:g}]."
        )
    return q if exact else float(q)


def _display(value: _Scalar) -> float | str:
    """Keep the usual JSON numbers where doing so preserves the input coefficient."""
    if isinstance(value, Fraction):
        x = float(value)
        return x if Fraction(str(x)) == value else str(value)
    return value


def _source(raw: dict, path: str) -> str | None:
    if "source" not in raw:
        return None
    value = raw["source"]
    if (
        not isinstance(value, str)
        or not value.strip()
        or not value.isprintable()
        or len(value) > 300
    ):
        raise SpecError("invalid_source", f"{path}.source", "Use 1–300 printable characters.")
    return value


def _annotated(source: str | None, **raw) -> dict:
    if source is not None:
        raw["source"] = source
    return raw


@dataclass(frozen=True, slots=True)
class Variable:
    id: str
    start: float
    lower: Fraction | None
    upper: Fraction | None
    linear: Fraction
    quadratic: float
    log: float
    sqrt: float
    source: str | None
    objective_source: str | None

    @property
    def positive(self) -> bool:
        """The open domain used for derivatives, including square roots."""
        return bool(self.log or self.sqrt)


@dataclass(frozen=True, slots=True)
class Constraint:
    id: str
    coefficients: tuple[Fraction, ...]
    sense: str
    rhs: Fraction
    path: str
    source: str | None

    @property
    def sign(self) -> int:
        # Normalize the slack to sign * (lhs - rhs) >= 0, or = 0 for equalities.
        return 1 if self.sense == ">=" else -1


@dataclass(frozen=True, slots=True)
class Problem:
    variables: tuple[Variable, ...]
    constraints: tuple[Constraint, ...]  # Includes generated variable bounds.
    source: str | None

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(v.id for v in self.variables)

    @property
    def concave(self) -> bool:
        return all(v.log >= 0 and v.sqrt >= 0 and v.quadratic <= 0 for v in self.variables)

    @property
    def linear(self) -> bool:
        return all(not (v.quadratic or v.log or v.sqrt) for v in self.variables)

    def to_dict(self) -> dict:
        variables, objective, constraints = [], {}, []
        for v in self.variables:
            data = _annotated(v.source, id=v.id, start=v.start)
            if v.lower is not None:
                data["lower"] = _display(v.lower)
            if v.upper is not None:
                data["upper"] = _display(v.upper)
            variables.append(data)
            objective[v.id] = _annotated(
                v.objective_source, **{k: _display(getattr(v, k)) for k in _BASES}
            )
        for c in self.constraints:
            if "." not in c.id:  # Dotted IDs are reserved for generated bounds.
                constraints.append(
                    _annotated(
                        c.source,
                        id=c.id,
                        coefficients=dict(zip(self.names, map(_display, c.coefficients))),
                        sense=c.sense,
                        rhs=_display(c.rhs),
                    )
                )
        return _annotated(
            self.source,
            kind=KIND,
            variables=variables,
            objective=objective,
            constraints=constraints,
        )


def parse(raw: dict) -> Problem:
    fields(raw, "model", ("kind", "variables", "objective", "constraints"), ("source",))
    if raw["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    variables, rows = raw["variables"], raw["constraints"]
    if not isinstance(variables, list) or not 1 <= len(variables) <= MAX_VARIABLES:
        raise SpecError("variable_count", "model.variables", f"List 1–{MAX_VARIABLES} variables.")
    if not isinstance(rows, list) or len(rows) > MAX_CONSTRAINTS:
        raise SpecError("constraint_count", "model.constraints", f"List 0–{MAX_CONSTRAINTS} rows.")
    names = []
    for i, var in enumerate(variables):
        path = f"model.variables[{i}]"
        fields(var, path, ("id", "start"), ("lower", "upper", "source"))
        name = identifier(var["id"], f"{path}.id")
        if name in names:
            raise SpecError("duplicate_variable", f"{path}.id", f"Duplicate variable {name}.")
        names.append(name)
    objective = fields(raw["objective"], "model.objective", tuple(names))
    parsed, bounds = [], []
    for i, (name, var) in enumerate(zip(names, variables)):
        path = f"model.variables[{i}]"
        term_path = f"model.objective.{name}"
        term = fields(objective[name], term_path, (), (*_BASES, "source"))
        if not any(key in term for key in _BASES):
            raise SpecError(
                "missing_term", term_path, "Specify at least one term. Zero is allowed."
            )
        start = _number(var["start"], f"{path}.start")
        lower = _number(var["lower"], f"{path}.lower", exact=True) if "lower" in var else None
        upper = _number(var["upper"], f"{path}.upper", exact=True) if "upper" in var else None
        if lower is not None and upper is not None and lower > upper:
            raise SpecError(
                "invalid_bounds", f"{path}.upper", "The upper bound is below the lower."
            )
        v = Variable(
            name,
            start,
            lower,
            upper,
            *(_number(term.get(k, 0), f"{term_path}.{k}", exact=k == "linear") for k in _BASES),
            _source(var, path),
            _source(term, term_path),
        )
        if v.positive and start <= 0:
            raise SpecError("invalid_start", f"{path}.start", "Log and sqrt need a positive start.")
        parsed.append(v)
        unit = tuple(Fraction(j == i) for j in range(len(names)))
        for key, sense, value in (("lower", ">=", lower), ("upper", "<=", upper)):
            if value is not None:
                bounds.append(
                    Constraint(f"{key}.{name}", unit, sense, value, f"{path}.{key}", v.source)
                )
    constraints = []
    for i, raw_row in enumerate(rows):
        path = f"model.constraints[{i}]"
        fields(raw_row, path, ("id", "coefficients", "sense", "rhs"), ("source",))
        name = identifier(raw_row["id"], f"{path}.id")
        if any(c.id == name for c in constraints):
            raise SpecError("duplicate_constraint", f"{path}.id", f"Duplicate constraint {name}.")
        if raw_row["sense"] not in _SENSES:
            raise SpecError("invalid_sense", f"{path}.sense", "Use =, <=, or >=.")
        lhs = fields(raw_row["coefficients"], f"{path}.coefficients", (), tuple(names))
        coefficients = tuple(
            _number(lhs.get(k, 0), f"{path}.coefficients.{k}", exact=True) for k in names
        )
        if not any(coefficients):
            raise SpecError(
                "empty_constraint", f"{path}.coefficients", "Use a nonzero coefficient."
            )
        constraints.append(
            Constraint(
                name,
                coefficients,
                raw_row["sense"],
                _number(raw_row["rhs"], f"{path}.rhs", exact=True),
                path,
                _source(raw_row, path),
            )
        )
    return Problem(tuple(parsed), tuple(constraints + bounds), _source(raw, "model"))


def compile_problem(problem: Problem) -> dict:
    """Expose KKT coefficients, original rows and their source paths as data."""
    rows = {}
    for c in problem.constraints:
        rows[c.id] = {
            "path": c.path,
            "source": c.source,
            "original": {
                "coefficients": dict(zip(problem.names, map(_display, c.coefficients))),
                "sense": c.sense,
                "rhs": _display(c.rhs),
            },
            "slack": {
                "constant": _display(-c.sign * c.rhs),
                "coefficients": dict(
                    zip(problem.names, (_display(c.sign * a) for a in c.coefficients))
                ),
                "sense": "=" if c.sense == "=" else ">=",
                "rhs": 0,
            },
            "multiplier": c.id,
            "sign": "free" if c.sense == "=" else ">= 0",
            "complementarity": None if c.sense == "=" else "multiplier * slack = 0",
        }
    stationarity = {}
    for i, v in enumerate(problem.variables):
        stationarity[v.id] = {
            "path": f"model.objective.{v.id}",
            "source": v.objective_source,
            "derivative_domain": "x > 0" if v.positive else "all reals",
            "derivative": {
                "1": _display(v.linear),
                "x": 2 * v.quadratic,
                "1/x": v.log,
                "1/sqrt(x)": v.sqrt / 2,
            },
            "multiplier_coefficients": {
                c.id: _display(c.sign * c.coefficients[i])
                for c in problem.constraints
                if c.coefficients[i]
            },
            "equation": "derivative + sum(coefficient * multiplier) = 0",
        }
    return {
        "model": problem.to_dict(),
        "sense": "maximize",
        "lagrangian": "objective + sum(multiplier * slack)",
        "constraints": rows,
        "stationarity": stationarity,
        "concavity_sufficient": problem.concave,
    }


def _relative(gap: float, terms: list[float]) -> float:
    # Small derivatives alone do not certify unconstrained problems such as max log(x).
    scale = fsum(map(abs, terms))
    return abs(gap) / scale if scale else 0.0


def _pivots(rows):
    """Eliminate rectangular rational rows [A | b] without a rank tolerance."""
    pivots = {}
    for row in rows:
        for i, pivot in pivots.items():
            factor = row[i]
            if factor:
                row = [a - factor * b for a, b in zip(row, pivot)]
        if not any(row[:-1]):
            if row[-1]:
                return None  # Inconsistent, even if the difference is tiny.
            continue
        i = max(range(len(row) - 1), key=lambda j: abs(row[j]))
        pivots[i] = [a / row[i] for a in row]
    return pivots


def _affine_point(pivots, seed):
    """Back substitute, keeping free coordinates at the seed."""
    if pivots is None:
        return None
    point = list(seed)
    for i, row in reversed(pivots.items()):
        point[i] = row[-1] - sum(a * x for j, (a, x) in enumerate(zip(row, point)) if j != i)
    return point


def _near_feasible(problem: Problem, values, forced=()) -> bool:
    """Find a point obeying all affine rows within the candidate's tolerance box."""
    seed = [Fraction(str(values[k])) for k in problem.names]
    equalities, limits = [], []
    for c in problem.constraints:
        if c.sense == "=" or c.id in forced:
            equalities.append([*c.coefficients, c.rhs])
        else:
            limits.append((c.coefficients, c.rhs, c.sign))
    tolerance = Fraction(str(TOLERANCE))
    for i, x in enumerate(seed):
        unit = tuple(Fraction(i == j) for j in range(len(seed)))
        scale = abs(x) if problem.variables[i].positive else max(1, abs(x))
        width = tolerance * scale
        limits.extend(((unit, x - width, 1), (unit, x + width, -1)))

    def intersect(face, stop):
        point = _affine_point(_pivots(face), seed)
        if point is None:
            return None
        for j in range(stop):
            row, rhs, sign = limits[j]
            if sign * (sum(a * x for a, x in zip(row, point)) - rhs) < 0:
                # The previous rows are convex. If adding this inequality
                # leaves any point, the segment to it crosses the boundary.
                # Each recursion fixes one more coordinate (at most four).
                point = intersect([*face, [*row, rhs]], j)
                if point is None:
                    return None
        return point

    return intersect(equalities, len(limits)) is not None


def _supporting_dual(problem: Problem, active, multipliers):
    """Test the exact normal cone even for tiny slopes along a feasible ray."""
    dual_rows = _pivots(
        [*(c.sign * c.coefficients[i] for c in active), -v.linear]
        for i, v in enumerate(problem.variables)
    )
    dual = _affine_point(dual_rows, [multipliers[c.id] for c in active])
    if dual is None or any(mu < 0 and c.sense != "=" for c, mu in zip(active, dual)):
        return None
    return dual


def _linear_face(problem: Problem, active, values, multipliers):
    """Require a feasible primal and a supporting dual on the same face."""
    dual = _supporting_dual(problem, active, multipliers)
    if dual is None:
        return None
    rows = _pivots([*c.coefficients, c.rhs] for c in active)
    point = _affine_point(rows, [values[k] for k in problem.names])
    if point is None:
        return None
    for c in problem.constraints:
        lhs = sum(a * x for a, x in zip(c.coefficients, point))
        if c.sense != "=" and c.sign * (lhs - c.rhs) < 0:
            return None
    prices = dict.fromkeys(multipliers, Fraction())
    prices.update((c.id, mu) for c, mu in zip(active, dual))
    return dict(zip(problem.names, point)), prices


def _near_linear_kkt(problem: Problem, values, multipliers) -> bool:
    # A rounded candidate may be near a genuine KKT pair. It cannot certify
    # an inconsistent system or be replaced by a distant point on another face.
    active = [c for c in problem.constraints if c.sense == "=" or multipliers[c.id]]
    dual = _supporting_dual(problem, active, multipliers)
    if dual is None or not all(
        abs(multipliers[c.id] - x) <= TOLERANCE * max(abs(multipliers[c.id]), abs(x))
        for c, x in zip(active, dual)
    ):
        return False
    # Rows with a zero multiplier stay inequalities, even close to the boundary.
    return _near_feasible(problem, values, {c.id for c in active})


def _tangent_error(problem: Problem, active, nonlinear) -> tuple[float, dict]:
    """Check directional derivatives without the potentially cancelling multipliers.

    For a feasible direction d, equalities stay fixed and active slacks may
    increase. Scale by |linear·d| plus the absolute nonlinear contributions.
    Within each orthant and sign of linear·d, both slope and scale are linear.
    Thus any violation occurs on an extreme ray, obtained by fixing n-1
    independent rows. Testing a basis alone can miss combinations of directions.
    """
    equalities = [c.coefficients for c in problem.constraints if c.sense == "="]
    limits = [
        tuple(c.sign * a for a in c.coefficients) for c in problem.constraints if c.id in active
    ]
    if not equalities and not limits:
        return 0.0, {}  # Already covered by coordinate stationarity.
    n = len(problem.variables)
    rank = len(_pivots([*row, Fraction()] for row in equalities))
    if rank == n:
        return 0.0, {}
    units = [tuple(Fraction(i == j) for j in range(n)) for i in range(n)]
    linear = tuple(v.linear for v in problem.variables)
    facets = dict.fromkeys([*limits, *units])
    if any(linear):
        facets[linear] = None
    # Keep the original rational normals and the computed slopes exact during
    # projection. A small surviving component may otherwise round to zero.
    slopes = [tuple(map(Fraction, row)) for row in nonlinear]
    error, witness = 0.0, {}
    for face in combinations(facets, n - 1 - rank):
        pivots = _pivots([*row, Fraction()] for row in (*equalities, *face))
        if len(pivots) != n - 1:
            continue
        free = next(i for i in range(n) if i not in pivots)
        direction = _affine_point(pivots, units[free])
        parts = [sum(a * d for a, d in zip(linear, direction))]
        for d, row in zip(direction, slopes):
            parts.extend(d * term for term in row)
        slope = sum(parts)
        if not slope:
            continue
        sign = 1 if slope > 0 else -1
        if any(sign * sum(a * d for a, d in zip(row, direction)) < 0 for row in limits):
            continue
        relative = float(abs(slope) / sum(map(abs, parts)))
        if relative > error:
            error = relative
            witness = {k: str(sign * d) for k, d in zip(problem.names, direction)}
            if error == 1:
                break
    return error, witness


def verify(problem: Problem, candidate: dict) -> dict:
    """Check the supplied point directly, including consistency of its active linear system."""
    fields(candidate, "candidate", ("values", "multipliers"))
    linear = problem.linear

    def read(key, names):
        raw = fields(candidate[key], f"candidate.{key}", names)
        return {
            k: _number(raw[k], f"candidate.{key}.{k}", candidate=True, exact=linear) for k in names
        }

    values = read("values", problem.names)
    multipliers = read("multipliers", tuple(c.id for c in problem.constraints))
    slacks, primal, relative_primal, dual, products = {}, {}, {}, {}, {}
    gradients = {k: [] for k in problem.names}
    residuals = [0.0]
    binding, violations = [], {}
    for c in problem.constraints:
        lhs = [a * values[k] for k, a in zip(problem.names, c.coefficients)]
        gap = sum(lhs) - c.rhs if linear else fsum([*lhs, -c.rhs])
        slack = gap if c.sense == ">=" else -gap
        mu = multipliers[c.id]
        slacks[c.id] = float(slack)
        primal[c.id] = float(abs(gap) if c.sense == "=" else max(0.0, -slack))
        relative_primal[c.id] = _relative(primal[c.id], [*lhs, -c.rhs])
        residuals.extend((primal[c.id], relative_primal[c.id]))
        if c.sense != "=":
            dual[c.id] = float(max(0.0, -mu))
            products[c.id] = float(mu * slack)
            # Multiplying a large slack by a small nonzero shadow price can
            # hide a violation. A binding row must be close on its own scale.
            distance = max(abs(float(slack)), _relative(slack, [*lhs, -c.rhs]))
            if distance <= TOLERANCE:
                binding.append(c.id)
            elif mu:
                violations[c.id] = distance
        for k, a in zip(problem.names, c.coefficients):
            gradients[k].append(mu * a if c.sense == ">=" else -mu * a)
    domains, stationarity, relative = {}, {}, {}
    objective = []
    nonlinear = []
    for v in problem.variables:
        x = values[v.id]
        domains[v.id] = not ((v.log and x <= 0) or (v.sqrt and x < 0))
        if domains[v.id]:
            objective.append(v.linear * x)
            if v.quadratic:
                objective.append(v.quadratic * x * x)
            if v.log:
                objective.append(v.log * log(x))
            if v.sqrt:
                objective.append(v.sqrt * sqrt(x))
        if v.positive and x <= 0:
            stationarity[v.id] = relative[v.id] = None
            continue
        slope = []
        if v.quadratic:
            slope.append(2 * v.quadratic * x)
        if v.log:
            slope.append(v.log / x)
        if v.sqrt:
            slope.append(v.sqrt / (2 * sqrt(x)))
        nonlinear.append(slope)
        terms = [*gradients[v.id], v.linear, *slope]
        stationarity[v.id] = float(sum(terms)) if linear else fsum(terms)
        relative[v.id] = _relative(stationarity[v.id], terms)
    feasible = all(domains.values()) and max(residuals) <= TOLERANCE
    extra = {}
    # Several almost satisfied rows can still be mutually inconsistent.
    tight = len(binding) + sum(c.sense == "=" for c in problem.constraints)
    if feasible and tight > 1:
        feasible = _near_feasible(problem, values)
        if not feasible:
            extra["reason"] = "no_nearby_feasible_point"
    differentiable = None not in stationarity.values()
    if violations:
        extra["binding_violations"] = violations
        residuals.extend(violations.values())
    residuals.extend(dual.values())
    residuals.extend(map(abs, products.values()))
    if differentiable:
        residuals.extend(map(abs, stationarity.values()))
        residuals.extend(relative.values())
    maximum = max(residuals) if differentiable else None
    valid = feasible and differentiable and not any(dual.values()) and maximum <= TOLERANCE
    if valid and linear and not _near_linear_kkt(problem, values, multipliers):
        valid = False
        extra["reason"] = "inconsistent_linear_kkt"
    if valid and not linear:
        active = {k for k in binding if multipliers[k]}
        if tight > 1 and active and not _near_feasible(problem, values, active):
            valid = False
            extra["reason"] = "inconsistent_active_rows"
        else:
            # A binding inequality can prevent ascent even if its price rounds
            # to zero. Add nearby rows only if they can bind on the same face.
            for k in sorted(binding, key=lambda k: abs(slacks[k])):
                if k not in active and _near_feasible(problem, values, active | {k}):
                    active.add(k)
            tangent, direction = _tangent_error(problem, active, nonlinear)
            if tangent > TOLERANCE:
                valid = False
                maximum = tangent
                extra["relative_tangent_error"] = tangent
                extra["ascent_direction"] = direction
    score = float(sum(objective)) if linear else fsum(objective)
    return {
        "valid": valid,
        **extra,
        "feasible": feasible,
        "domains": domains,
        "differentiable": differentiable,
        "objective": score if all(domains.values()) else None,
        "concavity_sufficient": problem.concave,
        "status": ("optimal" if problem.concave else "candidate") if valid else "rejected",
        "slacks": slacks,
        "binding": binding,
        "primal_violations": primal,
        "relative_primal_violations": relative_primal,
        "dual_violations": dual,
        "complementarity": products,
        "stationarity": stationarity,
        "relative_stationarity": relative,
        "max_residual": maximum,
        "tolerance": TOLERANCE,
    }


def _linear_step(matrix: list[list[float]], residual: list[float]) -> list[float] | None:
    """Solve J d = -r with scaled pivots. Free components can stay at their start."""
    n = len(matrix)
    rows = []
    for row, value in zip(matrix, residual):
        scale = max(map(abs, row)) or 1.0
        rows.append([item / scale for item in [*row, -value]])
    pivots = []
    for col in range(n):
        i = len(pivots)
        j = max(range(i, n), key=lambda k: abs(rows[k][col]))
        if abs(rows[j][col]) < 1e-14:
            continue
        rows[i], rows[j] = rows[j], rows[i]
        rows[i] = [value / rows[i][col] for value in rows[i]]
        for j in range(i + 1, n):
            factor = rows[j][col]
            if factor:
                rows[j] = [a - factor * b for a, b in zip(rows[j], rows[i])]
        pivots.append(col)
    if any(abs(row[-1]) > 1e-10 for row in rows[len(pivots) :]):
        return None
    step = [0.0] * n
    for i in reversed(range(len(pivots))):
        step[pivots[i]] = rows[i][-1] - sum(a * b for a, b in zip(rows[i], step))
    return step


def _newton(problem: Problem, active: tuple[Constraint, ...]) -> tuple[dict, int]:
    n = len(problem.variables)
    normals = [[c.sign * float(a) for a in c.coefficients] for c in active]
    constants = [-c.sign * float(c.rhs) for c in active]
    linear = [float(v.linear) for v in problem.variables]

    def system(state):
        x, mu = state[:n], state[n:]
        residual, matrix = [], []
        for i, (v, t) in enumerate(zip(problem.variables, x)):
            first, second = linear[i] + 2 * v.quadratic * t, 2 * v.quadratic
            if v.positive:
                root = sqrt(t)
                first += v.log / t + v.sqrt / (2 * root)
                second -= v.log / (t * t) + v.sqrt / (4 * t * root)
            column = [row[i] for row in normals]
            residual.append(first + fsum(a * b for a, b in zip(column, mu)))
            diagonal = [0.0] * n
            diagonal[i] = second
            matrix.append(diagonal + column)
        for row, constant in zip(normals, constants):
            residual.append(constant + fsum(a * b for a, b in zip(row, x)))
            matrix.append(row + [0.0] * len(active))
        return residual, matrix, max(map(abs, residual))

    def ascent(old, new, residual):
        # On an affine face the multiplier terms vanish along tangent steps.
        predicted = fsum((b - a) * r for a, b, r in zip(old[:n], new, residual))
        if predicted <= 0:
            return False
        change = []
        for v, coeff, a, b in zip(problem.variables, linear, old, new):
            change.append((b - a) * (coeff + v.quadratic * (a + b)))
            if v.positive:
                change.extend((v.sqrt * (sqrt(b) - sqrt(a)), v.log * (log(b) - log(a))))
        return fsum(change) >= 0.01 * predicted

    z = [v.start for v in problem.variables] + [0.0] * len(active)
    residual, matrix, norm = system(z)
    iterations = 0
    while iterations < 64 and norm:
        step = _linear_step(matrix, residual)
        if step is None or not all(map(isfinite, step)):
            break
        length = 1.0
        for v, x, dx in zip(problem.variables, z, step):
            if v.positive and dx < 0:
                length = min(length, -0.99 * x / dx)
        feasibility = max(map(abs, residual[n:]), default=0.0)
        for _ in range(32):
            trial = [x + length * dx for x, dx in zip(z, step)]
            if all(not t or 1e-48 <= abs(t) <= 1e48 for t in trial) and all(
                not v.positive or x > 0 for v, x in zip(problem.variables, trial)
            ):
                r, jac, merit = system(trial)
                # A tighter capacity can temporarily raise marginal productivity
                # faster than the multiplier adjusts. Allow feasibility progress
                # first and objective ascent along a feasible face thereafter.
                gap = max(map(abs, r[n:]), default=0.0)
                if (
                    merit < norm
                    or (feasibility > 1e-12 and gap < 0.9999 * feasibility)
                    or (
                        max(gap, feasibility) <= 1e-12
                        and norm > 1e-9
                        and ascent(z, trial, residual)
                    )
                ):
                    z, residual, matrix, norm = trial, r, jac, merit
                    iterations += 1
                    break
            length /= 2
        else:
            break
    multipliers = {c.id: 0.0 for c in problem.constraints}
    for c, mu in zip(active, z[n:]):
        multipliers[c.id] = 0.0 if c.sense != "=" and -TOLERANCE <= mu < 0 else mu
    return {"values": dict(zip(problem.names, z)), "multipliers": multipliers}, iterations


def solve(problem: Problem) -> dict:
    """Try all faces up to the ambient dimension. Never promote an unchecked iterate."""
    equalities = tuple(c for c in problem.constraints if c.sense == "=")
    inequalities = tuple(c for c in problem.constraints if c.sense != "=")
    start = {v.id: v.start for v in problem.variables}
    attempts = iterations = 0
    best = None
    linear = problem.linear
    if linear:
        seed = {k: Fraction(str(x)) for k, x in start.items()}
        zero = dict.fromkeys((c.id for c in problem.constraints), Fraction())
    # At a KKT point the inequality contribution is a nonnegative combination
    # of at most n normals. Reporting all faces is not a global convergence claim.
    for size in range(min(len(inequalities), len(start)) + 1):
        for face in combinations(inequalities, size):
            attempts += 1
            if linear:
                pair = _linear_face(problem, equalities + face, seed, zero)
                if pair is None or any(
                    x and (abs(x) > _CANDIDATE_LIMIT or abs(x) * _CANDIDATE_LIMIT < 1)
                    for row in pair
                    for x in row.values()
                ):
                    continue
                candidate = {
                    key: {name: float(x) for name, x in row.items()}
                    for key, row in zip(("values", "multipliers"), pair)
                }
            else:
                candidate, steps = _newton(problem, equalities + face)
                iterations += steps
            checks = verify(problem, candidate)
            if (
                linear
                and not checks["valid"]
                and all(
                    max(abs(x.numerator), x.denominator) < 10**_CANDIDATE_DIGITS
                    for row in pair
                    for x in row.values()
                )
            ):
                # A decimal approximation can exceed the absolute tolerance
                # after multiplication by large prices. Emit exact fractions
                # in that case, within the public candidate precision limit.
                candidate = {
                    key: {name: _display(x) for name, x in row.items()}
                    for key, row in zip(("values", "multipliers"), pair)
                }
                checks = verify(problem, candidate)
            if (
                checks["valid"]
                or best is None
                or checks["max_residual"] < best["checks"]["max_residual"]
            ):
                best = {
                    "status": checks["status"] if checks["valid"] else "not_converged",
                    "converged": checks["valid"],
                    "start": start,
                    "candidate": candidate,
                    "checks": checks,
                }
            if checks["valid"]:
                break
        if best and best["converged"]:
            break
    if best is None:
        candidate = {"values": start, "multipliers": dict.fromkeys(zero, 0.0)}
        best = {
            "status": "not_converged",
            "converged": False,
            "start": start,
            "candidate": candidate,
            "checks": verify(problem, candidate),
        }
    best["solver"] = {
        "method": "active_set_rational" if linear else "active_set_damped_newton",
        "active_sets_tried": attempts,
        "iterations": iterations,
        "termination": "verified_kkt" if best["converged"] else "no_verified_kkt_found",
    }
    return best
