"""Competitive Cobb–Douglas production networks with real intermediate inputs.

Primary factors and profits return sales income to households. Gross sales
solve a linear circulation system. Log unit prices recover physical plans.
The verifier works directly on preferences, technologies and physical markets.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from sys import float_info

from .model import (
    MAX_AGENTS,
    MAX_GOODS,
    MAX_LCM_BITS,
    NAME_PATTERN,
    NUMBER_PATTERN,
    SpecError,
    fields,
    identifier,
    rational,
)
from .solver import Matrix, _render, _solve_linear
from .static_compile import _structural_rank
from .static_model import DOMAINS, Household, _array, _mapping, _source, portable

KIND = "network.competitive"
TOLERANCE = 1e-10
_NAME = {"type": "string", "pattern": NAME_PATTERN}
_SOURCE = {"type": "string", "minLength": 1, "maxLength": 500}
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_SCALAR = {"anyOf": [*_NUMBER["anyOf"], {"type": "string", "pattern": r"^\$.+$"}]}


def _object(properties, optional=()):
    return {
        "type": "object",
        "properties": properties,
        "required": [k for k in properties if k not in optional],
        "additionalProperties": False,
    }


def _map(items):
    return {"type": "object", "additionalProperties": items}


def _list(items, limit, *, unique=False):
    return {
        "type": "array",
        "items": items,
        "minItems": 1,
        "maxItems": limit,
        "uniqueItems": unique,
    }


_PARAMETER = _object(
    {"domain": {"enum": list(DOMAINS)}, "value": _NUMBER, "source": _SOURCE}, ("source",)
)
_HOUSEHOLD = _object(
    {"id": _NAME, "endowment": _map(_SCALAR), "shares": _map(_SCALAR), "source": _SOURCE},
    ("source",),
)
_FIRM = _object(
    {
        "id": _NAME,
        "output": _NAME,
        "productivity": _SCALAR,
        "inputs": _map(_SCALAR),
        "owners": _map(_SCALAR),
        "source": _SOURCE,
    },
    ("source",),
)
MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "numeraire": _NAME,
        "parameters": _map(_PARAMETER),
        "factors": _list(_NAME, MAX_GOODS, unique=True),
        "goods": _list(_NAME, MAX_GOODS, unique=True),
        "resources": _map(_SCALAR),
        "households": _list(_HOUSEHOLD, MAX_AGENTS),
        "firms": _list(_FIRM, MAX_GOODS),
        "markets": _list(_NAME, 2 * MAX_GOODS, unique=True),
        "market_sources": _map(_SOURCE),
        "source": _SOURCE,
    },
    ("parameters", "source", "market_sources"),
)
CANDIDATE_SCHEMA = _object(
    {
        "prices": _map(_NUMBER),
        "incomes": _map(_NUMBER),
        "allocations": _map(_map(_NUMBER)),
        "firms": _map(_object({"inputs": _map(_NUMBER), "output": _NUMBER, "profit": _NUMBER})),
    }
)


@dataclass(frozen=True)
class Firm:
    id: str
    output: str
    productivity: Fraction
    inputs: dict[str, Fraction]
    owners: dict[str, Fraction]
    source: str

    @property
    def margin(self):
        return 1 - sum(self.inputs.values())


@dataclass(frozen=True)
class Economy:
    factors: tuple[str, ...]
    goods: tuple[str, ...]
    numeraire: str
    resources: dict[str, Fraction]
    households: tuple[Household, ...]
    firms: tuple[Firm, ...]  # One per good, in product order.
    parameters: dict[str, Fraction]
    raw: dict

    def to_dict(self):
        return portable(self.raw)

    @property
    def markets(self):
        return self.factors + self.goods


def parse(spec: dict) -> Economy:
    fields(
        spec, "model", tuple(MODEL_SCHEMA["required"]), ("source", "market_sources", "parameters")
    )
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    _source(spec, "model")
    factors = tuple(_array(spec["factors"], "model.factors", 1, MAX_GOODS))
    goods = tuple(_array(spec["goods"], "model.goods", 1, MAX_GOODS))
    names = factors + goods
    for group in ("factors", "goods"):
        for i, name in enumerate(spec[group]):
            path = f"model.{group}[{i}]"
            identifier(name, path)
            if names.count(name) != 1:
                raise SpecError(
                    "duplicate_good", path, "Each product and factor needs a unique name."
                )
    if spec["numeraire"] not in names:
        raise SpecError("unknown_numeraire", "model.numeraire", "Choose one product or factor.")
    markets = _array(spec["markets"], "model.markets", 0, 2 * MAX_GOODS)
    for i, g in enumerate(markets):
        if g not in names or g in markets[:i]:
            raise SpecError("invalid_market", f"model.markets[{i}]", "List each market once.")
    for g in names:
        if g not in markets:
            raise SpecError("missing_market", "model.markets", f"Missing market for {g}.")
    for g, source in fields(
        spec.get("market_sources", {}), "model.market_sources", (), names
    ).items():
        _source({"source": source}, f"model.market_sources.{g}")

    parameters = {}
    used = set()
    denominator = 1

    def number(raw, path, *, references=True):
        nonlocal denominator
        if references and isinstance(raw, str) and raw.startswith("$"):
            key = raw[1:]
            if key not in parameters:
                raise SpecError("unknown_parameter", path, f"Undefined parameter {raw}.")
            used.add(key)
            return parameters[key]
        q = rational(raw, path)
        denominator = math.lcm(denominator, q.denominator)
        if denominator.bit_length() > MAX_LCM_BITS:
            raise SpecError("model_too_precise", path, "Simplify or share the denominators.")
        return q

    for key, param in _mapping(spec.get("parameters", {}), "model.parameters").items():
        path = f"model.parameters.{key}"
        identifier(key, path)
        fields(param, path, ("domain", "value"), ("source",))
        _source(param, path)
        domain = param["domain"]
        if domain not in DOMAINS:
            raise SpecError("unsupported_domain", path + ".domain", f"Use one of {DOMAINS}.")
        q = number(param["value"], path + ".value", references=False)
        if (
            (domain == "positive" and q <= 0)
            or (domain == "nonnegative" and q < 0)
            or (domain == "unit_interval" and not 0 <= q <= 1)
        ):
            raise SpecError("out_of_domain", path + ".value", f"{key} must be in {domain}.")
        parameters[key] = q

    def vector(raw, path, keys):
        fields(raw, path, (), keys)
        values = {k: number(raw.get(k, 0), f"{path}.{k}") for k in keys}
        for k, q in values.items():
            if q < 0:
                raise SpecError("negative_quantity", f"{path}.{k}", "Use nonnegative values.")
        return values

    actors = set()

    def actor(item, path):
        name = identifier(item["id"], path + ".id")
        if name in actors:
            raise SpecError("duplicate_id", path + ".id", f"Actor {name} already exists.")
        actors.add(name)
        return name

    resources = vector(spec["resources"], "model.resources", factors)
    households = []
    for i, h in enumerate(_array(spec["households"], "model.households", 1, MAX_AGENTS)):
        path = f"model.households[{i}]"
        fields(h, path, ("id", "shares", "endowment"), ("source",))
        name = actor(h, path)
        shares = vector(h["shares"], path + ".shares", goods)
        if sum(shares.values()) != 1:
            raise SpecError(
                "invalid_shares", path + ".shares", "Expenditure shares must sum to one."
            )
        endowment = vector(h["endowment"], path + ".endowment", factors)
        households.append(Household(name, shares, endowment, _source(h, path)))
    owners = tuple(h.id for h in households)

    producers = {}
    for i, f in enumerate(_array(spec["firms"], "model.firms", 1, MAX_GOODS)):
        path = f"model.firms[{i}]"
        fields(f, path, ("id", "output", "productivity", "inputs", "owners"), ("source",))
        name = actor(f, path)
        good = f["output"]
        if good not in goods or good in producers:
            raise SpecError(
                "invalid_output", path + ".output", "Assign exactly one producer per product."
            )
        a = number(f["productivity"], path + ".productivity")
        if a <= 0:
            raise SpecError(
                "invalid_productivity", path + ".productivity", "Use positive productivity."
            )
        shares = vector(f["owners"], path + ".owners", owners)
        if sum(shares.values()) != 1:
            raise SpecError("ownership_sum", path + ".owners", "Assign all shares to households.")
        inputs = vector(f["inputs"], path + ".inputs", names)
        inputs = {k: q for k, q in inputs.items() if q}
        if not inputs or sum(inputs.values()) > 1:
            raise SpecError(
                "invalid_returns", path + ".inputs", "Input exponents must sum to (0, 1]."
            )
        producers[good] = Firm(name, good, a, inputs, shares, _source(f, path))
    for g in goods:
        if g not in producers:
            raise SpecError("missing_producer", "model.firms", f"Assign a producer for {g}.")
    for k in factors:
        path = f"model.resources.{k}"
        if resources[k] != sum(h.endowment[k] for h in households):
            raise SpecError("resource_mismatch", path, f"Endowments of {k} must equal its supply.")
        if resources[k] <= 0 or not any(k in f.inputs for f in producers.values()):
            raise SpecError("inactive_factor", path, f"Supply and use a positive amount of {k}.")
    for key in parameters:
        if key not in used:
            raise SpecError(
                "unused_parameter", f"model.parameters.{key}", "Reference this parameter."
            )
    m = Economy(
        factors,
        goods,
        spec["numeraire"],
        resources,
        tuple(households),
        tuple(producers[g] for g in goods),
        parameters,
        portable(spec),
    )
    _system(m)
    return m


@dataclass(frozen=True)
class _System:
    income: Matrix
    feedback: Matrix
    value: Matrix
    log_price: Matrix


def _reachable(columns, starts):
    """Follow spending from a buyer to its suppliers in a nonnegative matrix."""
    visited = set(starts)
    frontier = list(starts)
    while frontier:
        for i, weight in enumerate(columns[frontier.pop()]):
            if weight and i not in visited:
                visited.add(i)
                frontier.append(i)
    return visited


def _system(m: Economy) -> _System:
    n = len(m.goods)
    # Input columns, in output order. A closed set of CRS firms buying only
    # from each other has no leakage, so the log price system is singular.
    inputs = tuple(tuple(f.inputs.get(g, Fraction()) for g in m.goods) for f in m.firms)
    leaking = [i for i, col in enumerate(inputs) if sum(col) < 1]
    productive = _reachable(tuple(zip(*inputs)), leaking)
    if len(productive) < n:
        missing = [g for i, g in enumerate(m.goods) if i not in productive]
        raise SpecError(
            "nonproductive_cycle", "model.firms", f"Closed CRS input cycle in {missing}."
        )
    final = [i for i, g in enumerate(m.goods) if any(h.shares[g] for h in m.households)]
    active = _reachable(inputs, final)
    if len(active) < n:
        missing = [g for i, g in enumerate(m.goods) if i not in active]
        raise SpecError(
            "inactive_good", "model.goods", f"No direct or indirect final demand for {missing}."
        )

    # D[h,j] is the household's share of one unit of sales in sector j.
    income = tuple(
        tuple(
            sum(h.endowment[k] * f.inputs.get(k, 0) / m.resources[k] for k in m.factors)
            + f.owners[h.id] * f.margin
            for f in m.firms
        )
        for h in m.households
    )
    for i, row in enumerate(income):
        if not any(row):
            raise SpecError(
                "zero_wealth",
                f"model.households[{i}]",
                "Assign a factor or positive-profit shares.",
            )
    feedback = tuple(
        tuple(
            inputs[j][i] + sum(h.shares[g] * income[k][j] for k, h in enumerate(m.households))
            for j in range(n)
        )
        for i, g in enumerate(m.goods)
    )
    # Column stochastic by budget balance. Strong connectivity makes the
    # positive circulation unique up to scale, even for periodic networks.
    if any(len(_reachable(cols, [0])) < n for cols in (feedback, tuple(zip(*feedback)))):
        raise SpecError(
            "disconnected_network",
            "model.markets",
            "Sales flows must be strongly connected for a unique strictly positive circulation.",
        )
    scale = tuple(Fraction(i == 0) for i in range(n))
    value = (scale,) + tuple(
        tuple(Fraction(i == j) - feedback[i][j] for j in range(n)) for i in range(1, n)
    )
    log_price = tuple(tuple(Fraction(i == j) - inputs[i][j] for j in range(n)) for i in range(n))
    return _System(income, feedback, value, log_price)


def _reduced(m, system):
    def render(rows):
        return [list(map(_render, row)) for row in rows]

    return {
        "goods": list(m.goods),
        "households": [h.id for h in m.households],
        "income_coefficients": render(system.income),
        "sales_feedback": render(system.feedback),
        "sales_matrix": render(system.value),
        "sales_rhs": [1] + [0] * (len(m.goods) - 1),
        "log_price_matrix": render(system.log_price),
        "log_price_rhs": "(1-sum(a))*log(V) - log(A) - sum(a*log(a)) + sum_factors(a*log(w))",
        "factor_prices": "w[k] = sum_j a[k,j]*V[j] / resources[k]",
        "dropped_market": m.goods[0],
        "normalization": "Set gross sales of the first product to one, then divide all nominal values by the numeraire price.",
    }


def compile_problem(m: Economy) -> dict:
    """Name each primitive equation and expose the two reduced systems."""
    system = _system(m)
    rows = []
    variables = {f"p.{g}": "positive" for g in m.markets}

    def equation(key, text, refs, source, active=True):
        rows.append(
            {
                "id": key,
                "expression": text,
                "variables": list(dict.fromkeys(refs)),
                "source": source,
                "used_for_closure": active,
            }
        )

    for h in m.households:
        income = f"I.{h.id}"
        variables[income] = "positive"
        receipts = {f"p.{k}": q for k, q in h.endowment.items() if q}
        receipts.update({f"profit.{f.id}": f.owners[h.id] for f in m.firms if f.owners[h.id]})
        rhs = " + ".join(f"({q})*{k}" for k, q in receipts.items())
        equation(f"income.{h.id}", f"{income} = {rhs}", [income, *receipts], h.source)
        spending = []
        refs = [income]
        for g, share in h.shares.items():
            c, p = f"c.{h.id}.{g}", f"p.{g}"
            variables[c] = "positive" if share else "nonnegative"
            spending.append(f"{p}*{c}")
            refs.extend((p, c))
            equation(
                f"demand.{h.id}.{g}",
                f"{p}*{c} = ({share})*{income}",
                [p, c] + ([income] if share else []),
                h.source,
            )
        equation(f"budget.{h.id}", f"{' + '.join(spending)} = {income}", refs, h.source, False)
    for f in m.firms:
        y, p, pi = f"output.{f.id}", f"p.{f.output}", f"profit.{f.id}"
        variables[y] = "positive"
        variables[pi] = "positive" if f.margin else "nonnegative"
        tech = [f"({f.productivity})"]
        bill = []
        xs = []
        cost_refs = []
        for g, a in f.inputs.items():
            x, w = f"input.{f.id}.{g}", f"p.{g}"
            variables[x] = "positive"
            tech.append(f"{x}^({a})")
            bill.append(f"{w}*{x}")
            xs.append(x)
            cost_refs.extend((w, x))
            equation(f"optimality.{f.id}.{g}", f"{w}*{x} = ({a})*{p}*{y}", [w, x, p, y], f.source)
        equation(f"technology.{f.id}", f"{y} = {'*'.join(tech)}", [y, *xs], f.source)
        equation(
            f"profit.{f.id}",
            f"{pi} + {' + '.join(bill)} = {p}*{y}",
            [pi, *cost_refs, p, y],
            f.source,
        )
        equation(
            f"returns.{f.id}",
            f"{pi} = ({f.margin})*{p}*{y}",
            [pi, p, y] if f.margin else [pi],
            f.source,
            False,
        )

    for g in m.markets:
        buyers = [f"input.{f.id}.{g}" for f in m.firms if g in f.inputs]
        sellers = []
        if g in m.goods:
            buyers.extend(f"c.{h.id}.{g}" for h in m.households)
            sellers = [f"output.{f.id}" for f in m.firms if f.output == g]
            supply = sellers[0]
        else:
            supply = str(m.resources[g])
        source = m.raw.get("market_sources", {}).get(
            g, f"model.markets[{m.raw['markets'].index(g)}]"
        )
        equation(
            f"market.{g}",
            f"{' + '.join(buyers)} = {supply}",
            buyers + sellers,
            source,
            g != m.goods[0],
        )
    unit = f"p.{m.numeraire}"
    equation("normalization", f"{unit} = 1", [unit], "model.numeraire")
    active = [row for row in rows if row["used_for_closure"]]
    return {
        "model": m.to_dict(),
        "numeraire": m.numeraire,
        "goods": list(m.goods),
        "factors": list(m.factors),
        "parameters": {k: str(v) for k, v in m.parameters.items()},
        "parameter_sources": {
            k: _source(param, f"model.parameters.{k}")
            for k, param in m.raw.get("parameters", {}).items()
        },
        "variables": variables,
        "equations": rows,
        "returns_to_scale": {f.id: "constant" if not f.margin else "decreasing" for f in m.firms},
        "reduced_system": _reduced(m, system),
        "diagnostics": {
            "unknowns": len(variables),
            "active_equations": len(active),
            "structural_rank": _structural_rank(active),
            "dropped_market": m.goods[0],
            "intermediate_spectral_radius_below_one": True,
            "sales_flow_strongly_connected": True,
            "positive_final_or_indirect_demand": True,
        },
    }


def _decimal(q: Fraction) -> Decimal:
    return Decimal(q.numerator) / Decimal(q.denominator)


def _log(q: Fraction) -> Decimal:
    return _decimal(q).ln()


def _level(log_value):
    if abs(log_value) > 710:
        raise SpecError("numeric_range", "model", "Rescale production or factor units.")
    result = float(log_value.exp())
    if not math.isfinite(result) or result < float_info.min:
        raise SpecError("numeric_range", "model", "Rescale production or factor units.")
    return result


def _recover(m, system, sales):
    # The absolute determinant of the nonsingular rational price matrix is
    # at least one over the product of the row denominators. Allow extra
    # precision for near-closed loops before solving the log-price equations.
    guards = sum(len(str(math.lcm(*(q.denominator for q in row)))) for row in system.log_price)
    with localcontext(prec=60 + guards):
        prices = {
            k: _log(sum(f.inputs.get(k, 0) * v for f, v in zip(m.firms, sales)) / m.resources[k])
            for k in m.factors
        }
        rhs = []
        log_sales = list(map(_log, sales))
        for f, log_v in zip(m.firms, log_sales):
            b = _decimal(f.margin) * log_v - _log(f.productivity)
            for k, a in f.inputs.items():
                b += _decimal(a) * (prices.get(k, Decimal(0)) - _log(a))
            rhs.append(Fraction(b))
        price_logs = _solve_linear(system.log_price, tuple(rhs))
        prices.update(zip(m.goods, map(_decimal, price_logs)))
        unit = prices[m.numeraire]
        firms = {}
        for f, log_v in zip(m.firms, log_sales):
            firms[f.id] = {
                "inputs": {g: _level(_log(a) + log_v - prices[g]) for g, a in f.inputs.items()},
                "output": _level(log_v - prices[f.output]),
                "profit": _level(_log(f.margin) + log_v - unit) if f.margin else 0.0,
            }
        incomes = {}
        allocations = {}
        for h, row in zip(m.households, system.income):
            log_income = _log(sum(q * v for q, v in zip(row, sales)))
            incomes[h.id] = _level(log_income - unit)
            allocations[h.id] = {
                g: _level(_log(s) + log_income - prices[g]) if s else 0.0
                for g, s in h.shares.items()
            }
        return {
            "prices": {k: _level(p - unit) for k, p in prices.items()},
            "incomes": incomes,
            "allocations": allocations,
            "firms": firms,
        }


def solve(m: Economy) -> dict:
    system = _system(m)
    rhs = tuple(Fraction(i == 0) for i in range(len(m.goods)))
    sales = _solve_linear(system.value, rhs)
    if min(sales) <= 0:
        raise SpecError("zero_sales", "model.markets", "All sectors need strictly positive sales.")
    try:
        candidate = _recover(m, system, sales)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise SpecError(
            "numeric_range", "model", "Cannot resolve the price or quantity scales."
        ) from exc
    checks = verify(m, candidate)
    if not checks["valid"]:
        raise SpecError(
            "invalid_equilibrium", "model", "Production plans failed the independent checks."
        )
    return {
        "status": "verified",
        "converged": True,
        "candidate": candidate,
        "sales_relative_to_first": dict(zip(m.goods, map(_render, sales))),
        "checks": checks,
    }


def verify(m: Economy, candidate: dict) -> dict:
    """Check budgets, technologies, original firm FOCs and physical clearing.

    No linear solve or demand propagation is used, including for the omitted
    goods market. Quantities on zero-share household goods must be exactly zero.
    """
    fields(candidate, "candidate", tuple(CANDIDATE_SCHEMA["required"]))

    def level(raw, path, *, positive=True):
        q = rational(raw, path, digits=400)
        if q < 0 or (positive and not q):
            qualifier = "positive" if positive else "nonnegative"
            raise SpecError("invalid_candidate", path, f"Expected a {qualifier} level.")
        return q

    def vector(raw, path, keys, *, positive=True):
        fields(raw, path, tuple(keys))
        return {k: level(raw[k], f"{path}.{k}", positive=positive) for k in keys}

    ids = tuple(h.id for h in m.households)
    p = vector(candidate["prices"], "candidate.prices", m.markets)
    incomes = vector(candidate["incomes"], "candidate.incomes", ids)
    fields(candidate["allocations"], "candidate.allocations", ids)
    allocations = {
        h: vector(
            candidate["allocations"][h], f"candidate.allocations.{h}", m.goods, positive=False
        )
        for h in ids
    }
    fields(candidate["firms"], "candidate.firms", tuple(f.id for f in m.firms))
    errors = {}

    def check(key, left, right):
        scale = max(abs(left), abs(right))
        errors[key] = float((left - right) / scale) if scale else 0.0

    check("normalization", p[m.numeraire], 1)
    demands = {g: Fraction() for g in m.markets}
    supply = dict(m.resources)
    profits = {}
    for f in m.firms:
        path = f"candidate.firms.{f.id}"
        plan = fields(candidate["firms"][f.id], path, ("inputs", "output", "profit"))
        inputs = vector(plan["inputs"], path + ".inputs", f.inputs)
        y = level(plan["output"], path + ".output")
        pi = level(plan["profit"], path + ".profit", positive=False)
        supply[f.output] = y
        profits[f.id] = pi
        revenue = p[f.output] * y
        bill = Fraction()
        with localcontext(prec=60):
            gap = _log(y) - _log(f.productivity)
            for g, a in f.inputs.items():
                x = inputs[g]
                demands[g] += x
                bill += p[g] * x
                gap -= _decimal(a) * _log(x)
                check(f"optimality.{f.id}.{g}", p[g] * x, a * revenue)
            errors[f"technology.{f.id}"] = float(gap)
        check(f"profit.{f.id}", pi + bill, revenue)
        check(f"returns.{f.id}", pi, f.margin * revenue)
    for h in m.households:
        income = incomes[h.id]
        claims = sum(p[k] * q for k, q in h.endowment.items())
        claims += sum(f.owners[h.id] * profits[f.id] for f in m.firms)
        check(f"income.{h.id}", income, claims)
        spending = Fraction()
        for g, share in h.shares.items():
            c = allocations[h.id][g]
            demands[g] += c
            spending += p[g] * c
            check(f"demand.{h.id}.{g}", p[g] * c, share * income)
        check(f"budget.{h.id}", spending, income)
    for g in m.markets:
        check(f"market.{g}", demands[g], supply[g])

    maxima = {}
    for key, value in errors.items():
        condition, _, path = key.partition(".")
        if condition not in ("market", "normalization"):
            actor = path.partition(".")[0]
            maxima[actor] = max(maxima.get(actor, 0.0), abs(value))

    residual = max(map(abs, errors.values()))
    return {
        "valid": residual <= TOLERANCE,
        "residual": residual,
        "tolerance": TOLERANCE,
        "residuals": errors,
        "households": {h.id: maxima[h.id] for h in m.households},
        "firms": {f.id: maxima[f.id] for f in m.firms},
        "markets": {g: errors[f"market.{g}"] for g in m.markets},
    }
