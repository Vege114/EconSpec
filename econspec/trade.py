"""A two-country compute trade and nonrival data licensing economy.

An original EconSpec scenario, not a replication. Only physical compute
is shipped. Cross-border licence fees enter current accounts in proportion
to ownership. Solve for one relative wage, then audit the primitive economy.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, replace
from fractions import Fraction
from sys import float_info

from . import data_compute as dc
from .model import NAME_PATTERN, NUMBER_PATTERN, SpecError, fields, identifier, rational
from .static_compile import _structural_rank

KIND = "trade.compute_data"
REFERENCES = ("open", "restricted", "duty_free")
BRANCHES = ("closed", "unused", "interior", "capped")
_DOMAINS = {
    "positive": ("labor", "compute_productivity", "service_productivity", "data"),
    "open_unit": ("compute_share", "home_weight"),
    "at_least_one": ("substitution", "iceberg"),
    "unit": ("data_elasticity", "inbound_access", "origin_ownership"),
    "nonnegative": ("outbound_privacy", "tariff"),
    "below_one": ("royalty",),
}
PARAMETERS = tuple(key for keys in _DOMAINS.values() for key in keys)
_POSITIVE = (
    "wage",
    "income",
    "service_price",
    "compute_price",
    "import_price",
    "compute_index",
    "service_labor",
    "compute_labor",
    "compute_output",
    "domestic_compute",
    "imported_compute",
    "exported_compute",
    "compute_bundle",
    "service_output",
    "consumption",
    "per_capita",
    "data_available",
    "import_value",
    "export_value",
    "external_payments",
    "external_receipts",
)
_NONNEGATIVE = (
    "access",
    "access_shadow",
    "data_read",
    "shipping_loss",
    "tariff_revenue",
    "rebate",
    "royalty_paid",
    "royalty_retained",
    "royalty_inflow",
    "royalty_outflow",
    "privacy",
)
_NUMERIC = (*_POSITIVE, *_NONNEGATIVE, "W")
CANDIDATE_FIELDS = (*_NUMERIC, "license_branch")
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_SOURCE = {"type": "string", "minLength": 1, "maxLength": 500}
_ID = {"type": "string", "pattern": NAME_PATTERN}


def _object(properties, required):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "numeraire": _ID,
        "source": _SOURCE,
        "countries": {
            "type": "array",
            "minItems": 2,
            "maxItems": 2,
            "items": _object(
                {"id": _ID, **dict.fromkeys(PARAMETERS, _NUMBER), "source": _SOURCE},
                ("id", *PARAMETERS),
            ),
        },
    },
    ("kind", "countries", "numeraire"),
)
CANDIDATE_SCHEMA = _object(
    {
        "countries": {
            "type": "object",
            "minProperties": 2,
            "maxProperties": 2,
            "propertyNames": _ID,
            "additionalProperties": _object(
                {**dict.fromkeys(_NUMERIC, _NUMBER), "license_branch": {"enum": list(BRANCHES)}},
                CANDIDATE_FIELDS,
            ),
        },
        "residual": _NUMBER,
    },
    ("countries",),
)


def _range_error() -> SpecError:
    return SpecError(
        "numeric_range",
        "model.countries",
        "The trade equilibrium or a positive flow is outside reliable binary64 range. "
        "Rescale units or move parameters away from an extreme.",
    )


def _source(obj: dict, path: str) -> str:
    if "source" not in obj:
        return ""
    value = obj["source"]
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise SpecError("invalid_source", path + ".source", "Cite a source in 1–500 characters.")
    return value


def _parameter(raw, name: str, path: str) -> float:
    q = rational(raw, path, digits=400)
    domain = next(k for k, names in _DOMAINS.items() if name in names)
    ok, interval = {
        "positive": (q > 0, "positive"),
        "open_unit": (0 < q < 1, "in (0, 1)"),
        "at_least_one": (q >= 1, "at least 1"),
        "unit": (0 <= q <= 1, "in [0, 1]"),
        "nonnegative": (q >= 0, "nonnegative"),
        "below_one": (0 <= q < 1, "in [0, 1)"),
    }[domain]
    if not ok:
        raise SpecError("invalid_parameter", path, f"{name} must be {interval}.")
    x = dc.number(q, path)
    if (q != 1 and x == 1 and domain not in ("positive", "nonnegative")) or (
        0 < x < float_info.min
    ):
        raise SpecError(
            "precision_loss", path, "This value is too close to a boundary in binary64."
        )
    return x


@dataclass(frozen=True, slots=True)
class Country:
    id: str
    labor: float
    compute_productivity: float
    service_productivity: float
    compute_share: float
    home_weight: float
    substitution: float
    data: float
    data_elasticity: float
    outbound_privacy: float
    inbound_access: float
    iceberg: float
    tariff: float
    royalty: float
    origin_ownership: float
    source: str = ""

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v != ""}


@dataclass(frozen=True, slots=True)
class Trade:
    countries: tuple[Country, Country]
    numeraire: str
    source: str = ""

    def to_dict(self) -> dict:
        return {
            "kind": KIND,
            "countries": [c.to_dict() for c in self.countries],
            "numeraire": self.numeraire,
            **({"source": self.source} if self.source else {}),
        }

    def reference(self, name: str) -> Trade:
        changes = {
            "open": {"inbound_access": 1.0},
            "restricted": {"inbound_access": 0.0},
            "duty_free": {"tariff": 0.0},
        }[name]
        a, b = self.countries
        return replace(self, countries=(replace(a, **changes), replace(b, **changes)))


def parse(spec: dict) -> Trade:
    fields(spec, "model", ("kind", "countries", "numeraire"), ("source",))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    rows = spec["countries"]
    if not isinstance(rows, list) or len(rows) != 2:
        raise SpecError("invalid_count", "model.countries", "Supply exactly two countries.")
    countries = []
    for n, raw in enumerate(rows):
        path = f"model.countries[{n}]"
        fields(raw, path, ("id", *PARAMETERS), ("source",))
        name = identifier(raw["id"], path + ".id")
        if countries and name == countries[0].id:
            raise SpecError("duplicate_country", path + ".id", "Use distinct country IDs.")
        vals = {k: _parameter(raw[k], k, path + "." + k) for k in PARAMETERS}
        countries.append(Country(id=name, source=_source(raw, path), **vals))
    num = identifier(spec["numeraire"], "model.numeraire")
    if num not in {c.id for c in countries}:
        raise SpecError("unknown_numeraire", "model.numeraire", "Select a country's wage.")
    return Trade((countries[0], countries[1]), num, _source(spec, "model"))


# Prefixes i and j identify the buyer and partner in each equation.
_EQUATIONS = (
    (
        "license",
        "i.access = argmax[0,i.inbound_access] log(1-j.royalty*x) + i.data_elasticity*log(i.data+x*j.data), ties to 0",
    ),
    (
        "access_shadow",
        "i.access_shadow = max(0, i.data_elasticity*j.data/i.data_available - j.royalty/(1-j.royalty*i.access)) if i.access=i.inbound_access else 0",
    ),
    ("data_read", "i.data_read = i.access*j.data"),
    ("nonrival_data", "i.data_available = i.data + i.data_read"),
    ("compute_price", "i.compute_price*i.compute_productivity = i.wage"),
    ("delivered_price", "i.import_price = (1+i.tariff)*i.iceberg*j.compute_price"),
    (
        "bundle",
        "i.compute_bundle = CES(i.domestic_compute,i.imported_compute,i.home_weight,i.substitution)",
    ),
    (
        "index",
        "i.compute_index*i.compute_bundle = i.compute_price*i.domestic_compute + i.import_price*i.imported_compute",
    ),
    (
        "sourcing",
        "i.import_price/i.compute_price = ((1-i.home_weight)*i.domestic_compute/(i.home_weight*i.imported_compute))^(1/i.substitution)",
    ),
    ("labor_demand", "i.wage*i.service_labor = (1-i.compute_share)*(i.income-i.royalty_paid)"),
    (
        "compute_demand",
        "i.compute_index*i.compute_bundle = i.compute_share*(i.income-i.royalty_paid)",
    ),
    (
        "services",
        "i.service_output = i.service_productivity*i.data_available^i.data_elasticity*(i.service_labor/(1-i.compute_share))^(1-i.compute_share)*(i.compute_bundle/i.compute_share)^i.compute_share",
    ),
    ("sales", "i.income = i.service_price*i.service_output"),
    ("service_market", "i.consumption = i.service_output"),
    ("per_capita", "i.per_capita = i.consumption/i.labor"),
    ("royalty", "i.royalty_paid = j.royalty*i.access*i.income"),
    ("retained", "i.royalty_retained = (1-j.origin_ownership)*i.royalty_paid"),
    ("outflow", "i.royalty_outflow = j.origin_ownership*i.royalty_paid"),
    ("inflow", "i.royalty_inflow = j.royalty_outflow"),
    ("compute_market", "i.compute_output = i.domestic_compute + i.exported_compute"),
    ("compute_supply", "i.compute_labor*i.compute_productivity = i.compute_output"),
    ("shipped", "i.exported_compute = j.iceberg*j.imported_compute"),
    ("loss", "i.shipping_loss = (j.iceberg-1)*j.imported_compute"),
    ("imports", "i.import_value = i.iceberg*j.compute_price*i.imported_compute"),
    ("exports", "i.export_value = i.compute_price*i.exported_compute"),
    ("tariff", "i.tariff_revenue = i.tariff*i.import_value"),
    ("government", "i.rebate = i.tariff_revenue"),
    ("household", "i.income = i.wage*i.labor + i.rebate + i.royalty_retained + i.royalty_inflow"),
    ("privacy", "i.privacy = i.outbound_privacy*j.data_read^2/2"),
    ("welfare", "i.W = log(i.per_capita)-i.privacy"),
    ("payments", "i.external_payments = i.import_value + i.royalty_outflow"),
    ("receipts", "i.external_receipts = i.export_value + i.royalty_inflow"),
)
_AUDITS = (
    ("labor_market", "i.service_labor + i.compute_labor = i.labor"),
    (
        "service_zero_profit",
        "i.service_price*i.service_output = i.royalty_paid + i.wage*i.service_labor + i.compute_index*i.compute_bundle",
    ),
    ("household_budget", "i.service_price*i.consumption = i.income"),
    ("trade_balance", "i.external_payments = i.external_receipts"),
)


def compile_problem(m: Trade) -> dict:
    """Expand indexed conditions and preserve both model and calibration sources."""
    equations, variables, parameters = [], {}, {}
    for n, i in enumerate(m.countries):
        j = m.countries[1 - n]
        for k in _NUMERIC:
            domain = (
                "positive" if k in _POSITIVE else "nonnegative" if k in _NONNEGATIVE else "real"
            )
            variables[f"{k}.{i.id}"] = domain
        for k in PARAMETERS:
            parameters[f"parameter.{k}.{i.id}"] = getattr(i, k)
        source = i.source or m.source or f"model.countries[{n}]"
        for name, template in (*_EQUATIONS, *_AUDITS):
            refs = []

            def expand(match, i=i, j=j, refs=refs):
                who, key = match.groups()
                label = f"{key}.{i.id if who == 'i' else j.id}"
                if key in PARAMETERS:
                    return "parameter." + label
                if label not in refs:
                    refs.append(label)
                return label

            expression = re.sub(r"\b([ij])\.([a-zA-Z_]+)", expand, template)
            equations.append(
                {
                    "id": f"{name}.{i.id}",
                    "expression": expression,
                    "variables": refs,
                    "source": source,
                    "used_for_closure": (name, template) in _EQUATIONS
                    or (name == "trade_balance" and n == 0),
                }
            )
    unit = "wage." + m.numeraire
    equations.append(
        {
            "id": "normalization",
            "expression": unit + " = 1",
            "variables": [unit],
            "source": "model.numeraire",
            "used_for_closure": True,
        }
    )
    active = [row for row in equations if row["used_for_closure"]]
    return {
        "kind": KIND,
        "source": m.source or "EconSpec original two-country scenario, docs/trade.md",
        "model_origin": "original_extension",
        "numeraire": m.numeraire,
        "parameters": parameters,
        "variables": variables,
        "equations": equations,
        "definitions": {
            "CES": "[w*(X/w)^r+(1-w)*(M/(1-w))^r]^(1/r), r=(sigma-1)/sigma, geometric mean for sigma=1",
            "access_shadow": "Marginal log net efficiency per unit of allowed inbound share.",
            "license_branch": list(BRANCHES),
            "current_account": "Pre-tariff compute trade plus royalties by owner residence.",
        },
        "reduced_system": {
            "unknown": "u = log(w0/w1)",
            "method": "monotone_bisection",
            "condition": "u + log(L0/L1) + log(a0+b1) - log(a1+b0) = 0",
            "definitions": [
                "m = import_value/income, h = royalty_outflow/income",
                "g = (wage*service_labor + compute_price*domestic_compute)/income",
                "a = m/(m+h), b = g/(m+h)",
            ],
        },
        "diagnostics": {
            "unknowns": len(variables),
            "active_equations": len(active),
            "structural_rank": _structural_rank(active),
            "uniqueness": "positive normalized equilibrium with minimum-use tie rule",
            "assumptions": [
                "two countries",
                "positive CES weights",
                "finite trade costs",
                "sigma >= 1",
            ],
        },
    }


def _flow(*values):
    """A statutory zero is meaningful. Never silently turn underflow into a zero."""
    if 0 in values:
        return 0.0
    value = math.prod(values)
    if not math.isfinite(value) or value < float_info.min:
        raise _range_error()
    return value


def _license_inputs(i: Country, j: Country):
    # Use the portable, normalized decimal representations for endpoint tests.
    return tuple(
        Fraction(str(v)) for v in (i.data_elasticity, i.data, j.data, j.royalty, i.inbound_access)
    )


def _license(i: Country, j: Country):
    delta, home, foreign, fee, cap = _license_inputs(i, j)
    if not cap:
        return 0.0, "closed"
    marginal = delta * foreign - fee * home
    if marginal <= 0:
        return 0.0, "unused"
    slope = (1 + delta) * fee * foreign
    if marginal >= slope * cap:
        return i.inbound_access, "capped"
    x = float(marginal / slope)
    if not float_info.min <= x < i.inbound_access:
        raise _range_error()
    return x, "interior"


def _shadow(i: Country, j: Country, x: float):
    if x != i.inbound_access:
        return 0.0
    delta, home, foreign, fee, cap = _license_inputs(i, j)
    value = delta * foreign / (home + cap * foreign) - fee / (1 - fee * cap)
    if value <= 0:
        return 0.0
    if float(value) < float_info.min:
        raise _range_error()
    return float(value)


def _logadd(x: float, y: float) -> float:
    return max(x, y) + math.log1p(math.exp(-abs(x - y)))


def _log_mean(x: float, y: float, weight: float, power: float) -> float:
    """Log weighted power mean given log arguments, including the Cobb limit."""
    if power == 0:
        return weight * x + (1 - weight) * y
    z = power * (y - x)
    if abs(z) < 0.5:
        return x + math.log1p((1 - weight) * math.expm1(z)) / power
    return x + _logadd(math.log(weight), math.log1p(-weight) + z) / power


@dataclass(frozen=True, slots=True)
class _Route:
    """All cost and payment shares here are in logs."""

    domestic: float
    imports: float
    log_g: float
    log_external: float
    log_a: float
    log_b: float


def _route(i: Country, j: Country, u: float, royalty: float) -> _Route:
    # u denotes the log domestic/foreign wage ratio.
    relative = (
        math.log(i.iceberg)
        + math.log1p(i.tariff)
        + math.log(i.compute_productivity)
        - math.log(j.compute_productivity)
        - u
    )
    odds = math.log1p(-i.home_weight) - math.log(i.home_weight) + (1 - i.substitution) * relative
    if not math.isfinite(odds):
        raise _range_error()
    domestic = -_logadd(0, odds)
    imports = -_logadd(0, -odds)
    net = math.log1p(-royalty)
    log_m = net + math.log(i.compute_share) + imports - math.log1p(i.tariff)
    log_g = net + _logadd(math.log1p(-i.compute_share), math.log(i.compute_share) + domestic)
    cross = _flow(j.origin_ownership, royalty)
    log_q = _logadd(log_m, math.log(cross)) if cross else log_m
    return _Route(domestic, imports, log_g, log_q, log_m - log_q, log_g - log_q)


def _allocation(m: Trade) -> dict:
    c = m.countries
    decisions = [_license(i, c[1 - n]) for n, i in enumerate(c)]
    rate = [_flow(decisions[n][0], c[1 - n].royalty) for n in range(2)]
    log_labor = math.log(c[0].labor) - math.log(c[1].labor)

    def routes(u):
        return _route(c[0], c[1], u, rate[0]), _route(c[1], c[0], -u, rate[1])

    def balance(u):
        a, b = routes(u)
        # At balanced trade each wage bill divided by external payments
        # is b_home + a_partner. This residual rises at least one-for-one in u.
        return u + log_labor + _logadd(a.log_a, b.log_b) - _logadd(b.log_a, a.log_b)

    bound = min(abs(balance(0)) + 1, 710.0)
    if balance(-bound) > 0 or balance(bound) < 0:
        raise _range_error()
    u = dc.bisect_zero(balance, -bound, bound)
    route = routes(u)
    wages = (math.exp(u), 1.0) if m.numeraire == c[1].id else (1.0, math.exp(-u))
    prices = [wages[n] / i.compute_productivity for n, i in enumerate(c)]
    rows = []
    for n, i in enumerate(c):
        j = c[1 - n]
        x, branch = decisions[n]
        w, b, r = wages[n], prices[n], route[n]
        beta = i.compute_share
        pm = _flow(i.iceberg, 1 + i.tariff, prices[1 - n])
        index = math.exp(_log_mean(math.log(b), math.log(pm), i.home_weight, 1 - i.substitution))
        log_denom = _logadd(r.log_g, r.log_external + route[1 - n].log_a)
        income = math.exp(math.log(w) + math.log(i.labor) - log_denom)
        net = _flow(1 - rate[n], income)
        domestic = beta * net * math.exp(r.domestic) / b
        imports = beta * net * math.exp(r.imports) / pm
        value = _flow(i.iceberg, prices[1 - n], imports)
        data_read = _flow(x, j.data)
        available = i.data + data_read
        z = i.service_productivity * available**i.data_elasticity
        p = w ** (1 - beta) * index**beta / ((1 - rate[n]) * z)
        paid = _flow(rate[n], income)
        outflow = _flow(j.origin_ownership, paid)
        tariff = _flow(i.tariff, value)
        rows.append(
            {
                "wage": w,
                "income": income,
                "service_price": p,
                "compute_price": b,
                "import_price": pm,
                "compute_index": index,
                "service_labor": (1 - beta) * net / w,
                "compute_bundle": beta * net / index,
                "domestic_compute": domestic,
                "imported_compute": imports,
                "service_output": income / p,
                "consumption": income / p,
                "per_capita": income / p / i.labor,
                "access": x,
                "license_branch": branch,
                "access_shadow": _shadow(i, j, x),
                "data_read": data_read,
                "data_available": available,
                "import_value": value,
                "tariff_revenue": tariff,
                "rebate": tariff,
                "royalty_paid": paid,
                "royalty_retained": _flow(1 - j.origin_ownership, paid),
                "royalty_outflow": outflow,
                "external_payments": value + outflow,
            }
        )
    for n, i in enumerate(c):
        j = c[1 - n]
        row, other = rows[n], rows[1 - n]
        exports = _flow(j.iceberg, other["imported_compute"])
        output = row["domestic_compute"] + exports
        export_value = _flow(exports, row["compute_price"])
        privacy = _flow(0.5, i.outbound_privacy, other["data_read"], other["data_read"])
        row.update(
            {
                "compute_output": output,
                "compute_labor": output / i.compute_productivity,
                "exported_compute": exports,
                "shipping_loss": _flow(j.iceberg - 1, other["imported_compute"]),
                "export_value": export_value,
                "royalty_inflow": other["royalty_outflow"],
                "external_receipts": export_value + other["royalty_outflow"],
                "privacy": privacy,
                "W": math.log(row["per_capita"]) - privacy,
            }
        )
    return {"countries": {i.id: rows[n] for n, i in enumerate(c)}}


def _read(m: Trade, candidate: dict) -> dict:
    fields(candidate, "candidate", ("countries",), ("residual",))
    if "residual" in candidate:
        dc.number(candidate["residual"], "candidate.residual")
    rows = fields(candidate["countries"], "candidate.countries", tuple(i.id for i in m.countries))
    result = {}
    for name, raw in rows.items():
        path = f"candidate.countries.{name}"
        fields(raw, path, CANDIDATE_FIELDS)
        z = {key: dc.number(raw[key], path + "." + key) for key in _NUMERIC}
        for key, value in z.items():
            if (key in _POSITIVE and value <= 0) or (key in _NONNEGATIVE and value < 0):
                raise SpecError("invalid_candidate", path + "." + key, "Value outside its domain.")
            if 0 < abs(value) < float_info.min:
                raise _range_error()
        if raw["license_branch"] not in BRANCHES:
            raise SpecError(
                "invalid_candidate", path + ".license_branch", "Unknown licensing regime."
            )
        z["license_branch"] = raw["license_branch"]
        result[name] = z
    return result


def _license_check(i: Country, j: Country, z: dict, check) -> None:
    """Verify one-sided derivatives at corners and stationarity on the open interval."""
    delta, home, foreign, fee, cap = _license_inputs(i, j)
    x = Fraction(str(z["access"]))

    def marginal(share):
        # Numerator of the log objective's derivative with a positive denominator.
        return delta * foreign * (1 - fee * share) - fee * (home + share * foreign)

    start, end = marginal(0), marginal(cap)
    if not cap:
        branch, valid = "closed", x == 0
    elif not x:
        branch, valid = "unused", start <= 0
    elif x == cap:
        branch, valid = "capped", end >= 0 and start > 0
    else:
        branch, valid = "interior", 0 < x < cap and start > 0 and end < 0
    gap = float(min(1, abs(marginal(x)) / start)) if valid and branch == "interior" else 0
    check("license_branch", float(z["license_branch"] == branch), 1)
    check("license_feasibility", float(x <= cap), 1)
    check("license_kkt", gap if valid else 1, 0, floor=1)
    shadow = max(0, end) / ((home + cap * foreign) * (1 - fee * cap)) if x == cap else 0
    if shadow and float(shadow) < float_info.min:
        raise _range_error()
    check("access_shadow", z["access_shadow"], float(shadow))


def _verify(m: Trade, candidate: dict) -> dict:
    rows = _read(m, candidate)
    residuals = {"normalization": abs(rows[m.numeraire]["wage"] - 1)}
    for n, i in enumerate(m.countries):
        j = m.countries[1 - n]
        z, partner = rows[i.id], rows[j.id]

        def check(name, lhs, rhs, *, floor=0, country=i.id):
            if not math.isfinite(lhs) or not math.isfinite(rhs):
                raise _range_error()
            scale = max(abs(lhs), abs(rhs), floor)
            residuals[f"{name}.{country}"] = 0.0 if lhs == rhs else abs(lhs / scale - rhs / scale)

        _license_check(i, j, z, check)
        check("data_read", z["data_read"], _flow(z["access"], j.data))
        check("nonrival_data", z["data_available"], i.data + z["data_read"])
        check(
            "privacy",
            z["privacy"],
            _flow(0.5, i.outbound_privacy, partner["data_read"], partner["data_read"]),
        )

        w, p, b, pm = z["wage"], z["service_price"], z["compute_price"], z["import_price"]
        X, M = z["domestic_compute"], z["imported_compute"]
        K, P = z["compute_bundle"], z["compute_index"]
        beta, omega, sigma = i.compute_share, i.home_weight, i.substitution
        bill = math.fsum((b * X, pm * M))
        sales = p * z["service_output"]
        net = sales - z["royalty_paid"]
        check("compute_price", b * i.compute_productivity, w)
        check("delivered_price", pm, (1 + i.tariff) * i.iceberg * partner["compute_price"])
        # Audit the primal CES aggregator and MRS, not the dual expenditure shares.
        primal = _log_mean(
            math.log(X) - math.log(omega),
            math.log(M) - math.log1p(-omega),
            omega,
            (sigma - 1) / sigma,
        )
        check("bundle", K, math.exp(primal))
        check("index", P * K, bill)
        log_ratio = math.log1p(-omega) - math.log(omega) + math.log(X) - math.log(M)
        gap = math.log1p((pm - b) / b) if 0.5 * b <= pm <= 2 * b else math.log(pm) - math.log(b)
        check("sourcing", gap - log_ratio / sigma, 0, floor=1)
        # Near perfect substitution a small MRS error can conceal a large
        # change in the physical mix. Test the input ratio using both the
        # submitted prices and delivered costs rebuilt from primitive wages.
        check("sourcing_ratio", sigma * gap - log_ratio, 0, floor=1)
        statutory_gap = math.fsum(
            (
                math.log(i.iceberg),
                math.log1p(i.tariff),
                math.log(i.compute_productivity),
                -math.log(j.compute_productivity),
                math.log(partner["wage"]),
                -math.log(w),
            )
        )
        check("sourcing_cost", sigma * statutory_gap - log_ratio, 0, floor=1)
        check("labor_demand", w * z["service_labor"], (1 - beta) * net)
        check("compute_demand", bill, beta * net)
        produced = (
            i.service_productivity
            * z["data_available"] ** i.data_elasticity
            * (z["service_labor"] / (1 - beta)) ** (1 - beta)
            * (K / beta) ** beta
        )
        check("services", z["service_output"], produced)
        check(
            "service_zero_profit",
            sales,
            math.fsum((z["royalty_paid"], w * z["service_labor"], bill)),
        )
        check("sales", z["income"], sales)
        check("service_market", z["consumption"], z["service_output"])
        check("per_capita", z["per_capita"] * i.labor, z["consumption"])
        check("welfare", z["W"], math.log(z["per_capita"]) - z["privacy"], floor=1)

        check("shipped", z["exported_compute"], j.iceberg * partner["imported_compute"])
        check("loss", z["shipping_loss"], _flow(j.iceberg - 1, partner["imported_compute"]))
        check("compute_market", z["compute_output"], X + z["exported_compute"])
        check("compute_supply", z["compute_output"], i.compute_productivity * z["compute_labor"])
        check("labor_market", z["service_labor"] + z["compute_labor"], i.labor)
        check("imports", z["import_value"], i.iceberg * partner["compute_price"] * M)
        check("exports", z["export_value"], b * z["exported_compute"])
        check("tariff", z["tariff_revenue"], _flow(i.tariff, z["import_value"]))
        check("government", z["rebate"], z["tariff_revenue"])
        check("royalty", z["royalty_paid"], _flow(j.royalty, z["access"], sales))
        check("retained", z["royalty_retained"], _flow(1 - j.origin_ownership, z["royalty_paid"]))
        check("outflow", z["royalty_outflow"], _flow(j.origin_ownership, z["royalty_paid"]))
        check("inflow", z["royalty_inflow"], partner["royalty_outflow"])
        check("payments", z["external_payments"], z["import_value"] + z["royalty_outflow"])
        check("receipts", z["external_receipts"], z["export_value"] + z["royalty_inflow"])
        check("trade_balance", z["external_payments"], z["external_receipts"])
        resources = math.fsum(
            (w * i.labor, z["rebate"], z["royalty_retained"], z["royalty_inflow"])
        )
        check("household", z["income"], resources)
        check("household_budget", p * z["consumption"], resources)
    residual = max(residuals.values())
    return {
        "valid": residual <= dc.TOL,
        "residual": residual,
        "tolerance": dc.TOL,
        "residuals": residuals,
    }


def verify(m: Trade, candidate: dict) -> dict:
    """Check a supplied equilibrium without solving for any price or benchmark."""
    try:
        return _verify(m, candidate)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def _checked(m: Trade):
    try:
        row = _allocation(m)
        audit = verify(m, row)
        if not audit["valid"]:
            raise _range_error()
        return {**row, "residual": audit["residual"]}, audit
    except SpecError as exc:
        if exc.code in ("invalid_candidate", "invalid_number", "no_bracket"):
            raise _range_error() from exc
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def _compare(candidate: dict, reference: dict) -> dict:
    result = {}
    for name, row in candidate["countries"].items():
        other = reference["countries"][name]
        changes = {
            f"delta_{k}": row[k] - other[k]
            for k in (
                "W",
                "per_capita",
                "privacy",
                "access",
                "data_read",
                "imported_compute",
                "exported_compute",
                "tariff_revenue",
                "royalty_outflow",
                "royalty_inflow",
            )
        }
        if not all(math.isfinite(v) for v in changes.values()):
            raise _range_error()
        tol = dc.TOL * max(1, abs(row["W"]), abs(other["W"]), row["privacy"], other["privacy"])
        result[name] = {
            **changes,
            "sign_tolerance": tol,
            "welfare_gain": changes["delta_W"] > 0 if abs(changes["delta_W"]) > tol else None,
        }
    return result


def solve(m: Trade) -> dict:
    """Solve each regime afresh, keeping the same wage numeraire across scenarios."""
    candidate, checks = _checked(m)
    references, audits = {}, {}
    for name in REFERENCES:
        references[name], audits[name] = _checked(m.reference(name))
    return {
        "status": "verified",
        "converged": True,
        "candidate": candidate,
        "checks": checks,
        **references,
        "reference_checks": audits,
        "comparison": {f"vs_{k}": _compare(candidate, v) for k, v in references.items()},
    }
