"""User-defined economic agents, symbolic KKT equations and candidate checking.

Prices and other agents' decisions are taken as fixed when differentiating
each agent's problem. The whole system is then solved simultaneously.
"""

from __future__ import annotations

import itertools
import keyword
import math
import re
from dataclasses import dataclass
from fractions import Fraction

from . import algebra as alg
from . import optimality
from .data_compute import number
from .model import NUMBER_PATTERN, SpecError, fields
from .optimization import _affine_point, _linear_step, _pivots
from .static_compile import _structural_rank
from .static_model import DOMAINS, portable

KIND = "economy.system"
MAX_AGENTS = 12
MAX_CONTROLS = 12
MAX_PARAMETERS = 48
MAX_VARIABLES = 32
MAX_UNKNOWNS = 40
MAX_INEQUALITIES = 6
MAX_EQUATIONS = 64
MAX_STARTS = 4
MAX_ATTEMPTS = 128
MAX_ITERATIONS = 60
TOL = 1e-8
SOLVE_TOL = 2e-11
MAX_EVALUATIONS = 3_000_000
SYMBOL = r"^[A-Za-z][A-Za-z0-9_]{0,39}$"
_SYMBOL = {"type": "string", "pattern": SYMBOL}
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_SOURCE = {"type": "string", "minLength": 1, "maxLength": 500}
_FORMULA = {"type": "string", "minLength": 1, "maxLength": alg.MAX_LENGTH}
_VECTOR = {"type": "object", "additionalProperties": _NUMBER}


def _object(required, **props):
    return {
        "type": "object",
        "properties": props,
        "required": list(required),
        "additionalProperties": False,
    }


def _list(item, small, large):
    return {"type": "array", "items": item, "minItems": small, "maxItems": large}


_RULE = _object(("id", "expression"), id=_SYMBOL, expression=_FORMULA, source=_SOURCE)
MODEL_SCHEMA = _object(
    ("kind", "variables", "agents", "equations"),
    kind={"const": KIND},
    source=_SOURCE,
    numeraire=_SYMBOL,
    parameters={
        "type": "object",
        "maxProperties": MAX_PARAMETERS,
        "propertyNames": _SYMBOL,
        "additionalProperties": _object(
            ("value", "domain"), value=_NUMBER, domain={"enum": list(DOMAINS)}, source=_SOURCE
        ),
    },
    variables=_list(
        _object(
            ("id", "initial", "domain"),
            id=_SYMBOL,
            initial=_NUMBER,
            domain={"enum": ["real", "positive"]},
            source=_SOURCE,
        ),
        1,
        MAX_VARIABLES,
    ),
    agents=_list(
        _object(
            ("id", "controls", "objective"),
            id=_SYMBOL,
            controls={**_list(_SYMBOL, 1, MAX_CONTROLS), "uniqueItems": True},
            objective=_FORMULA,
            constraints=_list(_RULE, 0, MAX_VARIABLES),
            source=_SOURCE,
        ),
        1,
        MAX_AGENTS,
    ),
    equations=_list(
        _object(("id", "expression"), **_RULE["properties"], check_only={"type": "boolean"}),
        0,
        MAX_EQUATIONS,
    ),
    starts=_list(_VECTOR, 0, MAX_STARTS),
)
CANDIDATE_SCHEMA = _object(("values", "multipliers"), values=_VECTOR, multipliers=_VECTOR)


@dataclass(frozen=True, slots=True)
class Equation:
    id: str
    left: alg.Expression
    right: alg.Expression
    sense: str
    source: str
    field: str
    check_only: bool = False
    multiplier: str | None = None

    @property
    def slack(self):
        if self.sense == ">=":
            return alg.form("-", self.left, self.right)
        return alg.form("-", self.right, self.left)

    @property
    def inequality(self):
        return self.sense != "="

    def describe(self, names):
        spec = {
            "id": self.id,
            "expression": f"{self.left.show()} {self.sense} {self.right.show()}",
            "source": self.source,
            "field": self.field,
            "used_for_closure": not self.check_only,
            "variables": sorted((self.left.names() | self.right.names()) & names),
        }
        if self.multiplier:
            spec["multiplier"] = self.multiplier
        if self.inequality:
            spec["expression"] = f"0 <= {self.multiplier} ⟂ {self.slack.show()} >= 0"
            spec["variables"] = sorted([*spec["variables"], self.multiplier])
        return spec


