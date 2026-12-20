"""Aiyagari stationary economies with incomplete insurance and an asset floor.

Continuous savings maximize utility plus piecewise linear continuation value.
Transitions split off-grid savings between adjacent assets preserving the mean.
The checker tests every feasible segment, reconstructs the joint distribution
one period ahead, and audits factor prices and market clearing.
"""

from __future__ import annotations

import itertools
import math
from bisect import bisect_right
from copy import deepcopy
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext

from .data_compute import number
from .model import NUMBER_PATTERN, SpecError, fields, rational

KIND = "households.aiyagari"
TOL = 1e-8
MIN_INTERVALS = 20
MAX_INTERVALS = 360
_CASES = {"baseline": "baseline_borrowing_limit", "policy": "borrowing_limit"}
_PARAMS = ("beta", "alpha", "productivity", "depreciation", *_CASES.values())
_QUANTILES = ("p10", "p25", "p50", "p75", "p90")
_METRICS = (
    "interest",
    "wage",
    "capital",
    "output",
    "assets",
    "consumption",
    "debt_share",
    "at_floor",
    *_QUANTILES,
)
_VECTORS = ("savings", "household_consumption", "values", "distribution")
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}


def _obj(props):
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


def _list(item, low=2, high=2):
    return {"type": "array", "items": item, "minItems": low, "maxItems": high}


MODEL_SCHEMA = _obj(
    {
        "kind": {"const": KIND},
        "parameters": _obj(dict.fromkeys(_PARAMS, _NUMBER)),
        "income": _obj({"efficiency": _list(_NUMBER), "transition": _list(_list(_NUMBER))}),
        "grid": _obj(
            {
                "asset_max": _NUMBER,
                "intervals": {
                    "type": "integer",
                    "minimum": MIN_INTERVALS,
                    "maximum": MAX_INTERVALS,
                },
            }
        ),
    }
)
_ARRAY = _list(_NUMBER, MIN_INTERVALS + 1, MAX_INTERVALS + 1)
_REGIME = _obj(
    {
        "asset_floor": _NUMBER,
        "grid": _ARRAY,
        **dict.fromkeys(_VECTORS, _list(_ARRAY)),
        **dict.fromkeys(_METRICS, _NUMBER),
    }
)
CANDIDATE_SCHEMA = _obj(
    {
        **dict.fromkeys(_CASES, _REGIME),
        "comparison": _obj({"delta_" + k: _NUMBER for k in _METRICS}),
    }
)


@dataclass(frozen=True, slots=True)
class Economy:
    beta: float
    alpha: float
    productivity: float
    depreciation: float
    baseline_borrowing_limit: float
    borrowing_limit: float
    efficiency: tuple[float, float]
    transition: tuple[tuple[float, float], tuple[float, float]]
    asset_max: float
    intervals: int
    raw: dict

    def to_dict(self):
        return deepcopy(self.raw)

    @property
    def labor(self):
        up, down = self.transition[0][1], self.transition[1][0]
        low, high = self.efficiency
        return (down * low + up * high) / (up + down)


def _pair(value, path):
    if not isinstance(value, list) or len(value) != 2:
        raise SpecError("invalid_length", path, "Supply a pair in low, high order.")
    return tuple(rational(x, f"{path}[{i}]") for i, x in enumerate(value))


