"""Task-level automation, compute permits and data rights in a closed economy.

A firm can use either technology or split production at a cost tie. The
solver enumerates complementary bases over rationals. The independent audit
checks profits against a firm's global best response at the quoted prices.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from itertools import combinations

from .model import NAME_PATTERN, NUMBER_PATTERN, SpecError, fields, identifier, rational
from .solver import _render, _solve_linear
from .static_model import _array, _source

KIND = "automation.tasks"
MAX_TASKS = 3
_PARAMETERS = ("labor", "compute_labor", "privacy_cost", "worker_profit_share", "worker_rent_share")
_POLICY = ("capacity", "worker_data_share")
_TECHNOLOGY = ("intercept", "slope", "human_labor", "ai_compute", "ai_licenses")
_TOTALS = (
    "wage",
    "permit_price",
    "license_price",
    "compute_price",
    "compute",
    "unused_capacity",
    "licenses",
    "direct_labor",
    "operations_labor",
    "unused_labor",
    "output",
    "wage_bill",
    "profit",
    "license_fees",
    "capacity_rent",
    "automation_share",
    "labor_share",
)
_QUANTITIES = ("human", "ai", "human_cost", "ai_cost", "output", "profit")
_INCOMES = ("wages", "dividends", "licenses", "rent")
_ACCOUNTS = (*_INCOMES, "consumption", "utility")
_MODES = ("inactive", "human", "ai", "mixed")
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_SOURCE = {"type": "string", "minLength": 1, "maxLength": 500}


def _object(properties, optional=()):
    return {
        "type": "object",
        "properties": properties,
        "required": [k for k in properties if k not in optional],
        "additionalProperties": False,
    }


_TASK = _object(
    {
        "id": {"type": "string", "pattern": NAME_PATTERN},
        **dict.fromkeys(_TECHNOLOGY, _NUMBER),
        "source": _SOURCE,
    },
    ("source",),
)
MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "parameters": _object(dict.fromkeys(_PARAMETERS, _NUMBER)),
        "baseline": _object(dict.fromkeys(_POLICY, _NUMBER)),
        "policy": _object(dict.fromkeys(_POLICY, _NUMBER)),
        "tasks": {"type": "array", "minItems": 1, "maxItems": MAX_TASKS, "items": _TASK},
    }
)
CANDIDATE_SCHEMA = _object(
    {
        **dict.fromkeys(_TOTALS, _NUMBER),
        "tasks": {
            "type": "object",
            "additionalProperties": _object(
                {**dict.fromkeys(_QUANTITIES, _NUMBER), "mode": {"enum": list(_MODES)}}
            ),
        },
        "workers": _object(dict.fromkeys(_ACCOUNTS, _NUMBER)),
        "investors": _object(dict.fromkeys(_ACCOUNTS, _NUMBER)),
    }
)


@dataclass(frozen=True, slots=True)
class Task:
    id: str
    intercept: Fraction
    slope: Fraction
    human_labor: Fraction
    ai_compute: Fraction
    ai_licenses: Fraction
    source: str


@dataclass(frozen=True, slots=True)
class Policy:
    capacity: Fraction
    worker_data_share: Fraction


@dataclass(frozen=True, slots=True)
class Economy:
    labor: Fraction
    compute_labor: Fraction
    privacy_cost: Fraction
    worker_profit_share: Fraction
    worker_rent_share: Fraction
    tasks: tuple[Task, ...]
    baseline: Policy
    policy: Policy

    def to_dict(self):
        return {
            "kind": KIND,
            "parameters": {k: str(getattr(self, k)) for k in _PARAMETERS},
            "baseline": _strings(asdict(self.baseline)),
            "policy": _strings(asdict(self.policy)),
            "tasks": [_strings(asdict(t)) for t in self.tasks],
        }


def _strings(row):
    return {k: _render(v) if isinstance(v, Fraction) else v for k, v in row.items()}


def _parameters(raw, path, keys):
    values = {}
    for k in keys:
        key = f"{path}.{k}"
        q = rational(raw[k], key)
        if k.endswith("_share"):
            valid, rule = 0 <= q <= 1, "a share from zero to one"
        elif k == "capacity":
            valid, rule = q >= 0, "a nonnegative capacity"
        else:
            valid, rule = q > 0, "a strictly positive value"
        if not valid:
            raise SpecError("invalid_parameter", key, f"Use {rule}.")
        values[k] = q
    return values


def parse(spec: dict) -> Economy:
    fields(spec, "model", tuple(MODEL_SCHEMA["required"]))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")

    def group(key, names):
        path = f"model.{key}"
        return _parameters(fields(spec[key], path, names), path, names)

    tasks = []
    for i, row in enumerate(_array(spec["tasks"], "model.tasks", 1, MAX_TASKS)):
        path = f"model.tasks[{i}]"
        fields(row, path, ("id", *_TECHNOLOGY), ("source",))
        name = identifier(row["id"], path + ".id")
        if any(t.id == name for t in tasks):
            raise SpecError("duplicate_id", path + ".id", "Name each task once.")
        tasks.append(Task(name, **_parameters(row, path, _TECHNOLOGY), source=_source(row, path)))
    return Economy(
        **group("parameters", _PARAMETERS),
        tasks=tuple(tasks),
        baseline=Policy(**group("baseline", _POLICY)),
        policy=Policy(**group("policy", _POLICY)),
    )


def _references(m):
    return {
        "baseline": replace(m, policy=m.baseline),
        "capacity_only": replace(m, policy=replace(m.baseline, capacity=m.policy.capacity)),
        "rights_only": replace(
            m, policy=replace(m.baseline, worker_data_share=m.policy.worker_data_share)
        ),
    }


def compile_problem(m: Economy) -> dict:
    """Report the original optimization problems and all one-factor comparisons."""
    rows = []

    def equation(key, expression, source):
        rows.append({"id": key, "expression": expression, "source": source})

    for t in m.tasks:
        name = f"tasks.{t.id}"
        marginal = f"({t.intercept} - {t.slope} * (human + ai))"
        for key, expression in {
            "human_cost": f"human_cost = {t.human_labor} * wage",
            "ai_cost": f"ai_cost = {t.ai_compute} * compute_price + {t.ai_licenses} * license_price",
            "output": f"q = human + ai, output = {t.intercept} * q - ({t.slope}/2) * q^2",
            "profit": "profit = output - human_cost * human - ai_cost * ai",
            "human_choice": f"0 <= human _|_ human_cost - {marginal} >= 0",
            "ai_choice": f"0 <= ai _|_ ai_cost - {marginal} >= 0",
            "optimum": (
                f"profit = max(0, {t.intercept} - min(human_cost, ai_cost))^2 / (2 * {t.slope})"
            ),
            "mode": "Choose the cheaper input, permit mixtures at ties and report inactivity.",
        }.items():
            equation(f"{name}.{key}", expression, t.source)
    for key, expression in {
        "compute_price": "compute_price = compute_labor * wage + permit_price",
        "compute": "compute = sum(ai_compute * ai)",
        "operations": "operations_labor = compute_labor * compute",
        "labor": "direct_labor = sum(human_labor * human)",
        "employment": "unused_labor + direct_labor + operations_labor = labor",
        "labor_clearing": "0 <= wage _|_ unused_labor >= 0",
        "capacity": "unused_capacity + compute = capacity",
        "permit_clearing": "0 <= permit_price _|_ unused_capacity >= 0",
        "data": "licenses = sum(ai_licenses * ai)",
        "supply": "privacy_cost * licenses = worker_data_share * license_price",
        "output": "output = sum(task.output)",
        "profit": "profit = sum(task.profit)",
        "wages": "wage_bill = wage * (direct_labor + operations_labor)",
        "fees": "license_fees = license_price * licenses",
        "rent": "capacity_rent = permit_price * capacity",
        "compute_budget": "compute_price * compute = wage * operations_labor + capacity_rent",
        "value_added": "output = wage_bill + profit + license_fees + capacity_rent",
        "goods": "output = workers.consumption + investors.consumption",
        "automation": "automation_share * sum(human + ai) = sum(ai)",
        "labor_share": "labor_share * output = wage_bill",
    }.items():
        source = (
            "model.policy"
            if key in ("capacity", "permit_clearing", "supply")
            else "model.parameters"
        )
        equation(key, expression, source)
    for group in ("workers", "investors"):
        worker = group == "workers"
        for key, total, share in (
            ("wages", "wage_bill", "1"),
            ("dividends", "profit", "worker_profit_share"),
            ("licenses", "license_fees", "worker_data_share"),
            ("rent", "capacity_rent", "worker_rent_share"),
        ):
            share = share if worker else f"(1 - {share})"
            source = "model.policy" if key == "licenses" else "model.parameters"
            equation(f"{group}.{key}", f"{key} = {share} * {total}", source)
        source = "EconSpec household accounts in docs/automation.md"
        equation(f"{group}.budget", "consumption = wages + dividends + licenses + rent", source)
        loss = " - privacy_cost * sum(ai_licenses * ai)^2 / 2" if worker else ""
        equation(f"{group}.utility", f"utility = consumption{loss}", source)
    return {
        "model": m.to_dict(),
        "numeraire": "final good",
        "assumptions": [
            "One producer per task. Both methods deliver the same units within each task.",
            "Each AI use buys data permission and compute. One permit is needed per unit of compute.",
            "Workers supply data, incur the privacy loss and own all labor.",
            "Investors collect the remaining dividends, royalties and permit rents.",
            "Both groups consume their entire income. Idle endowments have zero prices.",
        ],
        "equations": rows,
        "references": {name: ref.to_dict() for name, ref in _references(m).items()},
        "solver": "Enumerate rational complementary bases. Report one equilibrium without claiming uniqueness.",
    }


def _basic_points(m: Economy):
    """Enumerate supports of z >= 0, M z >= b, z·(M z - b) = 0.

    Each pair of columns is human and automated task volume. Final columns
    are wage, permit and license price. The last row requires data supply
    even if either price or ownership is zero, because demand is nonnegative.
    """
    methods = []
    for t in m.tasks:
        methods.append((t, t.human_labor, Fraction(), Fraction()))
        methods.append((t, t.ai_compute * m.compute_labor, t.ai_compute, t.ai_licenses))
    matrix = [
        [t.slope * (s.id == t.id) for s, *_ in methods] + [labor, k, d]
        for t, labor, k, d in methods
    ]
    supply = m.policy.worker_data_share / m.privacy_cost
    for j in (1, 2, 3):
        matrix.append([-method[j] for method in methods] + [0, 0, supply if j == 3 else 0])
    rhs = [t.intercept for t, *_ in methods] + [-m.labor, -m.policy.capacity, Fraction()]
    points = set()
    for size in range(1, len(rhs) + 1):
        for support in combinations(range(len(rhs)), size):
            if support[0] >= len(methods):
                continue
            try:
                values = _solve_linear(
                    tuple(tuple(matrix[i][j] for j in support) for i in support),
                    tuple(rhs[i] for i in support),
                )
            except SpecError as exc:
                if exc.code != "singular_system":
                    raise
                continue
            if any(v < 0 for v in values):
                continue
            point = [Fraction()] * len(rhs)
            for i, q in zip(support, values, strict=True):
                point[i] = q
            if all(sum(row[i] * point[i] for i in support) >= b for row, b in zip(matrix, rhs)):
                points.add(tuple(point))
    if not points:
        raise SpecError("no_candidate", "model", "No feasible complementary basis was found.")
    return points


def _mode(h, a):
    return _MODES[int(h > 0) + 2 * int(a > 0)]


def _allocation(m, point):
    w, permit, price = point[-3:]
    compute_price = w * m.compute_labor + permit
    tasks = {}
    direct = compute = licenses = human = ai = output = profit = Fraction()
    for i, t in enumerate(m.tasks):
        h, a = point[2 * i : 2 * i + 2]
        human_cost = t.human_labor * w
        ai_cost = t.ai_compute * compute_price + t.ai_licenses * price
        sales = (h + a) * (t.intercept - t.slope * (h + a) / 2)
        earnings = sales - h * human_cost - a * ai_cost
        tasks[t.id] = _strings(
            {
                "human": h,
                "ai": a,
                "human_cost": human_cost,
                "ai_cost": ai_cost,
                "output": sales,
                "profit": earnings,
                "mode": _mode(h, a),
            }
        )
        direct += h * t.human_labor
        compute += a * t.ai_compute
        licenses += a * t.ai_licenses
        human += h
        ai += a
        output += sales
        profit += earnings
    operations = compute * m.compute_labor
    wages = w * m.labor
    fees = price * licenses
    rent = permit * compute
    totals = {
        "wage": w,
        "permit_price": permit,
        "license_price": price,
        "compute_price": compute_price,
        "compute": compute,
        "unused_capacity": m.policy.capacity - compute,
        "licenses": licenses,
        "direct_labor": direct,
        "operations_labor": operations,
        "unused_labor": m.labor - direct - operations,
        "output": output,
        "wage_bill": wages,
        "profit": profit,
        "license_fees": fees,
        "capacity_rent": rent,
        "automation_share": ai / (human + ai),
        "labor_share": wages / output,
    }
    workers = {
        "wages": wages,
        "dividends": m.worker_profit_share * profit,
        "licenses": m.policy.worker_data_share * fees,
        "rent": m.worker_rent_share * rent,
    }
    investors = {
        k: total - workers[k]
        for k, total in zip(_INCOMES, (wages, profit, fees, rent), strict=True)
    }
    workers["consumption"] = sum(workers.values())
    workers["utility"] = workers["consumption"] - m.privacy_cost * licenses**2 / 2
    investors["consumption"] = sum(investors.values())
    investors["utility"] = investors["consumption"]
    return {
        **_strings(totals),
        "tasks": tasks,
        "workers": _strings(workers),
        "investors": _strings(investors),
    }


def _read(row, keys, path):
    return {k: rational(row[k], f"{path}.{k}", digits=2048) for k in keys}


def verify(m: Economy, candidate: dict) -> dict:
    """Test the original firm and household problems without the elimination matrix."""
    fields(candidate, "candidate", tuple(CANDIDATE_SCHEMA["required"]))
    z = _read(candidate, _TOTALS, "candidate")
    tasks = fields(candidate["tasks"], "candidate.tasks", tuple(t.id for t in m.tasks))
    errors = {}

    def check(key, left, right):
        errors[key] = _render(left - right)

    def signs(row, prefix):
        for k, value in row.items():
            if k != "utility" and value < 0:
                errors[f"{prefix}.{k}.nonnegative"] = _render(value)

    signs(z, "candidate")
    w, r, p = z["wage"], z["permit_price"], z["license_price"]
    direct = compute = licenses = total = ai = profit = output = Fraction()
    for t in m.tasks:
        name = f"tasks.{t.id}"
        path = f"candidate.{name}"
        row = fields(tasks[t.id], path, (*_QUANTITIES, "mode"))
        x = _read(row, _QUANTITIES, path)
        signs(x, name)
        h, a = x["human"], x["ai"]
        q = h + a
        hc = t.human_labor * w
        ac = t.ai_compute * z["compute_price"] + t.ai_licenses * p
        check(f"{name}.human_cost", x["human_cost"], hc)
        check(f"{name}.ai_cost", x["ai_cost"], ac)
        check(f"{name}.output", x["output"], t.intercept * q - t.slope * q**2 / 2)
        check(f"{name}.profit", x["profit"], x["output"] - hc * h - ac * a)
        marginal = t.intercept - t.slope * q
        check(f"{name}.human_choice", min(h, hc - marginal), 0)
        check(f"{name}.ai_choice", min(a, ac - marginal), 0)
        # Optimizing over all nonnegative quantities, including the shutdown option,
        # yields this upper bound. Attainment also rules out costly technology choices.
        best = max(0, t.intercept - min(hc, ac)) ** 2 / (2 * t.slope)
        check(f"{name}.optimum", x["profit"], best)
        check(f"{name}.mode", int(row["mode"] != _mode(h, a)), 0)
        direct += t.human_labor * h
        compute += t.ai_compute * a
        licenses += t.ai_licenses * a
        total += q
        ai += a
        profit += x["profit"]
        output += x["output"]
    check("compute_price", z["compute_price"], m.compute_labor * w + r)
    check("compute", z["compute"], compute)
    check("operations", z["operations_labor"], m.compute_labor * compute)
    check("labor", z["direct_labor"], direct)
    check("employment", z["unused_labor"] + direct + z["operations_labor"], m.labor)
    check("labor_clearing", w * z["unused_labor"], 0)
    check("capacity", z["unused_capacity"] + compute, m.policy.capacity)
    check("permit_clearing", r * z["unused_capacity"], 0)
    check("data", z["licenses"], licenses)
    check("supply", m.privacy_cost * licenses, m.policy.worker_data_share * p)
    check("output", z["output"], output)
    check("profit", z["profit"], profit)
    check("wages", z["wage_bill"], w * (direct + z["operations_labor"]))
    check("fees", z["license_fees"], p * licenses)
    check("rent", z["capacity_rent"], r * m.policy.capacity)
    check(
        "compute_budget",
        z["compute_price"] * compute,
        w * z["operations_labor"] + z["capacity_rent"],
    )
    check("automation", z["automation_share"] * total, ai)
    check("labor_share", z["labor_share"] * output, z["wage_bill"])
    receipts = z["wage_bill"], profit, z["license_fees"], z["capacity_rent"]
    shares = (1, m.worker_profit_share, m.policy.worker_data_share, m.worker_rent_share)
    check("value_added", output, sum(receipts))
    spending = Fraction()
    for group in ("workers", "investors"):
        path = f"candidate.{group}"
        row = _read(fields(candidate[group], path, _ACCOUNTS), _ACCOUNTS, path)
        signs(row, group)
        for k, income, share in zip(_INCOMES, receipts, shares, strict=True):
            expected = income * (share if group == "workers" else 1 - share)
            check(f"{group}.{k}", row[k], expected)
        check(f"{group}.budget", row["consumption"], sum(row[k] for k in _INCOMES))
        loss = m.privacy_cost * licenses**2 / 2 if group == "workers" else 0
        check(f"{group}.utility", row["utility"], row["consumption"] - loss)
        spending += row["consumption"]
    check("goods", output, spending)
    failed = [key for key, residual in errors.items() if residual != "0"]
    return {"valid": not failed, "exact": True, "violations": failed, "residuals": errors}


def _delta(new, old):
    return {f"delta_{key}": _render(Fraction(new[key]) - Fraction(old[key])) for key in _TOTALS}


def solve(m: Economy) -> dict:
    """Vary capacity and ownership separately and together, holding technology fixed."""
    results, checks, selection = {}, {}, {}
    for name, scenario in {"candidate": m, **_references(m)}.items():
        points = _basic_points(scenario)
        point = min(points, key=lambda z: (z[-3:], z[:-3]))
        row = _allocation(scenario, point)
        audit = verify(scenario, row)
        if not audit["valid"]:
            raise SpecError("verification_failed", name, f"Failed equations: {audit['violations']}")
        results[name], checks[name] = row, audit
        selection[name] = {
            "distinct_basic_points": len(points),
            "price_indeterminacy_at_zero_supply": (
                scenario.policy.capacity == 0 or scenario.policy.worker_data_share == 0
            ),
        }
    both, base = results["candidate"], results["baseline"]
    cap, rights = results["capacity_only"], results["rights_only"]
    return {
        "status": "verified",
        "converged": True,
        **results,
        "checks": checks.pop("candidate"),
        "reference_checks": checks,
        "selection": selection,
        "comparison": {
            "vs_baseline": _delta(both, base),
            "capacity_only_vs_baseline": _delta(cap, base),
            "rights_only_vs_baseline": _delta(rights, base),
            "vs_capacity_only": _delta(both, cap),
            "vs_rights_only": _delta(both, rights),
        },
    }