@dataclass(frozen=True, slots=True)
class Agent:
    id: str
    controls: tuple[str, ...]
    objective: alg.Expression
    constraints: tuple[Equation, ...]
    field: str
    source: str


@dataclass(frozen=True, slots=True)
class System:
    raw: dict
    parameters: dict
    initial: dict
    positive: frozenset
    agents: tuple[Agent, ...]
    equations: tuple[Equation, ...]
    stationarity: tuple[Equation, ...]
    starts: tuple[dict, ...]

    @property
    def constraints(self):
        return tuple(c for a in self.agents for c in a.constraints)

    @property
    def unknowns(self):
        return (*self.initial, *(c.multiplier for c in self.constraints))

    @property
    def conditions(self):
        return self.stationarity + self.constraints + self.equations

    def to_dict(self):
        return portable(self.raw)


def _id(key, path, used=()):
    if (
        not isinstance(key, str)
        or not re.fullmatch(SYMBOL, key)
        or keyword.iskeyword(key)
        or key in alg.FUNCTIONS
        or key.startswith("mu_")
    ):
        raise SpecError(
            "invalid_symbol",
            path,
            "Use 1–40 ASCII identifier characters, starting with a letter. Functions and mu_ are reserved.",
        )
    if key in used:
        raise SpecError("duplicate_symbol", path, f"{key!r} is already declared.")
    return key


def _source(raw, path):
    source = raw.get("source", path)
    if (
        not isinstance(source, str)
        or not source.strip()
        or not source.isprintable()
        or len(source) > 500
    ):
        raise SpecError("invalid_source", path + ".source", "Give 1–500 printable characters.")
    return source


def _items(raw, small, large, path):
    if not isinstance(raw, list) or not small <= len(raw) <= large:
        raise SpecError("invalid_count", path, f"Supply {small}–{large} entries.")
    return raw


def _parameters(raw):
    if not isinstance(raw, dict) or len(raw) > MAX_PARAMETERS:
        raise SpecError(
            "invalid_parameters",
            "model.parameters",
            f"Supply up to {MAX_PARAMETERS} declared numerical parameters.",
        )
    out = {}
    for k, item in raw.items():
        path = "model.parameters." + str(k)
        _id(k, path)
        fields(item, path, ("value", "domain"), ("source",))
        _source(item, path)
        value = number(item["value"], path + ".value")
        domain = item["domain"]
        if domain not in DOMAINS:
            raise SpecError("invalid_domain", path + ".domain", f"Choose from {DOMAINS}.")
        if (
            domain == "positive"
            and value <= 0
            or domain == "nonnegative"
            and value < 0
            or domain == "unit_interval"
            and not 0 <= value <= 1
        ):
            raise SpecError("domain_violation", path + ".value", f"Expected {domain}.")
        out[k] = value
    return out


def _equations(raw, base, variables, params, owner=None):
    ids = set()
    for i, item in enumerate(raw):
        path = f"{base}[{i}]"
        fields(item, path, ("id", "expression"), ("source",) if owner else ("source", "check_only"))
        key = _id(item["id"], path + ".id", ids)
        ids.add(key)
        expr = item["expression"]
        code = path + ".expression"
        if (
            not isinstance(expr, str)
            or not 1 <= len(expr) <= alg.MAX_LENGTH
            or not expr.isprintable()
        ):
            raise SpecError(
                "invalid_equation", code, f"Use one comparison up to {alg.MAX_LENGTH} characters."
            )
        parts = re.split(r"(<=|>=|=)", expr)
        if len(parts) != 3 or not owner and parts[1] != "=":
            raise SpecError(
                "invalid_equation",
                code,
                "Use a single = for a system row. Agent constraints also accept <= and >=.",
            )
        a, sense, b = parts
        lhs = alg.parse(a, variables, params, code)
        rhs = alg.parse(b, variables, params, code)
        check = item.get("check_only", False)
        if type(check) is not bool:
            raise SpecError("invalid_flag", path + ".check_only", "Use a Boolean.")
        yield Equation(
            f"{owner}.{key}" if owner else f"system.{key}",
            lhs,
            rhs,
            sense,
            _source(item, path),
            code,
            check,
            f"mu_{owner}_{key}" if owner else None,
        )