def parse(spec: dict) -> Economy:
    fields(spec, "model", ("kind", "parameters", "income", "grid"))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    pars = fields(spec["parameters"], "model.parameters", _PARAMS)
    p = {k: rational(v, f"model.parameters.{k}") for k, v in pars.items()}
    for k, x in p.items():
        if k in ("beta", "alpha"):
            ok = 0 < x < 1 and 0 < float(x) < 1
        elif k == "productivity":
            ok = x > 0
        elif k == "depreciation":
            ok = 0 <= x <= 1
        else:
            ok = x >= 0
        if not ok:
            raise SpecError(
                "invalid_parameter",
                f"model.parameters.{k}",
                "Use positive productivity, beta and alpha in (0,1), depreciation in [0,1] and nonnegative debt limits.",
            )
    grid = fields(spec["grid"], "model.grid", ("asset_max", "intervals"))
    upper = rational(grid["asset_max"], "model.grid.asset_max")
    n = grid["intervals"]
    if type(n) is not int or not MIN_INTERVALS <= n <= MAX_INTERVALS:
        raise SpecError(
            "invalid_count",
            "model.grid.intervals",
            f"Use {MIN_INTERVALS}–{MAX_INTERVALS} asset intervals.",
        )
    if upper <= 0 or any(upper < p[k] for k in _CASES.values()):
        raise SpecError(
            "invalid_grid",
            "model.grid.asset_max",
            "Use a positive upper bound at least as large as each debt limit.",
        )
    inc = fields(spec["income"], "model.income", ("efficiency", "transition"))
    z = _pair(inc["efficiency"], "model.income.efficiency")
    if not 0 < z[0] < z[1] or float(z[0]) >= float(z[1]):
        raise SpecError(
            "invalid_income",
            "model.income.efficiency",
            "Use two distinct positive efficiency levels, low then high.",
        )
    rows = inc["transition"]
    if not isinstance(rows, list) or len(rows) != 2:
        raise SpecError("invalid_length", "model.income.transition", "Use a 2 by 2 matrix.")
    probabilities = []
    for i, row in enumerate(rows):
        path = f"model.income.transition[{i}]"
        pair = _pair(row, path)
        if sum(pair) != 1 or not all(0 < float(x) < 1 for x in pair):
            raise SpecError(
                "invalid_transition", path, "Use positive probabilities adding to one in each row."
            )
        probabilities.append(pair)
    raw = {
        "kind": KIND,
        "parameters": {k: str(p[k]) for k in _PARAMS},
        "income": {
            "efficiency": list(map(str, z)),
            "transition": [list(map(str, row)) for row in probabilities],
        },
        "grid": {"asset_max": str(upper), "intervals": n},
    }
    return Economy(
        **{k: float(x) for k, x in p.items()},
        efficiency=tuple(map(float, z)),
        transition=tuple(tuple(map(float, row)) for row in probabilities),
        asset_max=float(upper),
        intervals=n,
        raw=raw,
    )


def _grid(m, limit):
    # A quadratic grid near the borrowing constraint with an exact zero
    # node, so mass at zero is not counted as household debt.
    n = m.intervals
    below = max(1, round(n * math.sqrt(limit / (m.asset_max + limit)))) if limit else 0
    grid = [limit * ((j / below) * (j / below) - 1) for j in range(below)]
    grid.append(0.0)
    shift = math.sqrt(limit)
    step = (math.sqrt(m.asset_max + limit) - shift) / (n - below)
    grid.extend(x * (2 * shift + x) for x in (step * j for j in range(1, n - below)))
    grid.append(m.asset_max)
    return grid


def _power(x, y):
    # Keep factor prices deterministic at closely spaced asset-market roots.
    with localcontext(Context(prec=40)):
        return float(Decimal.from_float(x) ** Decimal.from_float(y))


def _prices(m, r):
    ratio = _power(m.alpha * m.productivity / (r + m.depreciation), 1 / (1 - m.alpha))
    wage = (1 - m.alpha) * m.productivity * _power(ratio, m.alpha)
    if not 0 < ratio * m.labor < math.inf or not 0 < wage < math.inf:
        raise _range_error()
    return ratio * m.labor, wage


def _chain(choice, matrix, discount=1.0):
    rows = []
    for i, (j, t) in enumerate(choice):
        p, q = matrix[i % 2]
        if t == 0.0:
            rows.append({2 * j: discount * p, 2 * j + 1: discount * q})
        else:
            rows.append(
                {
                    2 * j: discount * p * (1 - t),
                    2 * j + 1: discount * q * (1 - t),
                    2 * j + 2: discount * p * t,
                    2 * j + 3: discount * q * t,
                }
            )
    return rows


