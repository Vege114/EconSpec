"""Small separable maximization problems with affine constraints.

Enumerate faces and solve each smooth KKT system by damped Newton steps.
Neither a failed search nor a stationary point of a nonconcave objective
settles the global optimization problem.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import fsum, isfinite, log, sqrt

from .model import NAME_PATTERN, NUMBER_PATTERN, SpecError, fields, identifier, rational

KIND = "optimization.separable"
MAX_VARIABLES = 4
MAX_CONSTRAINTS = 6
TOLERANCE = 1e-8
_BASES = ("linear", "quadratic", "log", "sqrt")
_SENSES = ("=", "<=", ">=")
_ID = {"type": "string", "pattern": NAME_PATTERN}
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_VECTOR = {"type": "object", "additionalProperties": _NUMBER}
_SOURCE = {"type": "string", "minLength": 1, "maxLength": 300}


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


def _number(value, path: str, *, candidate=False) -> float:
    result = float(rational(value, path, digits=80 if candidate else 32))
    limit = 1e48 if candidate else 1e9
    if result and not 1 / limit <= abs(result) <= limit:
        raise SpecError(
            "numeric_range", path, f"Rescale nonzero magnitudes to [1/{limit}, {limit}]."
        )
    return result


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
    lower: float | None
    upper: float | None
    linear: float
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
    coefficients: tuple[float, ...]
    sense: str
    rhs: float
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

    def to_dict(self) -> dict:
        variables, objective, constraints = [], {}, []
        for v in self.variables:
            data = _annotated(v.source, id=v.id, start=v.start)
            if v.lower is not None:
                data["lower"] = v.lower
            if v.upper is not None:
                data["upper"] = v.upper
            variables.append(data)
            objective[v.id] = _annotated(v.objective_source, **{k: getattr(v, k) for k in _BASES})
        for c in self.constraints:
            if "." not in c.id:  # Dotted IDs are reserved for generated bounds.
                constraints.append(
                    _annotated(
                        c.source,
                        id=c.id,
                        coefficients=dict(zip(self.names, c.coefficients)),
                        sense=c.sense,
                        rhs=c.rhs,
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
        lower = _number(var["lower"], f"{path}.lower") if "lower" in var else None
        upper = _number(var["upper"], f"{path}.upper") if "upper" in var else None
        if lower is not None and upper is not None and lower > upper:
            raise SpecError(
                "invalid_bounds", f"{path}.upper", "The upper bound is below the lower."
            )
        v = Variable(
            name,
            start,
            lower,
            upper,
            *(_number(term.get(k, 0), f"{term_path}.{k}") for k in _BASES),
            _source(var, path),
            _source(term, term_path),
        )
        if v.positive and start <= 0:
            raise SpecError("invalid_start", f"{path}.start", "Log and sqrt need a positive start.")
        parsed.append(v)
        unit = tuple(float(j == i) for j in range(len(names)))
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
        coefficients = tuple(_number(lhs.get(k, 0), f"{path}.coefficients.{k}") for k in names)
        if not any(coefficients):
            raise SpecError(
                "empty_constraint", f"{path}.coefficients", "Use a nonzero coefficient."
            )
        constraints.append(
            Constraint(
                name,
                coefficients,
                raw_row["sense"],
                _number(raw_row["rhs"], f"{path}.rhs"),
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
                "coefficients": dict(zip(problem.names, c.coefficients)),
                "sense": c.sense,
                "rhs": c.rhs,
            },
            "slack": {
                "constant": -c.sign * c.rhs,
                "coefficients": dict(zip(problem.names, (c.sign * a for a in c.coefficients))),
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
                "1": v.linear,
                "x": 2 * v.quadratic,
                "1/x": v.log,
                "1/sqrt(x)": v.sqrt / 2,
            },
            "multiplier_coefficients": {
                c.id: c.sign * c.coefficients[i] for c in problem.constraints if c.coefficients[i]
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


def verify(problem: Problem, candidate: dict) -> dict:
    """Re-evaluate raw objectives and affine rows without solving for any variable."""
    fields(candidate, "candidate", ("values", "multipliers"))

    def read(key, names):
        raw = fields(candidate[key], f"candidate.{key}", names)
        return {k: _number(raw[k], f"candidate.{key}.{k}", candidate=True) for k in names}

    values = read("values", problem.names)
    multipliers = read("multipliers", tuple(c.id for c in problem.constraints))
    slacks, primal, relative_primal, dual, products = {}, {}, {}, {}, {}
    gradients = {k: [] for k in problem.names}
    residuals = [0.0]
    for c in problem.constraints:
        lhs = [a * values[k] for k, a in zip(problem.names, c.coefficients)]
        gap = fsum([*lhs, -c.rhs])
        slack = gap if c.sense == ">=" else -gap
        mu = multipliers[c.id]
        slacks[c.id] = slack
        primal[c.id] = abs(gap) if c.sense == "=" else max(0.0, -slack)
        relative_primal[c.id] = _relative(primal[c.id], [*lhs, -c.rhs])
        residuals.extend((primal[c.id], relative_primal[c.id]))
        if c.sense != "=":
            dual[c.id] = max(0.0, -mu)
            products[c.id] = mu * slack
        for k, a in zip(problem.names, c.coefficients):
            gradients[k].append(mu * a if c.sense == ">=" else -mu * a)
    domains, stationarity, relative = {}, {}, {}
    objective = []
    for v in problem.variables:
        x = values[v.id]
        domains[v.id] = not ((v.log and x <= 0) or (v.sqrt and x < 0))
        if domains[v.id]:
            objective.extend((v.linear * x, v.quadratic * x * x))
            if v.log:
                objective.append(v.log * log(x))
            if v.sqrt:
                objective.append(v.sqrt * sqrt(x))
        if v.positive and x <= 0:
            stationarity[v.id] = relative[v.id] = None
            continue
        terms = gradients[v.id]
        terms.extend((v.linear, 2 * v.quadratic * x))
        if v.log:
            terms.append(v.log / x)
        if v.sqrt:
            terms.append(v.sqrt / (2 * sqrt(x)))
        stationarity[v.id] = fsum(terms)
        relative[v.id] = _relative(stationarity[v.id], terms)
    feasible = all(domains.values()) and max(residuals) <= TOLERANCE
    differentiable = None not in stationarity.values()
    residuals.extend(dual.values())
    residuals.extend(map(abs, products.values()))
    if differentiable:
        residuals.extend(map(abs, stationarity.values()))
        residuals.extend(relative.values())
    maximum = max(residuals) if differentiable else None
    valid = feasible and differentiable and not any(dual.values()) and maximum <= TOLERANCE
    return {
        "valid": valid,
        "feasible": feasible,
        "domains": domains,
        "differentiable": differentiable,
        "objective": fsum(objective) if all(domains.values()) else None,
        "concavity_sufficient": problem.concave,
        "status": ("optimal" if problem.concave else "candidate") if valid else "rejected",
        "slacks": slacks,
        "binding": [k for k in products if abs(slacks[k]) <= TOLERANCE],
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
    normals = [[c.sign * a for a in c.coefficients] for c in active]
    constants = [-c.sign * c.rhs for c in active]

    def system(state):
        x, mu = state[:n], state[n:]
        residual, matrix = [], []
        for i, (v, t) in enumerate(zip(problem.variables, x)):
            first, second = v.linear + 2 * v.quadratic * t, 2 * v.quadratic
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
        for v, a, b in zip(problem.variables, old, new):
            change.append((b - a) * (v.linear + v.quadratic * (a + b)))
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
    # At a KKT point the inequality contribution is a nonnegative combination
    # of at most n normals. Reporting all faces is not a global convergence claim.
    for size in range(min(len(inequalities), len(start)) + 1):
        for face in combinations(inequalities, size):
            candidate, steps = _newton(problem, equalities + face)
            checks = verify(problem, candidate)
            attempts += 1
            iterations += steps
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
        if best["converged"]:
            break
    best["solver"] = {
        "method": "active_set_damped_newton",
        "active_sets_tried": attempts,
        "iterations": iterations,
        "termination": "verified_kkt" if best["converged"] else "no_verified_kkt_found",
    }
    return best