def _agents(items, variables, params):
    names, assigned, multipliers = {"system"}, set(), set()
    for i, item in enumerate(items):
        path = f"model.agents[{i}]"
        fields(item, path, ("id", "controls", "objective"), ("constraints", "source"))
        name = _id(item["id"], path + ".id", names)
        names.add(name)
        controls = _items(item["controls"], 1, MAX_CONTROLS, path + ".controls")
        for j, control in enumerate(controls):
            field = f"{path}.controls[{j}]"
            if not isinstance(control, str) or control not in variables:
                raise SpecError("unknown_control", field, "Choose a declared variable.")
            if control in assigned:
                raise SpecError("shared_control", field, "Each decision must have a single owner.")
            assigned.add(control)
        code = path + ".objective"
        f = alg.parse(item["objective"], variables, params, code)
        constraints = _items(item.get("constraints", []), 0, MAX_VARIABLES, path + ".constraints")
        rules = tuple(_equations(constraints, path + ".constraints", variables, params, name))
        for rule in rules:
            if rule.multiplier in multipliers:
                raise SpecError(
                    "duplicate_multiplier",
                    rule.field,
                    "Rename this constraint to avoid an ambiguous multiplier name.",
                )
            multipliers.add(rule.multiplier)
            if not rule.slack.names().intersection(controls):
                raise SpecError(
                    "missing_control",
                    rule.field,
                    "An agent constraint must involve at least one of its own controls.",
                )
        if any(
            x not in f.names() and not any(x in c.slack.names() for c in rules) for x in controls
        ):
            raise SpecError(
                "unused_control",
                path + ".controls",
                "Use each control in the objective or a private constraint.",
            )
        yield Agent(name, tuple(controls), f, rules, code, _source(item, path))


def _stationarity(agents, params):
    for agent in agents:
        for x in agent.controls:
            total = agent.objective.derivative(x, params)
            for c in agent.constraints:
                term = alg.form("*", alg.variable(c.multiplier), c.slack.derivative(x, params))
                total = alg.form("+", total, term)
            yield Equation(
                f"stationarity.{agent.id}.{x}", total, alg.ZERO, "=", agent.source, agent.field
            )