def _eliminate(rows, reward=None):
    """Eliminate sparse states in descending order for policy values or stationary masses."""
    size = len(rows)
    incoming = [set() for _ in rows]
    for i, row in enumerate(rows):
        for j in row:
            if i < j:
                incoming[j].add(i)
    stationary = reward is None
    if stationary:
        weights = [{} for _ in rows]
    for k in reversed(range(int(stationary), size)):
        row = rows[k]
        diagonal = row.pop(k, 0.0)
        # Summing outgoing probabilities avoids catastrophic cancellation in
        # 1-P_kk for nearly absorbing states (GTH reduction).
        denom = math.fsum(row.values()) if stationary else 1 - diagonal
        if not math.isfinite(denom):
            raise _range_error()
        if denom <= 0:
            raise SpecError(
                "singular_chain",
                "model.grid",
                "A state could not be eliminated at working precision. Check the income process and grid.",
            )
        if not stationary:
            reward[k] /= denom
        for j in row:
            row[j] /= denom
        for i in incoming[k]:
            target = rows[i]
            factor = target.pop(k)
            if stationary:
                weights[k][i] = factor / denom
            else:
                reward[i] += factor * reward[k]
            for j, p in row.items():
                if i < j and j not in target:
                    incoming[j].add(i)
                target[j] = target.get(j, 0.0) + factor * p
    if stationary:
        mass = [1.0]
        for row in weights[1:]:
            mass.append(math.fsum(p * mass[j] for j, p in row.items()))
        total = math.fsum(mass)
        if not math.isfinite(total):
            raise _range_error()
        return [p / total for p in mass]
    for k, row in enumerate(rows):
        reward[k] += math.fsum(v * reward[j] for j, v in row.items())
    return reward


def _stationary(rows):
    """Restrict GTH reduction to the unique recurrent class, if it exists."""

    def visit(graph, start, seen):
        todo = [start]
        while todo:
            state = todo.pop()
            if state not in seen:
                seen.add(state)
                todo.extend(graph[state])
        return seen

    reverse = [[] for _ in rows]
    forward = [[] for _ in rows]
    for i, row in enumerate(rows):
        for j, p in row.items():
            if p > 0:
                reverse[j].append(i)
                forward[i].append(j)
    # The last new DFS root in the reverse graph is a candidate that every
    # state can reach. Multiple closed classes preclude such a root.
    seen = set()
    for i in range(len(rows)):
        if i not in seen:
            anchor = i
            visit(reverse, i, seen)
    if len(visit(reverse, anchor, set())) != len(rows):
        raise SpecError(
            "multiple_stationary_classes",
            "model.grid",
            "Multiple stationary classes at the trial prices. Refine the grid.",
        )
    active = sorted(visit(forward, anchor, set()))
    position = {state: i for i, state in enumerate(active)}
    reduced = [{position[j]: p for j, p in rows[i].items() if p > 0} for i in active]
    mass = [0.0] * len(rows)
    for i, p in zip(active, _eliminate(reduced), strict=True):
        mass[i] = p
    return mass


def _improve(m, grid, cash, values):
    n = len(grid)
    choice = [None] * (2 * n)
    utility = [0.0] * (2 * n)
    for z, (p, q) in enumerate(m.transition):
        cont = [m.beta * (p * values[j] + q * values[j + 1]) for j in range(0, 2 * n, 2)]
        slopes = [(cont[j + 1] - cont[j]) / (grid[j + 1] - grid[j]) for j in range(n - 1)]
        # At an interior choice on segment j, u'(cash-a') equals its slope.
        cstar = [1 / math.sqrt(s) if s > 0 else math.inf for s in slopes]
        monotone = all(a <= b for a, b in itertools.pairwise(cstar))
        j = 0
        for i in range(z, 2 * n, 2):
            money = cash[i]
            if monotone:
                while j < n - 2 and money > grid[j + 1] + cstar[j]:
                    j += 1
                saving = min(grid[j + 1], max(grid[j], money - cstar[j]))
            else:
                best = -math.inf
                for k, star in enumerate(cstar):
                    if grid[k] >= money:
                        break
                    trial = min(grid[k + 1], max(grid[k], money - star))
                    v = -1 / (money - trial) + cont[k] + slopes[k] * (trial - grid[k])
                    if v > best:
                        best, j, saving = v, k, trial
            if saving == grid[j + 1]:
                choice[i] = (j + 1, 0.0)
            else:
                choice[i] = (j, (saving - grid[j]) / (grid[j + 1] - grid[j]))
            utility[i] = -1 / (money - saving)
    return choice, utility


def _policies(m, grid, rate, wage, guess):
    cash = [(1 + rate) * a + wage * z for a in grid for z in m.efficiency]
    if not all(map(math.isfinite, cash)):
        raise _range_error()
    if cash[0] <= grid[0]:
        raise SpecError(
            "infeasible_debt",
            "model.parameters",
            "At this debt limit low earnings cannot cover interest and positive consumption.",
        )
    values = guess if guess else [-1 / (c - grid[0]) for c in cash]
    for _ in range(35):
        choice, utility = _improve(m, grid, cash, values)
        updated = _eliminate(_chain(choice, m.transition, m.beta), utility)
        if not all(map(math.isfinite, updated)):
            raise _range_error()
        gap = max(abs(v - w) for v, w in zip(updated, values, strict=True))
        values = updated
        if gap < 1e-10:
            mass = _stationary(_chain(choice, m.transition))
            saving = [grid[j] + t * (grid[j + 1] - grid[j]) if t else grid[j] for j, t in choice]
            consumption = [v - a for v, a in zip(cash, saving)]
            assets = math.fsum(grid[i // 2] * p for i, p in enumerate(mass))
            return assets, values, mass, saving, consumption
    raise SpecError(
        "policy_iteration",
        "model.parameters",
        "Household policies did not converge at the trial prices.",
    )


def _clear(m, grid):
    # At the left bound the firm demands the entire grid ceiling. At
    # the right bound beta*(1+r) is strictly below one.
    low = m.alpha * m.productivity * _power(m.labor / m.asset_max, 1 - m.alpha) - m.depreciation
    high = (1 / m.beta - 1) * (1 - 1e-5)
    if low >= high:
        raise SpecError(
            "small_grid",
            "model.grid.asset_max",
            "Increase the upper grid bound to cover capital demand.",
        )
    # A low-income household at the debt floor must be able to roll over
    # principal and still consume. Wages decrease with r, so its feasibility
    # frontier may fall strictly inside the initial bracket.
    floor = grid[0]
    if floor < 0 and _prices(m, high)[1] * m.efficiency[0] + high * floor <= 0:
        ok, bad = low, high
        for _ in range(35):
            trial = (ok + bad) / 2
            earnings = _prices(m, trial)[1] * m.efficiency[0]
            if earnings + trial * floor > 0:
                ok = trial
            else:
                bad = trial
        if ok == low:
            raise SpecError(
                "infeasible_debt",
                "model.parameters",
                "Debt at the lower asset bound cannot be serviced in the low-income state.",
            )
        high = ok - (ok - low) * 1e-4
    guess = None
    previous = None
    rate = high
    for n in range(45):
        capital, wage = _prices(m, rate)
        assets, values, mass, saving, consumption = _policies(m, grid, rate, wage, guess)
        gap = assets - capital
        if abs(gap) < 5e-10:
            return rate, capital, wage, assets, values, mass, saving, consumption
        if n == 0 and gap <= 0:
            raise SpecError(
                "unbracketed_rate",
                "model.grid",
                "No capital-market bracket below the household discount rate. Try a wider or finer asset grid.",
            )
        if gap > 0:
            high = rate
        else:
            low = rate
        # Use the last two trials for a secant step. Retain bisection as
        # a fallback at kinks in the household policy functions.
        proposal = None
        if previous and previous[1] != gap and n % 10:
            proposal = rate - gap * (rate - previous[0]) / (gap - previous[1])
        previous = (rate, gap)
        rate = proposal if proposal is not None and low < proposal < high else (low + high) / 2
        guess = values
    raise SpecError(
        "market_clearing",
        "model.grid",
        "No interest rate cleared the asset market at the requested precision.",
    )


def compile_problem(m: Economy) -> dict:
    paper = "Aiyagari (1994), QJE 109, "
    method = "EconSpec two-state Markov approximation, CRRA coefficient 2, linear interpolation"
    rows = (
        ("budget", "c + a' = w*z + (1+r)*a", paper + "p. 665, (1b)"),
        (
            "floor",
            "-b <= a' <= asset_max, c > 0",
            paper + "pp. 665–666, (1b)–(2), upper truncation for computation",
        ),
        (
            "bellman",
            "V(z,a) = max[-1/c + beta*sum(P[z,y]*V_interp(y,a'),y)]",
            paper + "p. 666, (5) with Markov income, " + method,
        ),
        ("stationary", "mu[y,j] = sum(mu[z,i]*P[z,y]*weight(j,a'(z,i)),z,i)", method),
        ("mass", "sum(mu)=1, mu>=0", method),
        (
            "labor",
            "L=sum(mu[z,i]*z,z,i)",
            paper + "p. 670, effective labor with unnormalized efficiency",
        ),
        ("capital", "K=sum(mu[z,i]*a[i],z,i)", paper + "pp. 668–670, (8) and capital clearing"),
        ("production", "Y=A*K^alpha*L^(1-alpha)", paper + "p. 675, section IV"),
        ("rental", "(r+delta)*K=alpha*Y", paper + "p. 670, competitive capital demand"),
        ("wage", "w*L=(1-alpha)*Y", paper + "p. 670, competitive labor demand"),
        (
            "goods",
            "sum(mu[z,i]*c[z,i],z,i) + delta*K = Y",
            "EconSpec independent stationary resources check",
        ),
    )
    return {
        "kind": KIND,
        "model": m.to_dict(),
        "equations": [{"id": k, "expression": expr, "source": ref} for k, expr, ref in rows],
        "cases": dict(_CASES),
        "states_per_case": 2 * (m.intervals + 1),
        "scope": (
            "Two idiosyncratic efficiency levels, one risk-free asset, stationary factor prices, "
            "two borrowing limits. No transition path or uniqueness claim."
        ),
    }


def _regime(m, limit):
    grid = _grid(m, limit)
    r, k, w, assets, values, mass, saving, consumption = _clear(m, grid)
    marginal = [mass[j] + mass[j + 1] for j in range(0, len(mass), 2)]

    def quantile(level):
        cumulative = 0.0
        for a, p in zip(grid, marginal, strict=True):
            cumulative += p
            if cumulative >= level:
                return a
        raise SpecError(
            "distribution_mass", "candidate.distribution", "Stationary mass is incomplete."
        )

    return {
        "asset_floor": grid[0],
        "grid": grid,
        "interest": r,
        "capital": k,
        "wage": w,
        "output": (r + m.depreciation) * k + w * m.labor,
        "assets": assets,
        "consumption": math.fsum(p * c for p, c in zip(mass, consumption, strict=True)),
        "savings": [saving[::2], saving[1::2]],
        "values": [values[::2], values[1::2]],
        "household_consumption": [consumption[::2], consumption[1::2]],
        "distribution": [mass[::2], mass[1::2]],
        "debt_share": math.fsum(p for a, p in zip(grid, marginal, strict=True) if a < 0),
        "at_floor": marginal[0],
        **{key: quantile(int(key[1:]) / 100) for key in _QUANTILES},
    }


def _range_error():
    return SpecError(
        "numeric_range",
        "model",
        "Check scaling, positive consumption, probabilities and distance from the parameter boundaries.",
    )


def solve(m: Economy) -> dict:
    try:
        candidate = {name: _regime(m, getattr(m, key)) for name, key in _CASES.items()}
        candidate["comparison"] = {
            "delta_" + k: candidate["policy"][k] - candidate["baseline"][k] for k in _METRICS
        }
        checks = verify(m, candidate)
    except SpecError:
        raise
    except (ValueError, ArithmeticError) as exc:
        raise _range_error() from exc
    if not checks["valid"]:
        raise SpecError(
            "verification_failed",
            "candidate",
            "The stationary solution failed its independent audit. Check units and refine the grid.",
        )
    return {
        "status": "verified",
        "converged": True,
        "method": "Howard policy iteration, sparse state elimination and safeguarded secant search",
        "candidate": candidate,
        "checks": checks,
    }


def _vector(values, n, path):
    if not isinstance(values, list) or len(values) != n:
        raise SpecError("invalid_length", path, f"Expected {n} entries.")
    return [number(v, f"{path}[{j}]") for j, v in enumerate(values)]


def _matrix(rows, n, path):
    if not isinstance(rows, list) or len(rows) != 2:
        raise SpecError("invalid_length", path, "Expected two rows, low then high income.")
    return [_vector(v, n, f"{path}[{z}]") for z, v in enumerate(rows)]


def _audit_regime(m, name, case):
    base = "candidate." + name
    fields(case, base, ("asset_floor", "grid", *_VECTORS, *_METRICS))
    grid = _grid(m, getattr(m, _CASES[name]))
    n = len(grid)
    if (
        _vector(case["grid"], n, base + ".grid") != grid
        or number(case["asset_floor"], base + ".asset_floor") != grid[0]
    ):
        raise SpecError(
            "invalid_grid", base + ".grid", "Expected the model's grid and borrowing floor."
        )
    data = {k: number(case[k], base + "." + k) for k in _METRICS}
    saving, consumption, values, mass = (_matrix(case[k], n, base + "." + k) for k in _VECTORS)
    r, k, w, y = data["interest"], data["capital"], data["wage"], data["output"]
    if min(w, k, y) <= 0 or not -m.depreciation < r < 1 / m.beta - 1:
        raise SpecError(
            "invalid_prices",
            base,
            "Use positive wage, capital and output with -delta < r < 1/beta-1.",
        )
    for z in (0, 1):
        for j in range(n):
            if not grid[0] <= saving[z][j] <= grid[-1]:
                raise SpecError(
                    "infeasible_saving",
                    f"{base}.savings[{z}][{j}]",
                    "Use feasible next-period assets.",
                )
            if consumption[z][j] <= 0 or saving[z][j] >= (1 + r) * grid[j] + w * m.efficiency[z]:
                raise SpecError(
                    "invalid_consumption",
                    f"{base}.household_consumption[{z}][{j}]",
                    "Leave strictly positive consumption.",
                )
            if not 0 <= mass[z][j] <= 1:
                raise SpecError(
                    "invalid_mass",
                    f"{base}.distribution[{z}][{j}]",
                    "Use a nonnegative probability no larger than one.",
                )
    errors = {}

    def check(key, gap):
        if not math.isfinite(gap):
            raise _range_error()
        errors[key] = max(errors.get(key, 0.0), abs(gap))

    tomorrow = [[0.0] * n, [0.0] * n]
    euler = []
    for z, probs in enumerate(m.transition):
        ev = [probs[0] * low + probs[1] * high for low, high in zip(*values, strict=True)]
        slopes = [m.beta * (ev[j + 1] - ev[j]) / (grid[j + 1] - grid[j]) for j in range(n - 1)]
        # On each feasible segment independently locate the global maximum
        # of the strictly concave one-period return plus its linear continuation.
        for j, a in enumerate(grid):
            cash = (1 + r) * a + w * m.efficiency[z]
            target = saving[z][j]
            c = consumption[z][j]
            check("budget", c + target - cash)
            best = -math.inf
            for h, slope in enumerate(slopes):
                left = grid[h]
                if left >= cash:
                    break
                trial = (
                    left if slope <= 0 else min(grid[h + 1], max(left, cash - math.sqrt(1 / slope)))
                )
                value = -1 / (cash - trial) + m.beta * ev[h] + slope * (trial - left)
                best = max(best, value)
            h = min(n - 2, bisect_right(grid, target) - 1)
            frac = (target - grid[h]) / (grid[h + 1] - grid[h])
            chosen = -1 / (cash - target) + m.beta * ((1 - frac) * ev[h] + frac * ev[h + 1])
            check("bellman", values[z][j] - best)
            check("policy_value", values[z][j] - chosen)
            check("profitable_deviation", max(0.0, best - chosen))
            # Check the left and right derivatives separately at kinks.
            left_slope = h - 1 if target == grid[h] else h
            if target > grid[0]:
                check("marginal_left", min(0.0, slopes[left_slope] * c * c - 1))
            if target < grid[-1]:
                check("marginal_right", max(0.0, slopes[h] * c * c - 1))
            # Push forward once without the solver's transition matrix.
            marginal = 0.0
            for next_z, prob in enumerate(probs):
                for dest, weight in ((h, 1 - frac), (h + 1, frac)):
                    tomorrow[next_z][dest] += mass[z][j] * prob * weight
                    future = consumption[next_z][dest]
                    marginal += prob * weight / (future * future)
            # Diagnostic for the continuous problem, not an exact condition
            # of the piecewise-linear continuation-value approximation.
            gap = m.beta * (1 + r) * c * c * marginal - 1
            if not math.isfinite(gap):
                raise _range_error()
            euler.append((mass[z][j], max(0.0, gap) if target == grid[0] else abs(gap)))
    income_mass = list(map(math.fsum, mass))
    labor = math.fsum(p * z for p, z in zip(income_mass, m.efficiency, strict=True))
    marginals = [low + high for low, high in zip(*mass, strict=True)]
    check("mass", math.fsum(marginals) - 1)
    check("labor", labor - m.labor)
    check(
        "stationarity",
        math.fsum(abs(mass[z][j] - tomorrow[z][j]) for z in (0, 1) for j in range(n)),
    )
    assets = math.fsum(p * a for p, a in zip(marginals, grid, strict=True))
    check("assets", assets - data["assets"])
    check("capital_market", assets - k)
    check(
        "net_saving",
        math.fsum(mass[z][j] * saving[z][j] for z in (0, 1) for j in range(n)) - assets,
    )
    check("production", y - m.productivity * _power(k, m.alpha) * _power(labor, 1 - m.alpha))
    check("rental", (r + m.depreciation) * k - m.alpha * y)
    check("wage", w * labor - (1 - m.alpha) * y)
    check("profits", y - w * labor - (r + m.depreciation) * k)
    total = math.fsum(mass[z][j] * consumption[z][j] for z in (0, 1) for j in range(n))
    check("consumption", total - data["consumption"])
    check("goods", y - total - m.depreciation * k)
    check("at_floor", marginals[0] - data["at_floor"])
    check(
        "debt_share",
        math.fsum(p for a, p in zip(grid, marginals, strict=True) if a < 0) - data["debt_share"],
    )
    for key in _QUANTILES:
        q = data[key]
        level = int(key[1:]) / 100
        if q not in grid:
            check(key, 1.0)
            continue
        i = grid.index(q)
        check(
            key, 0.0 if math.fsum(marginals[:i]) < level <= math.fsum(marginals[: i + 1]) else 1.0
        )
    residual = max(errors.values())
    return data, {
        "valid": residual <= TOL,
        "residual": residual,
        "residuals": errors,
        "approximation": {
            "max_euler_error": max(g for _, g in euler),
            "mean_euler_error": math.fsum(p * g for p, g in euler),
            "top_mass": marginals[-1],
            "grid_warning": (
                "Positive mass at the artificial asset ceiling. Increase asset_max and refine."
                if marginals[-1] > TOL
                else None
            ),
            "bellman_error_bound_on_grid": errors["bellman"] / (1 - m.beta),
        },
    }


def verify(m: Economy, candidate: dict) -> dict:
    """Audit both stationary equilibria independently of the price and policy solvers."""
    fields(candidate, "candidate", (*_CASES, "comparison"))
    deltas = fields(
        candidate["comparison"], "candidate.comparison", tuple("delta_" + k for k in _METRICS)
    )
    try:
        baseline, base = _audit_regime(m, "baseline", candidate["baseline"])
        policy, alt = _audit_regime(m, "policy", candidate["policy"])
        errors = {
            "delta_" + k: number(deltas["delta_" + k], "candidate.comparison.delta_" + k)
            - (policy[k] - baseline[k])
            for k in _METRICS
        }
        peak = max(base["residual"], alt["residual"], *map(abs, errors.values()))
    except SpecError:
        raise
    except (ValueError, ArithmeticError) as exc:
        raise _range_error() from exc
    return {
        "valid": peak <= TOL,
        "residual": peak,
        "tolerance": TOL,
        "baseline": base,
        "policy": alt,
        "comparison": errors,
        "scope": (
            "Finite asset grid with piecewise linear continuation. "
            "Continuous Euler errors are diagnostics, not verification of a continuum solution."
        ),
    }
