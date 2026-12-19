"""Two-country Heckscher–Ohlin trade with identical Cobb–Douglas technologies.

Separate the common goods price ratio from domestic factor prices. The latter
may differ under specialization. Audit the original economy independently of
the cone calculation, including potential entry into an inactive industry.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from decimal import Decimal, localcontext
from fractions import Fraction

from .data_compute import number
from .model import NAME_PATTERN, NUMBER_PATTERN, SpecError, fields, identifier, rational

KIND = "trade.heckscher_ohlin"
TOL = 1e-10
_GOOD = ("capital_share", "productivity", "demand_share")
_COUNTRY = ("labor", "capital")
_INCOME = ("wage", "rental", "income", "price_index", "real_income", "W")
_SECTOR = ("unit_cost", "output", "labor", "capital", "consumption", "net_exports")
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_ID = {"type": "string", "pattern": NAME_PATTERN}


def _object(props, required=None):
    return {
        "type": "object",
        "properties": props,
        "required": list(props if required is None else required),
        "additionalProperties": False,
    }


def _pair(keys):
    return {
        "type": "array",
        "minItems": 2,
        "maxItems": 2,
        "items": _object({"id": _ID, **dict.fromkeys(keys, _NUMBER)}),
    }


def _map(schema):
    return {
        "type": "object",
        "propertyNames": _ID,
        "minProperties": 2,
        "maxProperties": 2,
        "additionalProperties": schema,
    }


MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "numeraire": _ID,
        "goods": _pair(_GOOD),
        "countries": _pair(_COUNTRY),
        "source": {"type": "string", "minLength": 1, "maxLength": 500},
    },
    ("kind", "numeraire", "goods", "countries"),
)
CANDIDATE_SCHEMA = _object(
    {
        "prices": _map(_NUMBER),
        "countries": _map(
            _object(
                {
                    **dict.fromkeys(_INCOME, _NUMBER),
                    "goods": _map(_object(dict.fromkeys(_SECTOR, _NUMBER))),
                }
            )
        ),
    }
)


@dataclass(frozen=True, slots=True)
class Good:
    id: str
    capital_share: Fraction
    productivity: Fraction
    demand_share: Fraction


@dataclass(frozen=True, slots=True)
class Country:
    id: str
    labor: Fraction
    capital: Fraction

    @property
    def ratio(self):
        return self.capital / self.labor


@dataclass(frozen=True, slots=True)
class Economy:
    goods: tuple[Good, Good]
    countries: tuple[Country, Country]
    numeraire: str
    source: str = ""

    @property
    def intensity(self):
        return sum(g.capital_share * g.demand_share for g in self.goods)

    def to_dict(self):
        def row(obj, keys):
            return {"id": obj.id, **{k: str(getattr(obj, k)) for k in keys}}

        return {
            "kind": KIND,
            "numeraire": self.numeraire,
            "goods": [row(g, _GOOD) for g in self.goods],
            "countries": [row(c, _COUNTRY) for c in self.countries],
            **({"source": self.source} if self.source else {}),
        }


def _parse_pair(items, path, cls, keys):
    if not isinstance(items, list) or len(items) != 2:
        raise SpecError("invalid_count", path, "Supply exactly two entries.")
    result = []
    for i, raw in enumerate(items):
        at = f"{path}[{i}]"
        fields(raw, at, ("id", *keys))
        name = identifier(raw["id"], at + ".id")
        if result and result[0].id == name:
            raise SpecError("duplicate_id", at + ".id", "Use distinct IDs within each list.")
        vals = {}
        for k in keys:
            q = rational(raw[k], at + "." + k)
            if k.endswith("_share") and not 0 < q < 1:
                raise SpecError("invalid_share", at + "." + k, "Use a share in (0,1).")
            if q <= 0:
                raise SpecError("invalid_parameter", at + "." + k, "Use a positive quantity.")
            vals[k] = q
        result.append(cls(name, **vals))
    return tuple(result)


def parse(spec: dict) -> Economy:
    fields(spec, "model", ("kind", "numeraire", "goods", "countries"), ("source",))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    goods = _parse_pair(spec["goods"], "model.goods", Good, _GOOD)
    countries = _parse_pair(spec["countries"], "model.countries", Country, _COUNTRY)
    if sum(g.demand_share for g in goods) != 1:
        raise SpecError("share_sum", "model.goods", "Demand shares must sum exactly to one.")
    unit = identifier(spec["numeraire"], "model.numeraire")
    if unit not in {g.id for g in goods}:
        raise SpecError("unknown_numeraire", "model.numeraire", "Select one of the two goods.")
    source = spec.get("source", "")
    if "source" in spec and (
        not isinstance(source, str) or not source.strip() or len(source) > 500
    ):
        raise SpecError("invalid_source", "model.source", "Supply 1–500 characters.")
    return Economy(goods, countries, unit, source)


def compile_problem(m: Economy) -> dict:
    """Report a square complementarity system and every redundant audit equation."""
    equations, variables, parameters = [], {}, {}

    def add(key, expr, refs, source, active=True):
        equations.append(
            {
                "id": key,
                "expression": expr,
                "variables": refs,
                "source": source,
                "used_for_closure": active,
            }
        )

    for g in m.goods:
        variables[f"price.{g.id}"] = "positive"
        for k in _GOOD:
            parameters[f"{k}.{g.id}"] = str(getattr(g, k))
    unit = f"price.{m.numeraire}"
    add("normalization", f"{unit} = 1", [unit], "model.numeraire")
    for i, c in enumerate(m.countries):
        cid = c.id
        base = f"model.countries[{i}]"
        for k in _COUNTRY:
            parameters[f"endowment.{k}.{cid}"] = str(getattr(c, k))
        w, r, y, P, U, W = names = [f"{k}.{cid}" for k in _INCOME]
        variables.update(dict.fromkeys(names, "positive"))
        variables[W] = "real"
        spending, price_terms, utility, balances = [], [], [], []
        for j, g in enumerate(m.goods):
            gid, suffix = g.id, f"{cid}.{g.id}"
            source = f"model.goods[{j}]"
            a, A, b = (f"{k}.{gid}" for k in _GOOD)
            p = f"price.{gid}"
            cost, x, l, k, d, nx = names = [f"{key}.{suffix}" for key in _SECTOR]
            variables.update(dict.fromkeys(names, "nonnegative"))
            variables[cost] = variables[d] = "positive"
            variables[nx] = "real"
            add(f"cost.{suffix}", f"{cost} = {r}^{a} * {w}^(1-{a}) / {A}", [cost, r, w], source)
            add(f"activity.{suffix}", f"0 <= {x} ⟂ {cost} - {p} >= 0", [x, cost, p], source)
            add(f"capital_demand.{suffix}", f"{r}*{k} = {a}*{p}*{x}", [r, k, p, x], source)
            add(f"labor_demand.{suffix}", f"{w}*{l} = (1-{a})*{p}*{x}", [w, l, p, x], source)
            add(f"demand.{suffix}", f"{p}*{d} = {b}*{y}", [p, d, y], source)
            add(f"exports.{suffix}", f"{nx} = {x} - {d}", [nx, x, d], base)
            add(
                f"technology.{suffix}",
                f"{x} = {A}*({k}/{a})^{a}*({l}/(1-{a}))^(1-{a})",
                [x, k, l],
                source,
                False,
            )
            add(f"profit.{suffix}", f"{p}*{x} = {r}*{k}+{w}*{l}", [p, x, r, k, w, l], source, False)
            add(f"no_entry.{suffix}", f"{p} <= {cost}", [p, cost], source, False)
            spending.append((f"{p}*{d}", p, d))
            price_terms.append((f"({p}/{b})^{b}", p))
            utility.append((f"{d}^{b}", d))
            balances.append((f"{p}*{nx}", p, nx))
        for k in _COUNTRY:
            used = [f"{k}.{cid}.{g.id}" for g in m.goods]
            add(f"{k}_market.{cid}", f"{' + '.join(used)} = endowment.{k}.{cid}", used, base)
        add(
            f"income.{cid}",
            f"{y} = {w}*endowment.labor.{cid}+{r}*endowment.capital.{cid}",
            [y, w, r],
            base,
        )
        add(
            f"price_index.{cid}",
            f"{P} = " + " * ".join(t[0] for t in price_terms),
            [P] + [t[1] for t in price_terms],
            "model.goods",
        )
        add(f"real_income.{cid}", f"{U}*{P} = {y}", [U, P, y], base)
        add(f"welfare.{cid}", f"{W} = log({U})", [W, U], base)
        add(
            f"utility.{cid}",
            f"{U} = " + " * ".join(t[0] for t in utility),
            [U] + [t[1] for t in utility],
            "model.goods",
            False,
        )
        add(
            f"budget.{cid}",
            " + ".join(t[0] for t in spending) + f" = {y}",
            [y] + [v for t in spending for v in t[1:]],
            base,
            False,
        )
        add(
            f"trade_balance.{cid}",
            " + ".join(t[0] for t in balances) + " = 0",
            [v for t in balances for v in t[1:]],
            base,
            False,
        )
    for g in m.goods:
        xs, ds, trade = (
            [f"{key}.{c.id}.{g.id}" for c in m.countries]
            for key in ("output", "consumption", "net_exports")
        )
        add(
            f"world_market.{g.id}",
            " + ".join(xs) + " = " + " + ".join(ds),
            xs + ds,
            "Trade without shipping losses",
            g.id != m.numeraire,
        )
        add(
            f"world_exports.{g.id}", " + ".join(trade) + " = 0", trade, "Bilateral net trade", False
        )
    distinct = m.goods[0].capital_share != m.goods[1].capital_share
    return {
        "kind": KIND,
        "model": m.to_dict(),
        "source": m.source or "EconSpec two-country Cobb–Douglas benchmark, docs/heckscher.md",
        "numeraire": m.numeraire,
        "assumptions": [
            "Common constant-returns technology for each good, perfect competition, no trade costs.",
            "Labor and capital move across industries only within their own country.",
            "One household per country owns its factors. Common Cobb–Douglas expenditure shares.",
            "No transfers, borrowing, trade taxes or remittances.",
        ],
        "parameters": parameters,
        "variables": variables,
        "equations": equations,
        "reduced_system": {
            "unknown": "rho, the rental/wage ratio at which both goods break even",
            "condition": "World supply of the more capital-intensive good equals demand.",
            "domestic_ratio": "Clamp rho to the two sector cost shares in odds form divided by K/L.",
            "equal_intensity": "Relative price equals inverse productivity ratio. Select no trade.",
        },
        "diagnostics": {
            "unknowns": len(variables),
            "active_equations": sum(row["used_for_closure"] for row in equations),
            "dropped_market": m.numeraire,
            "trade_pattern": "determinate" if distinct else "indeterminate",
        },
    }


def _range_error():
    return SpecError(
        "numeric_range", "model", "Cannot resolve prices and quantities at these scales."
    )


def _verify(m: Economy, candidate: dict, *, closed: bool) -> dict:
    """Audit prices, technology and actual quantities, without using the cone solver."""
    keys = ("countries",) if closed else ("prices", "countries")
    fields(candidate, "candidate", keys)
    goods = tuple(g.id for g in m.goods)
    raw = fields(candidate["countries"], "candidate.countries", tuple(c.id for c in m.countries))
    residuals, world = {}, {k: [] for k in goods}

    def check(key, lhs, rhs, *, positive_part=False, floor=0.0):
        if not math.isfinite(lhs) or not math.isfinite(rhs):
            raise _range_error()
        scale = max(abs(lhs), abs(rhs), floor)
        gap = lhs / scale - rhs / scale if scale else 0.0
        residuals[key] = max(gap, 0.0) if positive_part else gap

    def read(data, key, path):
        value = number(data[key], f"{path}.{key}")
        if key in ("output", "labor", "capital"):
            if value < 0:
                raise SpecError("invalid_candidate", f"{path}.{key}", "Use a nonnegative quantity.")
        elif key not in ("W", "net_exports") and value <= 0:
            raise SpecError("invalid_candidate", f"{path}.{key}", "Use a positive quantity.")
        return value

    def prices(data, path, suffix=""):
        fields(data, path, goods)
        p = {}
        for key in goods:
            p[key] = number(data[key], f"{path}.{key}")
            if p[key] <= 0:
                raise SpecError("invalid_candidate", f"{path}.{key}", "Use a positive price.")
        check("normalization" + suffix, p[m.numeraire], 1.0)
        return p

    if not closed:
        p = prices(candidate["prices"], "candidate.prices")
    for c in m.countries:
        cid = c.id
        path = f"candidate.countries.{cid}"
        required = (*_INCOME, "goods", "prices") if closed else (*_INCOME, "goods")
        row = fields(raw[cid], path, required)
        if closed:
            p = prices(row["prices"], path + ".prices", "." + cid)
        w, r, y, P, U, W = (read(row, k, path) for k in _INCOME)
        items = fields(row["goods"], path + ".goods", goods)
        uses, payments, exports = [], [], []
        index = utility = 1.0
        for g in m.goods:
            gid = g.id
            suffix = f"{cid}.{gid}"
            at = f"{path}.goods.{gid}"
            item = fields(items[gid], at, _SECTOR)
            cost, x, labor, capital, d, nx = (read(item, k, at) for k in _SECTOR)
            a = float(g.capital_share)
            h = float(1 - g.capital_share)
            b = float(g.demand_share)
            A = float(g.productivity)
            price = p[gid]
            check(f"cost.{suffix}", cost, r**a * w**h / A)
            check(f"activity.{suffix}", price, cost, positive_part=x == 0)
            check(f"no_entry.{suffix}", price, cost, positive_part=True)
            check(f"capital_demand.{suffix}", r * capital, a * price * x)
            check(f"labor_demand.{suffix}", w * labor, h * price * x)
            check(f"technology.{suffix}", x, A * (capital / a) ** a * (labor / h) ** h)
            check(f"profit.{suffix}", price * x, r * capital + w * labor)
            check(f"demand.{suffix}", price * d, b * y)
            # Value the net flow against gross output and consumption to allow
            # very small exports when two endowment ratios nearly coincide.
            check(f"exports.{suffix}", nx, x - d, floor=max(x, d))
            if closed:
                check(f"autarky.{suffix}", nx, 0.0)
            uses.append((labor, capital))
            index *= (price / b) ** b
            utility *= d**b
            payments.append(price * d)
            exports.append(price * nx)
            world[gid].append((x, d, nx))
        check(f"labor_market.{cid}", sum(v[0] for v in uses), float(c.labor))
        check(f"capital_market.{cid}", sum(v[1] for v in uses), float(c.capital))
        check(f"income.{cid}", y, w * float(c.labor) + r * float(c.capital))
        check(f"price_index.{cid}", P, index)
        check(f"budget.{cid}", sum(payments), y)
        check(f"trade_balance.{cid}", exports[0], -exports[1])
        check(f"real_income.{cid}", U * P, y)
        check(f"utility.{cid}", U, utility)
        check(f"welfare.{cid}", W, math.log(U), floor=1.0)
    if not closed:
        for gid, (first, second) in world.items():
            check(f"world_market.{gid}", first[0] + second[0], first[1] + second[1])
            check(f"world_exports.{gid}", first[2], -second[2])
    residual = max(map(abs, residuals.values()))
    return {
        "valid": residual <= TOL,
        "residual": residual,
        "tolerance": TOL,
        "residuals": residuals,
    }


def verify(m: Economy, candidate: dict) -> dict:
    """Independently verify the free-trade equilibrium, including inactive industries."""
    try:
        return _verify(m, candidate, closed=False)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def _dec(q):
    return Decimal(q.numerator) / Decimal(q.denominator)


def _odds(q):
    return q / (1 - q)


def _finite(q):
    result = float(q)
    if not math.isfinite(result) or (q and not result):
        raise _range_error()
    return result


def _capacity(c, alpha):
    return _dec(c.capital / alpha) ** _dec(alpha) * _dec(c.labor / (1 - alpha)) ** _dec(1 - alpha)


def _world_ratio(m: Economy, low: Good, high: Good):
    """Find the supporting common price parameter, even if neither country diversifies."""
    if low.capital_share == high.capital_share:
        return None, "equal_intensity"
    a, b = low.capital_share, high.capital_share
    bounds = [(_odds(a) / c.ratio, _odds(b) / c.ratio) for c in m.countries]
    L, K = sum(c.labor for c in m.countries), sum(c.capital for c in m.countries)
    pooled = _odds(m.intensity) * L / K
    # Exact rational comparisons include each edge of the diversification cone.
    if all(lo <= pooled <= hi for lo, hi in bounds):
        return _dec(pooled), "integrated_endowments"

    beta = high.demand_share
    d = _dec(b - a)
    mean = m.intensity
    parts = []
    for c, (lo, hi) in zip(m.countries, bounds, strict=True):
        parts.append(
            (
                _dec(lo),
                _dec(hi),
                -_dec(beta) * _capacity(c, a),
                _dec(1 - beta) * _capacity(c, b),
                _dec((1 - mean) * c.capital / (b - a)),
                _dec(mean * c.labor / (b - a)),
            )
        )

    def excess(rho):
        # Value excess supply of H divided by the common wage and rho^a.
        # Each summand is continuous and increasing except for a flat L-only segment.
        terms = []
        for lo, hi, labor_only, capital_only, slope, intercept in parts:
            if rho <= lo:
                term = labor_only
            elif rho >= hi:
                term = capital_only * rho**d
            else:
                term = (slope * rho - intercept) / rho ** _dec(a)
            terms.append(term)
        scale = max(map(abs, terms))
        return sum(terms) / scale if scale else Decimal(0)

    start, end = sorted(_odds(mean) / c.ratio for c in m.countries)
    cuts = sorted({start, end} | {v for pair in bounds for v in pair if start < v < end})
    left = _dec(start)
    epsilon = Decimal("1e-70")
    for knot in cuts[1:]:
        right = _dec(knot)
        gap = excess(right)
        # The upper autarky endpoint has strictly positive excess when
        # abundance differs. The endpoint is not itself an interior root.
        if knot == end:
            break
        if abs(gap) < epsilon:
            return right, "specialization_boundary"
        if gap > 0:
            break
        left = right
    if left == right:
        raise _range_error()
    for _ in range(420):
        mid = (left + right) / 2
        if mid == left or mid == right:
            break
        gap = excess(mid)
        if abs(gap) < epsilon:
            return mid, "specialization_bisection"
        if gap > 0:
            right = mid
        else:
            left = mid
    raise _range_error()


def _prices(m: Economy, rho):
    unit = next(g for g in m.goods if g.id == m.numeraire)
    return {
        g.id: _dec(unit.productivity / g.productivity)
        * rho ** _dec(g.capital_share - unit.capital_share)
        for g in m.goods
    }


def _country(m, c, prices, rho, low, high, *, closed=False):
    a, b = low.capital_share, high.capital_share
    left, right = _dec(_odds(a) / c.ratio), _dec(_odds(b) / c.ratio)
    no_trade = closed or a == b or m.countries[0].ratio == m.countries[1].ratio
    if no_trade:
        local = _dec(_odds(m.intensity) / c.ratio)
        share = _dec(high.demand_share)
        mode = "equal_intensity" if a == b else "diversified"
    elif rho <= left:
        local, share = left, Decimal(0)
        mode = "boundary" if rho == left else "specialized"
    elif rho >= right:
        local, share = right, Decimal(1)
        mode = "boundary" if rho == right else "specialized"
    else:
        local = rho
        k = local * _dec(c.ratio)
        share = (k / (1 + k) - _dec(a)) / _dec(b - a)
        mode = "diversified"
    active = high if share == 1 else low
    wage = prices[active.id] * _dec(active.productivity) / local ** _dec(active.capital_share)
    rent = wage * local
    income = wage * _dec(c.labor) + rent * _dec(c.capital)
    goods = {}
    index = Decimal(1)
    for g in m.goods:
        p = prices[g.id]
        beta = _dec(g.demand_share)
        produced = beta if no_trade else share if g == high else 1 - share
        sales = produced * income
        index *= (p / beta) ** beta
        goods[g.id] = {
            "unit_cost": wage * local ** _dec(g.capital_share) / _dec(g.productivity),
            "output": sales / p,
            "labor": _dec(1 - g.capital_share) * sales / wage,
            "capital": _dec(g.capital_share) * sales / rent,
            "consumption": beta * income / p,
            "net_exports": (produced - beta) * income / p,
        }
    real_income = income / index
    row = {
        "wage": wage,
        "rental": rent,
        "income": income,
        "price_index": index,
        "real_income": real_income,
        "W": real_income.ln(),
        "goods": goods,
    }
    return row, mode


def _public(row):
    if isinstance(row, dict):
        return {k: _public(v) for k, v in row.items()}
    return _finite(row)


def _proposition(m, candidate, modes):
    low, high = sorted(m.goods, key=lambda g: g.capital_share)
    scarce, abundant = sorted(m.countries, key=lambda c: c.ratio)
    tie_g = low.capital_share == high.capital_share
    tie_c = scarce.ratio == abundant.ratio
    rows = candidate["countries"]
    exporter = None
    if not tie_g:
        exporter = next(
            (cid for cid, z in rows.items() if z["goods"][high.id]["net_exports"] > 0), None
        )
    if tie_g:
        status, holds = "equal_intensity", None
    elif tie_c:
        status, holds = "equal_abundance", None
    else:
        holds = exporter == abundant.id
        status = "confirmed" if holds else "unresolved"
    return {
        "status": status,
        "holds": holds,
        "capital_intensive_good": None if tie_g else high.id,
        "capital_abundant_country": None if tie_c else abundant.id,
        "predicted_exporter": None if tie_g or tie_c else abundant.id,
        "observed_exporter": exporter,
        "capital_labor": {c.id: float(c.ratio) for c in m.countries},
        "factor_price_equalization": (tie_g and tie_c)
        or all(mode in ("diversified", "boundary") for mode in modes.values()),
        "scope": "Identical technologies and expenditure shares, positive endowments, free goods trade, nationally immobile factors.",
    }


def _scenario(m):
    low, high = sorted(m.goods, key=lambda g: g.capital_share)
    rho, method = _world_ratio(m, low, high)
    prices = _prices(m, rho if rho is not None else Decimal(1))
    row, isolated, modes, comparison = {}, {}, {}, {}
    for c in m.countries:
        own = _dec(_odds(m.intensity) / c.ratio)
        local_prices = _prices(m, own)
        before, _ = _country(m, c, local_prices, own, low, high, closed=True)
        after, mode = _country(m, c, prices, rho, low, high)
        isolated[c.id] = {"prices": local_prices, **before}
        row[c.id] = after
        modes[c.id] = mode
        comparison[c.id] = {
            "delta_W": after["W"] - before["W"],
            "delta_real_income": after["real_income"] - before["real_income"],
            "real_gain_percent": 100 * (after["real_income"] / before["real_income"] - 1),
            "delta_consumption": {
                g.id: after["goods"][g.id]["consumption"] - before["goods"][g.id]["consumption"]
                for g in m.goods
            },
        }
    candidate = _public({"prices": prices, "countries": row})
    checks = verify(m, candidate)
    baseline = _public({"countries": isolated})
    audit = _verify(m, baseline, closed=True)
    if not checks["valid"] or not audit["valid"]:
        raise _range_error()
    return {
        "status": "equilibrium",
        "solver": {
            "method": method,
            "production": modes,
            "trade_pattern": "indeterminate" if rho is None else "determinate",
            "selection": "no_trade" if rho is None else None,
        },
        "candidate": candidate,
        "checks": checks,
        "autarky": {"candidate": baseline, "checks": audit},
        "comparison": {"countries": _public(comparison)},
        "proposition": _proposition(m, candidate, modes),
    }


def _experiments(m: Economy):
    x, y = m.goods
    a, b = m.countries
    total = a.capital + b.capital
    # Exchange the K/L ratios, then rescale them together to preserve world K.
    scale = total / (a.labor * b.ratio + b.labor * a.ratio)
    rev = a.labor * b.ratio * scale
    mean = total / (a.labor + b.labor)
    return {
        "reverse_intensity": replace(
            m,
            goods=(
                replace(x, capital_share=y.capital_share),
                replace(y, capital_share=x.capital_share),
            ),
        ),
        "reverse_abundance": replace(
            m,
            countries=(
                replace(a, capital=rev),
                replace(b, capital=total - rev),
            ),
        ),
        "equal_abundance": replace(
            m,
            countries=(
                replace(a, capital=a.labor * mean),
                replace(b, capital=b.labor * mean),
            ),
        ),
    }


def solve(m: Economy) -> dict:
    """Compare autarky with trade, then perturb factor intensity and abundance separately."""
    try:
        with localcontext(prec=100):
            main = _scenario(m)
            experiments = {}
            for key, changed in _experiments(m).items():
                case = _scenario(changed)
                experiments[key] = {
                    "capital": {c.id: str(c.capital) for c in changed.countries},
                    "capital_share": {g.id: str(g.capital_share) for g in changed.goods},
                    **{k: case[k] for k in ("candidate", "checks", "solver", "proposition")},
                }
            return {**main, "counterfactuals": experiments}
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc
