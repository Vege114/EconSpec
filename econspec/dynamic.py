"""Finite scenario trees compiled from private primitives and public equations.

Each decision lives on a history, not on a complete path. A chosen next
state is shared by all successors. Euler equations use conditional probabilities.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from . import algebra as alg
from . import system
from .data_compute import number
from .model import SpecError, fields, rational
from .static_model import portable

KIND = "dynamic.system"
MAX_NODES = 127
MAX_SIZE = 1100
TOL = 1e-8
STOP = 2e-11
MAX_STEPS = 70
_SCALAR = system._NUMBER
_SERIES = {"type": "array", "items": _SCALAR, "minItems": 1, "maxItems": MAX_NODES}
_VAR = system.MODEL_SCHEMA["properties"]["variables"]
_AGENT = system.MODEL_SCHEMA["properties"]["agents"]["items"]
MODEL_SCHEMA = system._object(
    ("kind", "periods", "states", "variables", "agents", "equations"),
    kind={"const": KIND},
    source=system._SOURCE,
    periods={"type": "integer", "minimum": 1, "maximum": MAX_NODES},
    parameters=system.MODEL_SCHEMA["properties"]["parameters"],
    series={"type": "object", "additionalProperties": _SERIES},
    process=system._object(
        ("initial", "values", "transition"),
        initial={"type": "integer", "minimum": 0},
        values={"type": "object", "additionalProperties": _SERIES},
        transition={"type": "array", "items": _SERIES},
    ),
    states={
        "type": "object",
        "additionalProperties": system._object(
            ("initial", "domain", "guess"),
            initial=_SCALAR,
            guess=_SCALAR,
            domain={"enum": ["real", "positive"]},
            source=system._SOURCE,
        ),
    },
    variables={**_VAR, "minItems": 0, "maxItems": 32},
    agents=system._list(
        {
            **_AGENT,
            "properties": {
                **_AGENT["properties"],
                "terminal": system._FORMULA,
                "discount": system._SYMBOL,
            },
        },
        1,
        12,
    ),
    equations=system.MODEL_SCHEMA["properties"]["equations"],
)
CANDIDATE_SCHEMA = system._object(
    ("nodes", "utilities"),
    nodes=system._list(
        system._object(
            ("id", "states", "values", "multipliers"),
            id={"type": "integer"},
            states=system._VECTOR,
            values=system._VECTOR,
            multipliers=system._VECTOR,
        ),
        1,
        MAX_NODES,
    ),
    utilities=system._VECTOR,
)


@dataclass(frozen=True)
class Node:
    id: int
    period: int
    shock: int
    parent: int | None
    probability: float
    exog: dict
    children: tuple[int, ...]


@dataclass(frozen=True)
class Model:
    raw: dict
    params: dict
    initial: dict
    guess: dict
    positive: frozenset
    agents: tuple
    discounts: dict
    terminal: dict
    equations: tuple
    tree: tuple
    euler: tuple

    def to_dict(self):
        return portable(self.raw)

    @property
    def constraints(self):
        return tuple(c for a in self.agents for c in a.constraints)

    @property
    def unknowns(self):
        return (*self.guess, *(c.multiplier for c in self.constraints))


def _series(raw, path, n, used):
    fields(raw, path, (), tuple(raw) if isinstance(raw, dict) else ())
    if len(raw) > 24:
        raise SpecError("work_limit", path, "Use up to 24 exogenous series.")
    data = {}
    for k, v in raw.items():
        loc = f"{path}.{k}"
        system._id(k, loc, used)
        data[k] = [number(z, f"{loc}[{j}]") for j, z in enumerate(system._items(v, n, n, loc))]
    return data


def _histories(raw, params):
    T = raw["periods"]
    if type(T) is not int or not 1 <= T <= MAX_NODES:
        raise SpecError("invalid_horizon", "model.periods", f"Use 1 to {MAX_NODES} periods.")
    series = _series(raw.get("series", {}), "model.series", T, params)
    p = raw.get("process", {"initial": 0, "values": {}, "transition": [[1]]})
    fields(p, "model.process", ("initial", "values", "transition"))
    rows = system._items(p["transition"], 1, 5, "model.process.transition")
    size = len(rows)
    start = p["initial"]
    if type(start) is not int or not 0 <= start < size:
        raise SpecError(
            "invalid_state", "model.process.initial", "Select a zero-based initial shock."
        )
    shocks = _series(p["values"], "model.process.values", size, params | series)
    transition = []
    for j, row in enumerate(rows):
        path = f"model.process.transition[{j}]"
        probs = [rational(x, path) for x in system._items(row, size, size, path)]
        if min(probs) < 0 or sum(probs) != 1:
            raise SpecError(
                "invalid_transition", path, "Nonnegative probabilities must sum to one."
            )
        transition.append(probs)
    queue = [(0, start, None, Fraction(1))]
    nodes = []
    for i, (t, s, parent, prob) in enumerate(queue):
        exog = {**{k: v[t] for k, v in series.items()}, **{k: v[s] for k, v in shocks.items()}}
        children = []
        if t + 1 < T:
            for child, q in enumerate(transition[s]):
                if q:
                    children.append(len(queue))
                    queue.append((t + 1, child, i, q))
            if len(queue) > MAX_NODES:
                raise SpecError(
                    "tree_limit",
                    "model.process",
                    f"Shorten the horizon to at most {MAX_NODES} reachable nodes.",
                )
        nodes.append(Node(i, t, s, parent, float(prob), exog, tuple(children)))
    return tuple(nodes)


def _marginal(agent, k, params):
    f = agent.objective.derivative(k, params)
    for c in agent.constraints:
        df = c.slack.derivative(k, params)
        f = alg.form("+", f, alg.form("*", alg.variable(c.multiplier), df))
    return f


def parse(raw):
    fields(
        raw, "model", tuple(MODEL_SCHEMA["required"]), ("source", "series", "process", "parameters")
    )
    if raw["kind"] != KIND:
        raise SpecError("invalid_kind", "model.kind", f"Use {KIND}.")
    system._source(raw, "model")
    params = system._parameters(raw.get("parameters", {}))
    tree = _histories(raw, params)
    exog = tree[0].exog
    states = raw["states"]
    if not isinstance(states, dict) or not 1 <= len(states) <= 8:
        raise SpecError("invalid_states", "model.states", "Use one to eight predetermined states.")
    initial, guess, positive = {}, {}, set()
    used = set(params) | set(exog)
    for k, state in states.items():
        path = f"model.states.{k}"
        fields(state, path, ("initial", "guess", "domain"), ("source",))
        system._source(state, path)
        key = system._id(k, path, used)
        nxt = system._id("next_" + key, path, used)
        used.update([key, nxt])
        initial[key] = number(state["initial"], path + ".initial")
        guess[nxt] = number(state["guess"], path + ".guess")
        if state["domain"] == "positive":
            if min(initial[key], guess[nxt]) <= 0:
                raise SpecError("domain_violation", path, "Use strictly positive state and guess.")
            positive.update([key, nxt])
        elif state["domain"] != "real":
            raise SpecError("invalid_domain", path + ".domain", "Use real or positive.")
    for i, v in enumerate(system._items(raw["variables"], 0, 32, "model.variables")):
        path = f"model.variables[{i}]"
        fields(v, path, ("id", "initial", "domain"), ("source",))
        system._source(v, path)
        k = system._id(v["id"], path + ".id", used)
        used.add(k)
        guess[k] = number(v["initial"], path + ".initial")
        if v["domain"] == "positive":
            if guess[k] <= 0:
                raise SpecError("domain_violation", path, "Provide a positive initial guess.")
            positive.add(k)
        elif v["domain"] != "real":
            raise SpecError("invalid_domain", path + ".domain", "Use real or positive.")
    for k in sorted(used):
        if k.startswith("next_") and (k[5:] not in initial or k not in guess):
            raise SpecError("reserved_name", "model", "Reserve next_ for state transitions.")
    symbols = used - set(params)
    drafts = []
    for i, row in enumerate(system._items(raw["agents"], 1, 12, "model.agents")):
        path = f"model.agents[{i}]"
        fields(
            row,
            path,
            ("id", "controls", "objective"),
            ("source", "discount", "terminal", "constraints"),
        )
        drafts.append({k: v for k, v in row.items() if k not in ("discount", "terminal")})
    agents = tuple(system._agents(drafts, symbols, params))
    constraints = [c for a in agents for c in a.constraints]
    multipliers = {c.multiplier for c in constraints}
    equations = tuple(
        system._equations(
            system._items(raw["equations"], 0, 64, "model.equations"),
            "model.equations",
            symbols | multipliers,
            params,
        )
    )
    discounts, terminal, euler = {}, {}, []
    for i, a in enumerate(agents):
        row = raw["agents"][i]
        path = f"model.agents[{i}]"
        if not set(a.controls) <= guess.keys():
            raise SpecError(
                "predetermined_control",
                path + ".controls",
                "Choose next_state or a current flow, never a predetermined quantity.",
            )
        if "discount" in row:
            key = row["discount"]
            if not isinstance(key, str) or key not in params or not 0 < params[key] <= 1:
                raise SpecError(
                    "invalid_discount", path + ".discount", "Name a discount parameter in (0,1]."
                )
            discounts[a.id] = params[key]
        else:
            discounts[a.id] = 1.0
        terminal[a.id] = alg.parse(
            row.get("terminal", "0"), set(initial), params, path + ".terminal"
        )
        for k in a.controls:
            now = _marginal(a, k, params)
            later = last = alg.ZERO
            if k.startswith("next_"):
                later = _marginal(a, k[5:], params)
                last = terminal[a.id].derivative(k[5:], params)
            euler.append((a, k, now, later, last))
    if len(euler) + sum(not c.check_only for c in equations) != len(guess):
        raise SpecError(
            "closure_count",
            "model.equations",
            "Supply one closure equality per uncontrolled flow or next state.",
        )
    size = (len(guess) + len(constraints)) * len(tree)
    cost = sum(x.size() for _, _, *parts in euler for x in parts) + sum(
        c.slack.size() for c in (*constraints, *equations)
    )
    if size > MAX_SIZE or cost * len(tree) > 50000:
        raise SpecError(
            "work_limit",
            "model",
            f"Use at most {MAX_SIZE} unknowns and 50000 expression nodes across histories.",
        )
    used_names = set().union(
        *(
            x.names()
            for x in [
                *(a.objective for a in agents),
                *terminal.values(),
                *(c.slack for c in (*constraints, *equations)),
            ]
        )
    )
    used_names.update(a["discount"] for a in raw["agents"] if "discount" in a)
    for name in sorted((set(params) | set(exog) | set(initial) | set(guess)) - used_names):
        raise SpecError("unused_symbol", "model", f"Remove or use {name}.")
    return Model(
        portable(raw),
        params,
        initial,
        guess,
        frozenset(positive),
        agents,
        discounts,
        terminal,
        equations,
        tree,
        tuple(euler),
    )


def compile_problem(m):
    equations = []
    for node in m.tree:

        def put(key, expr, source, field, *, index=node.id, used=True, origins=(), **metadata):
            equations.append(
                {
                    "node": index,
                    **metadata,
                    "id": key,
                    "expression": expr,
                    "source": source,
                    "field": field,
                    "inputs": list(origins),
                    "used_for_closure": used,
                }
            )

        for a, k, current, continuation, bequest in m.euler:
            parts = [current.show()]
            base = a.field.removesuffix(".objective")
            fields_used = [a.field, *(c.field for c in a.constraints)]
            timing = "within_period"
            if k.startswith("next_"):
                if node.children:
                    timing = "conditional_expectation"
                    if "process" in m.raw:
                        fields_used.append(f"model.process.transition[{node.shock}]")
                    terms = " + ".join(
                        f"{m.tree[j].probability} * n{j}({continuation.show()})"
                        for j in node.children
                    )
                else:
                    terms = f"terminal({bequest.show()})"
                    timing = "terminal"
                    if any(row["id"] == a.id and "terminal" in row for row in m.raw["agents"]):
                        fields_used.append(base + ".terminal")
                if any(row["id"] == a.id and "discount" in row for row in m.raw["agents"]):
                    fields_used.append(base + ".discount")
                fields_used.append("model.states." + k[5:])
                parts.append(f"{m.discounts[a.id]} * ({terms})")
            put(
                f"stationarity.{a.id}.{k}",
                " + ".join(parts) + " = 0",
                a.source,
                a.field,
                origins=fields_used,
                timing=timing,
                agent=a.id,
                control=k,
            )
        for c in (*m.constraints, *m.equations):
            info = c.describe(set(m.unknowns) | m.initial.keys())
            put(
                c.id,
                info["expression"],
                c.source,
                c.field,
                used=not c.check_only,
                origins=(c.field,),
                variables=info["variables"],
                timing="complementarity"
                if c.inequality
                else "identity"
                if c.check_only
                else "equality",
                **({"multiplier": c.multiplier} if c.multiplier else {}),
            )
    return {
        "kind": KIND,
        "model": m.to_dict(),
        "unknowns_per_history": list(m.unknowns),
        "diagnostics": {
            "unknowns": len(m.unknowns) * len(m.tree),
            "closure_equations": sum(eq["used_for_closure"] for eq in equations),
            "check_only": sum(not eq["used_for_closure"] for eq in equations),
            "conditional_euler": sum(eq["timing"] == "conditional_expectation" for eq in equations),
            "terminal": sum(eq["timing"] == "terminal" for eq in equations),
            "complementarity": sum(eq["timing"] == "complementarity" for eq in equations),
        },
        "terminal_payoffs": [
            {
                "agent": a.id,
                "field": f"model.agents[{i}].terminal"
                if "terminal" in m.raw["agents"][i]
                else None,
                "expression": m.terminal[a.id].show(),
                "discount": m.discounts[a.id],
            }
            for i, a in enumerate(m.agents)
        ],
        "states": [
            {
                "id": k,
                "next": "next_" + k,
                "initial": v,
                "source": m.raw["states"][k].get("source", "model.states." + k),
            }
            for k, v in m.initial.items()
        ],
        "histories": [
            {
                "id": n.id,
                "period": n.period,
                "shock": n.shock,
                "conditional_probability": n.probability,
                "parent": n.parent,
                "children": list(n.children),
                "exogenous": n.exog,
            }
            for n in m.tree
        ],
        "equations": equations,
        "scope": "Current-value KKT on each observed history. Check-only markets do not close the system.",
    }


def _layouts(m):
    names = m.unknowns
    layout = []
    for n in m.tree:
        index = {k: n.id * len(names) + j for j, k in enumerate(names)}
        if n.parent is not None:
            index.update({k: layout[n.parent]["next_" + k] for k in m.initial})
        layout.append(index)
    return layout


def _envs(m, layout, z):
    return [
        m.params | m.initial | node.exog | {k: z[i] for k, i in index.items()}
        for node, index in zip(m.tree, layout, strict=True)
    ]


def _terminal(m, env):
    return m.params | {k: env["next_" + k] for k in m.initial}


def _evaluate(m, layout, z, jacobian):
    envs = _envs(m, layout, z)
    residuals, rows = [], []

    def eval_at(n, expr, *, terminal=False):
        index = layout[n]
        env = envs[n]
        if terminal:
            env = _terminal(m, env)
            index = {k: index["next_" + k] for k in m.initial}
        val, grad = expr.evaluate(env, index.keys() if jacobian else frozenset())
        return val, {index[k]: v for k, v in grad.items() if v}

    def emit(value, grad):
        if not math.isfinite(value) or not all(map(math.isfinite, grad.values())):
            raise ArithmeticError("Nonfinite residual.")
        residuals.append(value)
        if jacobian:
            rows.append(grad)

    for node in m.tree:
        n = node.id
        env = envs[n]
        for a in m.agents:
            a.objective.evaluate(env)
            if not node.children:
                m.terminal[a.id].evaluate(_terminal(m, env))
        for a, x, current, later, bequest in m.euler:
            value, grad = eval_at(n, current)
            if x.startswith("next_"):
                for child in node.children or (n,):
                    if node.children:
                        v, d = eval_at(child, later)
                        w = m.discounts[a.id] * m.tree[child].probability
                    else:
                        v, d = eval_at(n, bequest, terminal=True)
                        w = m.discounts[a.id]
                    value += w * v
                    for j, y in d.items():
                        grad[j] = grad.get(j, 0.0) + w * y
            emit(value, grad)
        for c in (*m.constraints, *m.equations):
            if c.check_only:
                continue
            value, grad = eval_at(n, c.slack)
            if c.inequality and env[c.multiplier] < value:
                value = env[c.multiplier]
                grad = {layout[n][c.multiplier]: 1.0}
            emit(value, grad)
    return residuals, rows


def _step(rows, errors):
    """Sparse elimination with column pivot search in history order."""
    rhs = [-x for x in errors]
    size = len(rows)
    for i in range(size):
        p = max(range(i, size), key=lambda j: abs(rows[j].get(i, 0)))
        if not rows[p].get(i):
            raise ArithmeticError("Singular Jacobian.")
        rows[i], rows[p] = rows[p], rows[i]
        rhs[i], rhs[p] = rhs[p], rhs[i]
        pivot = rows[i].pop(i)
        for j in range(i + 1, size):
            factor = rows[j].pop(i, 0)
            if not factor:
                continue
            factor /= pivot
            for k, v in rows[i].items():
                rows[j][k] = rows[j].get(k, 0.0) - factor * v
            rhs[j] -= factor * rhs[i]
        rhs[i] /= pivot
        rows[i] = {k: v / pivot for k, v in rows[i].items()}
    for j in range(size - 1, -1, -1):
        rhs[j] -= math.fsum(f * rhs[k] for k, f in rows[j].items())
    if not all(map(math.isfinite, rhs)):
        raise ArithmeticError("Step is not finite.")
    return rhs


def _utilities(m, envs):
    u = {}
    for a in m.agents:
        v = [0.0] * len(m.tree)
        for node in reversed(m.tree):
            env = envs[node.id]
            tail = (
                math.fsum(m.tree[j].probability * v[j] for j in node.children)
                if node.children
                else m.terminal[a.id].evaluate(_terminal(m, env))[0]
            )
            v[node.id] = a.objective.evaluate(env)[0] + m.discounts[a.id] * tail
            if not math.isfinite(v[node.id]):
                raise ArithmeticError("Utility outside the supported range.")
        u[a.id] = v[0]
    return u


def _publish(m, layout, z):
    envs = _envs(m, layout, z)
    return {
        "nodes": [
            {
                "id": i,
                "states": {k: env[k] for k in m.initial},
                "values": {k: env[k] for k in m.guess},
                "multipliers": {c.multiplier: env[c.multiplier] for c in m.constraints},
            }
            for i, env in enumerate(envs)
        ],
        "utilities": _utilities(m, envs),
    }


def solve(m):
    layout = _layouts(m)
    one = list(m.guess.values()) + [0.0 if c.inequality else 1.0 for c in m.constraints]
    z = one * len(m.tree)
    positive = [row[k] for row in layout for k in m.guess if k in m.positive]
    progress = {
        "method": "semismooth Newton on history-specific KKT",
        "optimality_proved": False,
        "histories": len(m.tree),
        "unknowns": len(z),
        "tolerance": TOL,
    }

    def failure(reason):
        return {
            "status": "not_converged",
            "converged": False,
            "candidate": None,
            "solver": progress,
            "checks": {"valid": False, "reason": reason},
        }

    for i in range(MAX_STEPS + 1):
        progress["iterations"] = i
        try:
            errors, rows = _evaluate(m, layout, z, True)
            residual = progress["residual"] = max(map(abs, errors))
            if residual <= STOP:
                candidate = _publish(m, layout, z)
                checks = verify(m, candidate)
                return {
                    "status": "candidate" if checks["valid"] else "rejected",
                    "converged": checks["valid"],
                    "candidate": candidate,
                    "checks": checks,
                    "solver": progress,
                }
            if i == MAX_STEPS:
                break
            dz = _step(rows, errors)
        except (ArithmeticError, ValueError) as exc:
            return failure(str(exc))
        for b in range(28):
            lam = 0.5**b
            trial = [x + lam * y for x, y in zip(z, dz, strict=True)]
            if any(trial[j] <= 0 for j in positive) or not all(map(math.isfinite, trial)):
                continue
            try:
                trial_error = _evaluate(m, layout, trial, False)[0]
            except (ArithmeticError, ValueError):
                continue
            if max(map(abs, trial_error)) < (1 - 1e-4 * lam) * residual:
                z = trial
                break
        else:
            return failure("No admissible step reduced the residual.")
    return failure("Iteration limit reached.")


def _load(row, names, path):
    fields(row, path, tuple(names))
    return {k: number(v, f"{path}.{k}") for k, v in row.items()}


def verify(m, candidate):
    """Re-evaluate private functions by forward AD, independently of compiled rows."""
    fields(candidate, "candidate", ("nodes", "utilities"))
    size = len(m.tree)
    rows = system._items(candidate["nodes"], size, size, "candidate.nodes")
    envs = []
    for node, row in zip(m.tree, rows, strict=True):
        p = f"candidate.nodes[{node.id}]"
        fields(row, p, ("id", "states", "values", "multipliers"))
        if type(row["id"]) is not int or row["id"] != node.id:
            raise SpecError("invalid_history", p + ".id", "Use the compiled history order.")
        states = _load(row["states"], m.initial, p + ".states")
        flow = _load(row["values"], m.guess, p + ".values")
        mu = _load(row["multipliers"], [c.multiplier for c in m.constraints], p + ".multipliers")
        envs.append(m.params | node.exog | states | flow | mu)
    utilities = _load(candidate["utilities"], [a.id for a in m.agents], "candidate.utilities")
    errors, binding = {}, []

    def diff(key, x, y):
        errors[key] = (x - y) / max(1.0, abs(x), abs(y))

    try:
        marginal = {}
        for node in m.tree:
            env = envs[node.id]
            key = f"n{node.id}."
            for k in m.positive:
                if env[k] <= 0:
                    errors[key + "positive." + k] = 1.0
            for k in m.initial:
                expected = m.initial[k] if node.parent is None else envs[node.parent]["next_" + k]
                errors[key + "inherit." + k] = 0.0 if env[k] == expected else 1.0
            for c in (*m.constraints, *m.equations):
                x = c.left.evaluate(env)[0]
                y = c.right.evaluate(env)[0]
                if c.inequality:
                    slack = ((y - x) if c.sense == "<=" else (x - y)) / max(1, abs(x), abs(y))
                    mult = env[c.multiplier]
                    errors[key + c.id] = min(0.0, slack)
                    errors[key + "dual." + c.id] = min(0.0, mult)
                    errors[key + "complementarity." + c.id] = min(abs(mult), abs(slack))
                    if abs(slack) <= TOL:
                        binding.append({"node": node.id, "constraint": c.id, "multiplier": mult})
                else:
                    diff(key + c.id, x, y)
            for a in m.agents:
                names = set(a.controls) | m.initial.keys()
                value, grad = a.objective.evaluate(env, names)
                contributions = {k: [grad.get(k, 0.0)] for k in names}
                for c in a.constraints:
                    _, dl = c.left.evaluate(env, names)
                    _, dr = c.right.evaluate(env, names)
                    mu = env[c.multiplier] * (-1 if c.sense == ">=" else 1)
                    for k in names:
                        contributions[k].append(mu * (dr.get(k, 0.0) - dl.get(k, 0.0)))
                marginal[node.id, a.id] = contributions
        for node in m.tree:
            n = node.id
            for a in m.agents:
                for k in a.controls:
                    contributions = marginal[n, a.id][k].copy()
                    if k.startswith("next_"):
                        state = k[5:]
                        if node.children:
                            for j in node.children:
                                w = m.discounts[a.id] * m.tree[j].probability
                                contributions.extend(w * u for u in marginal[j, a.id][state])
                        else:
                            _, grad = m.terminal[a.id].evaluate(_terminal(m, envs[n]), {state})
                            contributions.append(m.discounts[a.id] * grad.get(state, 0.0))
                    scale = max(1 / max(1, abs(envs[n][k])), math.fsum(map(abs, contributions)))
                    errors[f"n{n}.stationarity.{a.id}.{k}"] = math.fsum(contributions) / scale
        for a, value in _utilities(m, envs).items():
            diff("utility." + a, utilities[a], value)
        if not all(map(math.isfinite, errors.values())):
            raise ArithmeticError
    except (ArithmeticError, ValueError):
        return {"valid": False, "reason": "undefined_or_nonfinite", "residuals": {}}
    worst = max(map(abs, errors.values()))
    return {
        "valid": worst <= TOL,
        "residual": worst,
        "residuals": errors,
        "binding": binding,
        "tolerance": TOL,
        "scope": "Conditional Euler, feasibility, complementary slackness, inheritance and market checks.",
        "optimality_proved": False,
    }