def parse(raw: dict) -> System:
    fields(
        raw,
        "model",
        ("kind", "variables", "agents", "equations"),
        ("parameters", "numeraire", "starts", "source"),
    )
    if raw["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    _source(raw, "model")
    params = _parameters(raw.get("parameters", {}))
    initial, positive = {}, set()
    for i, item in enumerate(_items(raw["variables"], 1, MAX_VARIABLES, "model.variables")):
        path = f"model.variables[{i}]"
        fields(item, path, ("id", "initial", "domain"), ("source",))
        key = _id(item["id"], path + ".id", {*params, *initial})
        _source(item, path)
        value = number(item["initial"], path + ".initial")
        if item["domain"] == "positive":
            positive.add(key)
            if value <= 0:
                raise SpecError(
                    "domain_violation",
                    path + ".initial",
                    "A positive variable needs a positive start.",
                )
        elif item["domain"] != "real":
            raise SpecError(
                "invalid_domain",
                path + ".domain",
                "Use real or positive. Express weak bounds as private constraints.",
            )
        initial[key] = value
    variables = set(initial)
    agents = tuple(_agents(_items(raw["agents"], 1, MAX_AGENTS, "model.agents"), variables, params))
    constraints = [c for agent in agents for c in agent.constraints]
    if len(initial) + len(constraints) > MAX_UNKNOWNS:
        raise SpecError(
            "system_too_large",
            "model.variables",
            f"At most {MAX_UNKNOWNS} variables including multipliers.",
        )
    inequalities = sum(c.inequality for c in constraints)
    if inequalities > MAX_INEQUALITIES:
        raise SpecError(
            "too_many_inequalities", "model.agents", f"Use at most {MAX_INEQUALITIES} inequalities."
        )
    endo = variables | {c.multiplier for c in constraints}
    equations = list(
        _equations(
            _items(raw["equations"], 0, MAX_EQUATIONS, "model.equations"),
            "model.equations",
            endo,
            params,
        )
    )
    if "numeraire" in raw:
        price = raw["numeraire"]
        if (
            not isinstance(price, str)
            or price not in positive
            or any(price in a.controls for a in agents)
        ):
            raise SpecError(
                "unknown_numeraire",
                "model.numeraire",
                "Select a positive price outside the agents' controls.",
            )
        equations.append(
            Equation(
                "numeraire",
                alg.variable(price),
                alg.ONE,
                "=",
                "Price normalization",
                "model.numeraire",
            )
        )
    used = set().union(
        *(
            f.names()
            for f in [
                *(a.objective for a in agents),
                *(e.left for e in constraints + equations),
                *(e.right for e in constraints + equations),
            ]
        )
    )
    for name in params:
        if name not in used:
            raise SpecError(
                "unused_parameter",
                "model.parameters." + name,
                "Remove or use the declared parameter.",
            )
    conditions = tuple(_stationarity(agents, params))
    if len(conditions) + sum(not e.check_only for e in equations) != len(variables):
        raise SpecError(
            "closure_count",
            "model.equations",
            "Use one solving equation per variable outside the agents' controls. Include the price normalization in this count.",
        )
    starts = []
    for i, start in enumerate(_items(raw.get("starts", []), 0, MAX_STARTS, "model.starts")):
        path = f"model.starts[{i}]"
        fields(start, path, (), tuple(sorted(endo)))
        if not start:
            raise SpecError("empty_start", path, "Give at least one alternative initial value.")
        values = {k: number(v, path + "." + k) for k, v in start.items()}
        if any(values[k] <= 0 for k in values if k in positive):
            raise SpecError("domain_violation", path, "Positive variables need positive starts.")
        starts.append(values)
    if (1 + len(starts)) * 2**inequalities > MAX_ATTEMPTS:
        raise SpecError(
            "work_limit", "model.starts", f"Limit starts times active sets to {MAX_ATTEMPTS}."
        )
    m = System(
        portable(raw),
        params,
        initial,
        frozenset(positive),
        agents,
        tuple(equations),
        conditions,
        tuple(starts),
    )
    if sum(len(c.left.show()) + len(c.right.show()) for c in m.conditions) > 200000:
        raise SpecError("expression_limit", "model.agents", "Reduce generated gradient size.")
    return m


def compile_problem(m: System) -> dict:
    names = set(m.unknowns)
    rows = [e.describe(names) for e in m.conditions]
    used = [row for row in rows if row["used_for_closure"]]
    rank = _structural_rank(used)
    domains = {k: "positive" if k in m.positive else "real" for k in m.initial}
    domains.update({c.multiplier: "nonnegative" if c.inequality else "real" for c in m.constraints})
    return {
        "kind": KIND,
        "model": m.to_dict(),
        "parameters": m.parameters,
        "variables": domains,
        "numeraire": m.raw.get("numeraire"),
        "agents": [
            {
                "id": a.id,
                "controls": list(a.controls),
                "objective": a.objective.show(),
                "constraints": [c.id for c in a.constraints],
                "source": a.source,
            }
            for a in m.agents
        ],
        "convention": "Maximize each private objective with other variables fixed. Add multiplier times right minus left for = or <=, and left minus right for >=.",
        "equations": rows,
        "diagnostics": {
            "unknowns": len(names),
            "closure_equations": len(used),
            "structural_rank": rank,
            "check_only": len(rows) - len(used),
            "square": len(used) == len(names),
        },
        "scope": "First-order candidates only. Structural rank does not prove regularity, existence, sufficiency or uniqueness.",
    }


def _directional_residual(controls, objective, normals):
    """Project computed gradients, keeping even tiny components of a null vector.

    This is a diagnostic on the linearization. It does not assume a tangent
    direction can be followed for a finite step on a curved constraint.
    """
    if not normals:
        return 0.0
    rows = [[Fraction(g.get(x, 0)) for x in controls] + [Fraction()] for g in normals]
    pivots = _pivots(rows)
    worst = 0.0
    for i in range(len(controls)):
        if i in pivots:
            continue
        d = _affine_point(pivots, tuple(Fraction(j == i) for j in range(len(controls))))
        slope = [Fraction(objective.get(x, 0)) * v for x, v in zip(controls, d)]
        # An almost flat objective on the free coordinates is already checked
        # by the unscaled stationarity conditions.
        if not any(v and abs(objective.get(x, 0)) > TOL for x, v in zip(controls, d)):
            continue
        magnitude = sum(map(abs, slope))
        if magnitude:
            worst = max(worst, float(abs(sum(slope)) / magnitude))
    return worst


def _check(m, env):
    """Differentiate the private primitives again, not the printed KKT equations."""
    residuals, utility, slacks = {}, {}, {}
    for k in m.initial:
        if k in m.positive and env[k] <= 0:
            residuals[f"positive.{k}"] = 1.0
            return residuals, utility, slacks
    for a in m.agents:
        controls = set(a.controls)
        utility[a.id], gradient = a.objective.evaluate(env, controls)
        contributions = {x: [gradient.get(x, 0.0)] for x in a.controls}
        normals = []
        for c in a.constraints:
            lhs, dl = c.left.evaluate(env, controls)
            rhs, dr = c.right.evaluate(env, controls)
            sign = -1 if c.sense == ">=" else 1
            margin = sign * (rhs - lhs)
            normal = {x: sign * (dr.get(x, 0.0) - dl.get(x, 0.0)) for x in controls}
            scale = max(abs(lhs), abs(rhs), 1.0)
            price = env[c.multiplier]
            for x in a.controls:
                contributions[x].append(price * normal[x])
            if c.inequality:
                slacks[c.id] = margin
                residuals[c.id] = min(margin, 0.0) / scale
                residuals["dual." + c.id] = min(price, 0.0)
                residuals["complementarity." + c.id] = min(abs(margin) / scale, abs(price))
                if abs(margin) <= TOL * scale:
                    normals.append(normal)
            else:
                residuals[c.id] = margin / scale
                normals.append(normal)
        for x, terms in contributions.items():
            residuals[f"stationarity.{a.id}.{x}"] = math.fsum(terms) / max(
                1.0 / max(abs(env[x]), 1.0), math.fsum(map(abs, terms))
            )
        residuals["tangent." + a.id] = _directional_residual(a.controls, gradient, normals)
    for e in m.equations:
        a = e.left.evaluate(env)[0]
        b = e.right.evaluate(env)[0]
        residuals[e.id] = (a - b) / max(abs(a), abs(b), 1.0)
    if not all(map(math.isfinite, (*residuals.values(), *slacks.values()))):
        raise ArithmeticError("Nonfinite residual.")
    return residuals, utility, slacks


def verify(m: System, candidate: dict) -> dict:
    return _verify(m, candidate, assess=True)


def _verify(m: System, candidate: dict, *, assess: bool) -> dict:
    fields(candidate, "candidate", ("values", "multipliers"))
    env = dict(m.parameters)
    for key, names in (
        ("values", tuple(m.initial)),
        ("multipliers", tuple(c.multiplier for c in m.constraints)),
    ):
        path = f"candidate.{key}"
        vector = fields(candidate[key], path, names)
        env.update({name: number(vector[name], f"{path}.{name}") for name in names})
    common = {
        "tolerance": TOL,
        "scope": "first_order_and_market_conditions",
        "optimality_proved": False,
    }
    try:
        residuals, utility, slacks = _check(m, env)
    except (ArithmeticError, ValueError):
        return {
            **common,
            "valid": False,
            "residual": None,
            "reason": "undefined_or_nonfinite",
            "residuals": {},
        }
    worst = max(map(abs, residuals.values()), default=0.0)
    return {
        **common,
        "valid": worst <= TOL,
        "residual": worst,
        "residuals": residuals,
        "objectives": utility,
        "slacks": slacks,
        **(
            {"optimality": optimality.assess(m, env, utility, residuals)}
            if assess and worst <= TOL
            else {}
        ),
    }


def _system_at(rows, env, unknowns, derivatives, agents):
    # A derivative can be defined outside the objective's domain, e.g. 1/x at
    # a negative x for log(x). Keep the line search inside the original domain.
    for agent in agents:
        agent.objective.evaluate(env)
    values = []
    matrix = []
    wrt = set(unknowns) if derivatives else frozenset()
    for left, right in rows:
        lv, dl = left.evaluate(env, wrt)
        rv, dr = right.evaluate(env, wrt)
        scale = max(1.0, abs(lv), abs(rv))
        value = (lv - rv) / scale
        if not math.isfinite(value):
            raise ArithmeticError("Nonfinite equation.")
        values.append(value)
        if derivatives:
            row = [(dl.get(x, 0.0) - dr.get(x, 0.0)) / scale for x in unknowns]
            if not all(map(math.isfinite, row)):
                raise ArithmeticError("Nonfinite Jacobian.")
            matrix.append(row)
    return values, matrix


def _candidate(m, env):
    return {
        "values": {k: env[k] for k in m.initial},
        "multipliers": {c.multiplier: env[c.multiplier] for c in m.constraints},
    }


@dataclass(slots=True)
class _Budget:
    remaining: int = MAX_EVALUATIONS

    def charge(self, cost):
        if self.remaining < cost:
            raise SpecError(
                "work_limit", "model", "Reduce the size of the equations, starts or active sets."
            )
        self.remaining -= cost


def _attempt(m, start, active, budget):
    variables = m.unknowns
    env = {**m.parameters, **m.initial, **{c.multiplier: 1.0 for c in m.constraints}, **start}
    rows = []
    for row in m.conditions:
        if row.check_only:
            continue
        if row.inequality and row.id not in active:
            env[row.multiplier] = 0.0
            rows.append((alg.variable(row.multiplier), alg.ZERO))
        else:
            rows.append((row.left, row.right))
    cost = sum(a.size() + b.size() for a, b in rows)
    cost += sum(agent.objective.size() for agent in m.agents)
    progress = {"iterations": 0, "residual": None}
    for step in range(MAX_ITERATIONS + 1):
        budget.charge(cost)
        try:
            residual, jac = _system_at(rows, env, variables, True, m.agents)
        except (ValueError, ArithmeticError):
            return {**progress, "outcome": "domain_error"}, None
        error = max(map(abs, residual))
        progress = {"iterations": step, "residual": error}
        if error <= SOLVE_TOL or step == MAX_ITERATIONS:
            for c in m.constraints:
                if c.inequality and -SOLVE_TOL <= env[c.multiplier] < 0:
                    env[c.multiplier] = 0.0
            candidate = _candidate(m, env)
            report = _verify(m, candidate, assess=False)
            if report["valid"]:
                return {**progress, "outcome": "verified_candidate"}, {
                    "candidate": candidate,
                    "checks": report,
                }
            failed = max(
                report["residuals"], key=lambda k: abs(report["residuals"][k]), default=None
            )
            return {
                **progress,
                "outcome": "rejected",
                "condition": failed,
                "verification_residual": report["residual"],
            }, None
        delta = _linear_step(jac, residual)
        if delta is None or not all(map(math.isfinite, delta)):
            return {**progress, "outcome": "singular_step"}, None
        for iteration in range(28):
            weight = 2.0 ** (-iteration)
            trial = {**env, **{k: env[k] + weight * d for k, d in zip(variables, delta)}}
            if any(trial[k] <= 0 for k in m.positive) or not all(
                map(math.isfinite, trial.values())
            ):
                continue
            budget.charge(cost)
            try:
                values, _ = _system_at(rows, trial, variables, False, m.agents)
            except (ValueError, ArithmeticError):
                continue
            if max(map(abs, values)) < (1 - 1e-4 * weight) * error:
                env = trial
                break
        else:
            return {**progress, "outcome": "no_descent"}, None


def _same(a, b):
    return all(
        math.isclose(v, b[group][key], rel_tol=1e-7, abs_tol=1e-9)
        for group, vector in a.items()
        for key, v in vector.items()
    )


def solve(m: System) -> dict:
    inequalities = [c.id for c in m.constraints if c.inequality]
    attempts, found = [], []
    budget = _Budget()
    for flags in itertools.product((False, True), repeat=len(inequalities)):
        active = [name for name, included in zip(inequalities, flags) if included]
        for i, start in enumerate(({}, *m.starts)):
            try:
                report, outcome = _attempt(m, start, active, budget)
            except (ArithmeticError, ValueError) as exc:
                if isinstance(exc, SpecError):
                    raise
                report, outcome = {"outcome": "numeric_error"}, None
            info = {"start": i, "active": active, **report}
            if outcome is not None:
                index = next(
                    (
                        j
                        for j, item in enumerate(found)
                        if _same(item["candidate"], outcome["candidate"])
                    ),
                    len(found),
                )
                if index == len(found):
                    found.append(outcome)
                info["candidate_index"] = index
            attempts.append(info)
    # Repeated active sets can lead to the same point. Only run unilateral
    # deviation searches once for each distinct first-order candidate.
    for point in found:
        point["checks"] = verify(m, point["candidate"])
    diagnosis = {
        "best_response_audit": "1",
        "method": "active_set_damped_newton",
        "starts": 1 + len(m.starts),
        "max_iterations": MAX_ITERATIONS,
        "attempts": attempts,
        "distinct_candidates": len(found),
        "existence_proved": False,
        "uniqueness_proved": False,
        "optimality_proved": False,
    }
    if len(found) == 1:
        return {"status": "candidate", "converged": True, "solver": diagnosis, **found[0]}
    status = "multiple_candidates" if found else "not_converged"
    return {
        "status": status,
        "converged": False,
        "solver": diagnosis,
        "candidate": None,
        "checks": {"valid": False, "reason": status},
        "candidates": found,
    }
