"""Subsidy mix, data ownership and a market for innovation compute permits.

All interventions are counterfactuals. A planner faces the same physical cap,
but never prices, ownership shares or fiscal wedges. The two verifiers use
the primitive conditions without invoking the allocation algorithm.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace
from sys import float_info

from . import data_compute as dc
from .model import NUMBER_PATTERN, SpecError, fields, rational

KIND = "policy.instrument_mix"
SUBSIDIES = ("production_compute", "innovation_compute", "data_purchase")
OPTIONS = ("data_income_tax", "household_data_share", "innovation_capacity", "public_rent_share")
BRANCHES = ("unlimited", "slack", "threshold", "binding")
ACCOUNTS = (
    "p_Kc1",
    "p_Kc2",
    "p_D1_net",
    "p_D2_net",
    "production_compute_bill",
    "compute_bill",
    "data_bill",
    "production_payment",
    "entrant_payment",
    "data_payment",
    "production_subsidy",
    "innovation_subsidy",
    "data_subsidy",
    "subsidy",
    "raw_data_revenue",
    "public_data_revenue",
    "data_tax",
    "household_data_income",
    "permit_price",
    "capacity_rent",
    "public_rent",
    "household_rent",
    "gross_profit",
    "entry_cost",
    "household_profit",
    "tax",
    "government_balance",
)
_FACE = ("capacity_binding", "capacity_branch", "capacity_slack")
CANDIDATE_FIELDS = (*dc.QUANTITIES, *dc.PRICES, *ACCOUNTS, *_FACE)
PLANNER_FIELDS = (*dc.QUANTITIES, "shadow_value", *_FACE)
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_NULLABLE = {"anyOf": [_NUMBER, {"type": "null"}]}


def _object(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "base": _object(
            {
                "kind": {"const": dc.KIND},
                "parameters": _object(dict.fromkeys(dc.PARAMETERS, _NUMBER)),
            },
            ("kind", "parameters"),
        ),
        "subsidies": _object(dict.fromkeys(SUBSIDIES, _NUMBER)),
        **dict.fromkeys(OPTIONS, _NUMBER),
        "innovation_capacity": _NULLABLE,
    },
    ("kind", "base"),
)


def _candidate_schema(keys):
    return _object(
        {
            **dict.fromkeys((*keys, "residual"), _NUMBER),
            "capacity_binding": {"type": "boolean"},
            "capacity_branch": {"enum": list(BRANCHES)},
            "capacity_slack": _NULLABLE,
        },
        keys,
    )


CANDIDATE_SCHEMA = _candidate_schema(CANDIDATE_FIELDS)
PLANNER_SCHEMA = _candidate_schema(PLANNER_FIELDS)


def _unit(raw, path, *, positive=False, closed=False):
    x = rational(raw, path, digits=400)
    if not 0 <= x <= 1 or (positive and not x) or (not closed and x == 1):
        interval = "(0, 1]" if positive else "[0, 1]" if closed else "[0, 1)"
        raise SpecError("invalid_rate", path, f"Use a fraction in {interval}.")
    value = dc.number(x, path)
    if x < 1 and value == 1:
        raise SpecError("precision_loss", path, "The fraction rounds to 1 in binary64.")
    return value


@dataclass(frozen=True, slots=True)
class Subsidies:
    production_compute: float = 0.0
    innovation_compute: float = 0.0
    data_purchase: float = 0.0

    def __post_init__(self):
        for name in SUBSIDIES:
            rate = _unit(getattr(self, name), f"model.subsidies.{name}")
            object.__setattr__(self, name, rate)


@dataclass(frozen=True, slots=True)
class Mix:
    base: dc.Parameters
    subsidies: Subsidies = Subsidies()
    data_income_tax: float = 0.0
    household_data_share: float = 1.0
    innovation_capacity: float | None = None
    public_rent_share: float = 0.0

    def __post_init__(self):
        if not isinstance(self.base, dc.Parameters) or not isinstance(self.subsidies, Subsidies):
            raise SpecError("invalid_input", "model", "Supply Parameters and Subsidies to Mix.")
        for key in OPTIONS:
            raw, path = getattr(self, key), f"model.{key}"
            if key == "innovation_capacity":
                if raw is None:
                    continue
                value = dc.number(raw, path)
                if value <= 0:
                    raise SpecError("invalid_capacity", path, "Use a positive cap on K_c2 or null.")
            else:
                value = _unit(
                    raw,
                    path,
                    positive=key == "household_data_share",
                    closed=key != "data_income_tax",
                )
            object.__setattr__(self, key, value)
        if self.retained_share < float_info.min:
            raise SpecError(
                "numeric_range", "model.household_data_share", "Net share is too small."
            )

    @property
    def retained_share(self) -> float:
        return (1 - self.data_income_tax) * self.household_data_share

    def baseline(self) -> Mix:
        """Remove just the subsidies, keeping taxes, ownership and the cap."""
        return replace(self, subsidies=Subsidies())

    def neutral(self) -> Mix:
        """Keep the physical cap alone. The household owns all permits and data."""
        return Mix(base=self.base, innovation_capacity=self.innovation_capacity)

    def to_dict(self) -> dict:
        return {
            "kind": KIND,
            "base": self.base.to_dict(),
            "subsidies": asdict(self.subsidies),
            **{k: getattr(self, k) for k in OPTIONS},
        }


def parse(raw: dict) -> Mix:
    fields(raw, "model", ("kind", "base"), ("subsidies", *OPTIONS))
    if raw["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    try:
        base = dc.parse_spec(raw["base"])
    except SpecError as exc:
        raise SpecError(
            exc.code, "model.base" + exc.path.removeprefix("model"), exc.message
        ) from exc
    rates = fields(raw.get("subsidies", {}), "model.subsidies", (), SUBSIDIES)
    return Mix(base, Subsidies(**rates), **{k: raw[k] for k in OPTIONS if k in raw})


def compile_problem(m: Mix) -> dict:
    return {
        "model": m.to_dict(),
        "numeraire": "consumption",
        "numeric": "binary64",
        "source": "Xie, Wei & Li (2026), (1)-(18). The fiscal, rights and permit rules are counterfactual.",
        "unknowns": ["L_s", "K_c1", "K_c2", "permit_price"],
        "definitions": {
            "a": "1/gamma",
            "b": "1-a",
            "M": "N+delta_N",
            "r": "delta_N/M",
            "qP": "1-subsidies.production_compute",
            "qI": "1-subsidies.innovation_compute",
            "qD": "1-subsidies.data_purchase",
            "m": "(1-data_income_tax)*household_data_share",
            "lambda": "w/c",
            "u": "chi_c*K_c1",
            "j": "chi_c*K_c2",
            "s": "L_s",
            "Gamma": "1/(gamma-1)+eta1",
            "permit_price": "Market price in consumption units per unit of innovation compute",
            "shadow_value": "Planner's marginal welfare per unit of innovation compute",
        },
        "equations": {
            "resources": ["s+u+j=1", "s=chi_s*d", "K_c=K_c1+K_c2"],
            "technology": [
                "delta_N=N^theta*d^eta2*K_c2^(1-eta2)",
                "Y_v=d^eta1*(K_c1/M)^(1-eta1)",
                "c=M^(1/b)*Y_v",
                "pi=a*c/M",
                "p_v=(c/Y_v)^a",
            ],
            "production": ["M*qD*p_D1*d=b*eta1*c", "qP*p_Kc*K_c1=b*(1-eta1)*c"],
            "innovation": [
                "qD*p_D2*d=pi*delta_N*eta2",
                "(qI*p_Kc+permit_price)*K_c2=pi*delta_N*(1-eta2)",
                "entry_cost=pi*delta_N",
            ],
            "capacity": (
                ["permit_price=0"]
                if m.innovation_capacity is None
                else ["0<=permit_price perpendicular to innovation_capacity-K_c2>=0"]
            ),
            "supply": [
                "p_Kc=w*chi_c",
                "(M*p_D1+p_D2)*d=w*s+p_d*d",
                "m*p_d/c=phi*d",
            ],
            "fiscal": [
                "subsidy=(1-qP)*p_Kc*K_c1+(1-qI)*p_Kc*K_c2+(1-qD)*(M*p_D1+p_D2)*d",
                "data_tax=data_income_tax*household_data_share*p_d*d",
                "public_data_revenue=(1-household_data_share)*p_d*d",
                "capacity_rent=permit_price*K_c2",
                "public_rent=public_rent_share*capacity_rent",
                "tax+data_tax+public_data_revenue+public_rent=subsidy",
            ],
            "household": [
                "household_profit=M*pi-entry_cost=N*pi",
                "c+tax=w+N*pi+m*p_d*d+(1-public_rent_share)*capacity_rent",
                "W=log(c)-phi*d^2/2",
            ],
            "reduced": [
                "lambda*s+phi*d^2/m=(b*eta1+a*r*eta2)/qD",
                "lambda*u=b*(1-eta1)/qP",
                "qI*lambda*j+capacity_rent/c=a*r*(1-eta2)",
            ],
            "planner": [
                "Maximize W under resources, technology and the same K_c2 cap.",
                "(eta1+Gamma*r*eta2)/s-phi*s/chi_s^2=(1-eta1)/u",
                "Gamma*r*(1-eta2)/K_c2=(1-eta1)/K_c1+shadow_value",
                "shadow_value=0"
                if m.innovation_capacity is None
                else "0<=shadow_value perpendicular to innovation_capacity-K_c2>=0",
            ],
        },
        "assumptions": [
            "Only identified gross compute and intermediary data bills qualify. No resale.",
            "Each innovation compute unit requires one permit when capped. Permits are never subsidized.",
            "Net profits and the private permit endowment belong to the representative household.",
            "The household takes prices and signed lump-sum tax as given. No debt or collection costs.",
        ],
        "references": {
            "baseline": m.baseline().to_dict(),
            "neutral": m.neutral().to_dict(),
            "planner": "Same technology and physical cap, no monetary wedges.",
        },
    }


def _range_error():
    return SpecError(
        "numeric_range",
        "model",
        "Cannot reliably resolve the requested interior or capped allocation.",
    )


def _allocation(m: Mix, planner: bool) -> tuple[float, float, float]:
    """Eliminate labor and the compute split at a trial entry share r."""
    p = m.base
    a, b = dc.weights(p, "planner" if planner else "market")
    rates = Subsidies() if planner else m.subsidies
    qd, qp, qi = 1 - rates.data_purchase, 1 - rates.production_compute, 1 - rates.innovation_compute
    h = 1 - p.eta2
    A, B, C, D = b * p.eta1 / qd, b * (1 - p.eta1) / qp, a * p.eta2 / qd, a * h / qi
    effective = p if planner else replace(p, phi=p.phi / m.retained_share)

    def gap(t):
        r = dc.sigmoid(t)
        s = dc.storage(effective, A + C * r, B + D * r)
        log_r = min(0, t) - math.log1p(math.exp(-abs(t)))
        return (
            t
            - h * log_r
            - (p.theta - 1) * math.log(p.N)
            - p.eta2 * math.log(s / p.chi_s)
            - h * math.log((1 - s) / p.chi_c * D / (B + D * r))
        )

    r = dc.sigmoid(dc.logit_root(gap))
    s = dc.storage(effective, A + C * r, B + D * r)
    total = (1 - s) / p.chi_c
    K1, K2 = total * B / (B + D * r), total * (D * r) / (B + D * r)
    cap = m.innovation_capacity
    if cap is None or K2 <= cap:
        return s, K1, K2

    # With j held fixed, the entry share is a function of s. The remaining
    # storage FOC decreases strictly from +infinity to -infinity on (0,1-j).
    remaining = 1 - p.chi_c * cap
    H = effective.phi / p.chi_s**2
    scale = p.N**p.theta * cap**h

    def constrained(s):
        entry = scale * (s / p.chi_s) ** p.eta2
        return (A + C * (entry / (p.N + entry)) - H * s * s) * (remaining - s) - B * s

    high = min(remaining, math.sqrt((A + C) / H)) if H else remaining
    s = dc.bisect_zero(constrained, 0, high if constrained(high) <= 0 else remaining)
    return s, (remaining - s) / p.chi_c, cap


def _amount(share, base):
    """A positive transfer must never be silently rounded to zero."""
    result = share * base
    if not math.isfinite(result) or (share and base and abs(result) < float_info.min):
        raise _range_error()
    return result


def _permit(m, K2, marginal, cost):
    """A binding equality with an unresolved marginal gap is a numerical threshold."""
    if K2 != m.innovation_capacity:
        return 0.0
    if abs(marginal - cost) <= _resolution(marginal, cost):
        return 0.0
    if marginal < cost:
        raise _range_error()
    return (marginal - cost) / K2


def _resolution(x, y):
    return 128 * math.ulp(max(abs(x), abs(y)))


def _face(m, K2, price):
    if m.innovation_capacity is None:
        slack, branch = None, "unlimited"
    else:
        slack = m.innovation_capacity - K2
        branch = "slack" if slack > 0 else ("binding" if price > 0 else "threshold")
    return {
        "capacity_slack": slack,
        "capacity_binding": slack == 0,
        "capacity_branch": branch,
    }


def _row(m: Mix, planner: bool) -> dict:
    p = m.base
    s, K1, K2 = _allocation(m, planner)
    d, K = s / p.chi_s, (1 - s) / p.chi_c
    delta = p.N**p.theta * d**p.eta2 * K2 ** (1 - p.eta2)
    M = p.N + delta
    log_c = p.Gamma * math.log(M) + p.eta1 * math.log(d) + (1 - p.eta1) * math.log(K1)
    c = math.exp(log_c)
    privacy = -0.5 * p.phi * d**2
    shared = {
        "L_s": s,
        "L_c": 1 - s,
        "kappa": K2 / K,
        "d": d,
        "K_c": K,
        "K_c1": K1,
        "K_c2": K2,
        "delta_N": delta,
        "c": c,
        "log_c": log_c,
        "privacy": privacy,
        "W": log_c + privacy,
        "Y_v": d**p.eta1 * (K1 / M) ** (1 - p.eta1),
    }
    if planner:
        shadow = _permit(m, K2, p.Gamma * (delta / M) * (1 - p.eta2), (1 - p.eta1) * K2 / K1)
        return {**shared, **_face(m, K2, shadow), "shadow_value": shadow}

    _, b = dc.weights(p, "market")
    rates = m.subsidies
    qd, qp, qi = 1 - rates.data_purchase, 1 - rates.production_compute, 1 - rates.innovation_compute
    pi = c / (p.gamma * M)
    pd1, pd2 = b * p.eta1 * c / (qd * M * d), pi * delta * p.eta2 / (qd * d)
    pc = b * (1 - p.eta1) * c / (qp * K1)
    pd = c * p.phi * d / m.retained_share
    price = _permit(m, K2, pi * delta * (1 - p.eta2), qi * pc * K2)
    rent = _amount(price, K2)
    public_rent = _amount(m.public_rent_share, rent)
    private_rent = _amount(1 - m.public_rent_share, rent)
    data_revenue = _amount(pd, d)
    public_data = _amount(1 - m.household_data_share, data_revenue)
    data_tax = _amount(m.data_income_tax, m.household_data_share * data_revenue)
    bills = (pc * K1, pc * K2, (M * pd1 + pd2) * d)
    transfers = [_amount(getattr(rates, name), bill) for name, bill in zip(SUBSIDIES, bills)]
    subsidy = math.fsum(transfers)
    tax = math.fsum((subsidy, -data_tax, -public_data, -public_rent))
    return {
        **shared,
        **_face(m, K2, price),
        "p_v": M ** (1 / (p.gamma - 1)),
        "pi": pi,
        "p_D1": pd1,
        "p_D2": pd2,
        "p_Kc": pc,
        "p_d": pd,
        "w": pc / p.chi_c,
        "p_Kc1": qp * pc,
        "p_Kc2": qi * pc,
        "p_D1_net": qd * pd1,
        "p_D2_net": qd * pd2,
        "production_compute_bill": bills[0],
        "compute_bill": bills[1],
        "data_bill": bills[2],
        "production_payment": qp * pc * K1,
        "entrant_payment": qi * pc * K2,
        "data_payment": qd * bills[2],
        "production_subsidy": transfers[0],
        "innovation_subsidy": transfers[1],
        "data_subsidy": transfers[2],
        "subsidy": subsidy,
        "raw_data_revenue": data_revenue,
        "public_data_revenue": public_data,
        "data_tax": data_tax,
        "household_data_income": _amount(m.retained_share, data_revenue),
        "permit_price": price,
        "capacity_rent": rent,
        "public_rent": public_rent,
        "household_rent": private_rent,
        "gross_profit": M * pi,
        "entry_cost": qd * pd2 * d + qi * pc * K2 + rent,
        "household_profit": p.N * pi,
        "tax": tax,
        "government_balance": 0.0,
    }


def _verify(m: Mix, candidate: dict, planner: bool) -> dict:
    keys = PLANNER_FIELDS if planner else CANDIDATE_FIELDS
    fields(candidate, "candidate", keys, ("residual",))
    z = {k: dc.number(candidate[k], f"candidate.{k}") for k in keys if k not in _FACE}
    # Relative error can cease to be meaningful if both sides round to the
    # same subnormal payment or quantity. Reject that scale rather than certify it.
    if any(0 < abs(x) < float_info.min for x in z.values()):
        raise _range_error()
    p = m.base
    s, k, d, K = z["L_s"], z["kappa"], z["d"], z["K_c"]
    K1, K2, c, y, delta = (z[k] for k in ("K_c1", "K_c2", "c", "Y_v", "delta_N"))
    if not (0 < s < 1 and 0 < k < 1 and min(K1, K2, c, y, delta, K, d, z["L_c"]) > 0):
        raise SpecError(
            "invalid_candidate", "candidate", "Expected positive allocations with interior shares."
        )
    if not planner and (z["p_d"] < 0 or any(z[k] <= 0 for k in dc.PRICES if k != "p_d")):
        raise SpecError(
            "invalid_candidate", "candidate", "Expected strictly positive prices except p_d."
        )

    errors = {}

    def check(name, lhs, rhs, *, signed=False):
        if not (math.isfinite(lhs) and math.isfinite(rhs)):
            raise _range_error()
        scale = max(float(signed), abs(lhs), abs(rhs))
        errors[name] = lhs / scale - rhs / scale if scale else 0.0

    M = p.N + delta
    r = delta / M
    b = (p.gamma - 1) / p.gamma
    check("labor", s + z["L_c"], 1)
    check("storage", p.chi_s * d, s)
    check("compute", p.chi_c * K, z["L_c"])
    check("compute_split", K1 + K2, K)
    check("innovation_share", K2 / K, k)
    check("entry", delta, p.N**p.theta * d**p.eta2 * K2 ** (1 - p.eta2))
    if p.phi > 0 and -0.5 * p.phi * d**2 == 0:
        raise _range_error()
    check("production", y, d**p.eta1 * (K1 / M) ** (1 - p.eta1))
    check("ces", math.log(c), math.log(y) + math.log(M) / b, signed=True)
    check("log_consumption", z["log_c"], math.log(c), signed=True)
    check("privacy", z["privacy"], -0.5 * p.phi * d**2)
    check("welfare", z["W"], z["log_c"] + z["privacy"], signed=True)
    if planner:
        price = z["shadow_value"]
        check(
            "storage_foc",
            (p.eta1 + p.Gamma * r * p.eta2) / s,
            p.phi * d / p.chi_s + (1 - p.eta1) / (p.chi_c * K1),
        )
        marginal, cost = p.Gamma * r * (1 - p.eta2), (1 - p.eta1) * K2 / K1
    else:
        price = z["permit_price"]
        marginal, cost = z["pi"] * delta * (1 - p.eta2), z["p_Kc2"] * K2
        _accounts(m, z, check)
    check("innovation_foc", marginal, cost + price * K2)
    # The slack and the price must each have the right sign, even if their
    # product is tiny. An exact tie and a positive shadow are distinct cases.
    face = _face(m, K2, price)
    cap = m.innovation_capacity
    ok = (
        type(candidate["capacity_binding"]) is bool
        and candidate["capacity_binding"] == face["capacity_binding"]
        and candidate["capacity_branch"] == face["capacity_branch"]
        and price >= 0
        and (cap is None or K2 <= cap)
        and (not price or K2 == cap)
    )
    slack = candidate["capacity_slack"]
    if cap is None or slack is None:
        ok = ok and slack is face["capacity_slack"]
    else:
        check(
            "capacity_slack", dc.number(slack, "candidate.capacity_slack"), face["capacity_slack"]
        )
    if cap is not None and math.isclose(K2, cap, rel_tol=dc.TOL):
        spread = marginal - cost
        noise = _resolution(marginal, cost)
        ok = ok and (
            (price == 0 and abs(spread) <= noise)
            or (
                price > 0
                and spread > noise
                and abs(spread - price * K2) <= max(noise, dc.TOL * spread)
            )
        )
    errors["capacity_regime"] = 0.0 if ok else 1.0
    residual = max(map(abs, errors.values()))
    return {
        "valid": residual <= dc.TOL,
        "residual": residual,
        "tolerance": dc.TOL,
        "residuals": errors,
        "capacity_branch": face["capacity_branch"],
        "near_switch": cap is not None
        and math.isclose(K2, cap, rel_tol=dc.TOL)
        and abs(marginal - cost) <= dc.TOL * max(marginal, cost),
    }


def _accounts(m, z, check):
    """Check gross and net prices, physical purchases, rights and signed transfers."""
    p = m.base
    b = (p.gamma - 1) / p.gamma
    rates = m.subsidies
    d, c, y, delta, K1, K2 = (z[k] for k in ("d", "c", "Y_v", "delta_N", "K_c1", "K_c2"))
    M = p.N + delta
    pv, pi, p1, p2, pc, pd, w = (z[k] for k in dc.PRICES)
    n1, n2, pc1, pc2 = (z[k] for k in ("p_D1_net", "p_D2_net", "p_Kc1", "p_Kc2"))
    if pc * K2 == 0 or pi * delta == 0 or (p.phi and p.phi * d == 0):
        raise _range_error()
    check("final_demand", pv, (c / y) ** (1 / p.gamma))
    check("final_revenue", M * pv * y, c)
    check("line_profit", p.gamma * M * pi, c)
    check("profit_definition", pi + n1 * d + pc1 * K1 / M, pv * y)
    check("firm_data", n1 * d, b * pv * y * p.eta1)
    check("firm_compute", pc1 * K1 / M, b * pv * y * (1 - p.eta1))
    check("entrant_data", n2 * d, pi * delta * p.eta2)
    check("entrant_compute", pc2 * K2 + z["capacity_rent"], pi * delta * (1 - p.eta2))
    check("entry_cost", z["entry_cost"], n2 * d + z["entrant_payment"] + z["capacity_rent"])
    check("entry_profit", z["entry_cost"], pi * delta)
    check("processor_price", pc, w * p.chi_c)
    check("production_price", pc1, (1 - rates.production_compute) * pc)
    check("innovation_price", pc2, (1 - rates.innovation_compute) * pc)
    check("production_data_price", n1, (1 - rates.data_purchase) * p1)
    check("innovation_data_price", n2, (1 - rates.data_purchase) * p2)
    check("production_bill", z["production_compute_bill"], pc * K1)
    check("innovation_bill", z["compute_bill"], pc * K2)
    check("data_bill", z["data_bill"], (M * p1 + p2) * d)
    check("production_payment", z["production_payment"], pc1 * K1)
    check("entrant_payment", z["entrant_payment"], pc2 * K2)
    check("data_payment", z["data_payment"], (M * n1 + n2) * d)
    check(
        "production_subsidy",
        z["production_subsidy"],
        _amount(rates.production_compute, z["production_compute_bill"]),
    )
    check(
        "innovation_subsidy",
        z["innovation_subsidy"],
        _amount(rates.innovation_compute, z["compute_bill"]),
    )
    check("data_subsidy", z["data_subsidy"], _amount(rates.data_purchase, z["data_bill"]))
    check(
        "processor_receipts",
        z["production_payment"]
        + z["entrant_payment"]
        + z["production_subsidy"]
        + z["innovation_subsidy"],
        w * z["L_c"],
    )
    check("intermediary", z["data_payment"] + z["data_subsidy"], w * z["L_s"] + pd * d)
    check("data_supply", m.retained_share * pd / c, p.phi * d)
    revenue = z["raw_data_revenue"]
    check("raw_data_revenue", revenue, _amount(pd, d))
    check(
        "public_data_revenue",
        z["public_data_revenue"],
        _amount(1 - m.household_data_share, revenue),
    )
    check("data_tax", z["data_tax"], _amount(m.data_income_tax, m.household_data_share * revenue))
    check("household_data_income", z["household_data_income"], _amount(m.retained_share, revenue))
    check(
        "data_rights",
        z["household_data_income"] + z["data_tax"] + z["public_data_revenue"],
        revenue,
    )
    rent = z["capacity_rent"]
    check("permit_payment", rent, _amount(z["permit_price"], K2))
    check("public_rent", z["public_rent"], _amount(m.public_rent_share, rent))
    check("household_rent", z["household_rent"], _amount(1 - m.public_rent_share, rent))
    check("rent_distribution", z["household_rent"] + z["public_rent"], rent)
    check("gross_profit", z["gross_profit"], M * pi)
    check("household_profit", z["household_profit"], p.N * pi)
    check("profit_distribution", z["entry_cost"] + z["household_profit"], z["gross_profit"])
    check(
        "subsidy",
        z["subsidy"],
        math.fsum((z["production_subsidy"], z["innovation_subsidy"], z["data_subsidy"])),
    )
    check(
        "government_budget",
        z["tax"],
        math.fsum((z["subsidy"], -z["public_data_revenue"], -z["data_tax"], -z["public_rent"])),
    )
    check("government_balance", z["government_balance"], 0)
    check(
        "household_budget",
        c + z["tax"],
        w + z["household_profit"] + z["household_data_income"] + z["household_rent"],
    )


def verify(m: Mix, candidate: dict) -> dict:
    """Audit a market candidate without computing any optimum or benchmark."""
    try:
        return _verify(m, candidate, False)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def verify_planner(m: Mix, candidate: dict) -> dict:
    """Check physical feasibility and the constrained welfare KKT conditions."""
    try:
        return _verify(m, candidate, True)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def _checked(m: Mix, planner: bool):
    try:
        row = _row(m, planner)
        if any(isinstance(v, float) and not math.isfinite(v) for v in row.values()):
            raise _range_error()
        audit = verify_planner(m, row) if planner else verify(m, row)
        if not audit["valid"]:
            raise _range_error()
        return {**row, "residual": audit["residual"]}, audit
    except SpecError as exc:
        if exc.code in ("invalid_candidate", "invalid_number"):
            raise _range_error() from exc
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def solve_market(m: Mix) -> dict:
    return _checked(m, False)[0]


def solve_planner(m: Mix) -> dict:
    return _checked(m, True)[0]


def _compare(row, control, planner):
    changes = {
        f"delta_{k}": row[k] - control[k]
        for k in ("W", "d", "K_c2", "c", "tax", "subsidy", "capacity_rent")
    }
    gain = abs(control["d"] - planner["d"]) - abs(row["d"] - planner["d"])
    if not all(math.isfinite(x) for x in (*changes.values(), gain)):
        raise _range_error()
    minimum = min(changes["delta_W"], gain)
    tol = 1e-10
    return {
        **changes,
        "gap_gain": gain,
        "sign_tolerance": tol,
        "joint": True if minimum > tol else False if minimum < -tol else None,
    }


def solve(m: Mix) -> dict:
    """Recompute each comparator under the same physical cap."""
    row, checks = _checked(m, False)
    baseline, bcheck = _checked(m.baseline(), False)
    neutral, ncheck = _checked(m.neutral(), False)
    planner, pcheck = _checked(m, True)
    if any(z["W"] > planner["W"] + dc.TOL for z in (row, baseline, neutral)):
        raise _range_error()
    return {
        "status": "verified",
        "converged": True,
        "candidate": row,
        "checks": checks,
        "baseline": baseline,
        "neutral": neutral,
        "planner": planner,
        "reference_checks": {"baseline": bcheck, "neutral": ncheck, "planner": pcheck},
        "comparison": {
            "vs_baseline": _compare(row, baseline, planner),
            "vs_neutral": _compare(row, neutral, planner),
            "planner_minus_market": {k: planner[k] - row[k] for k in ("W", "d", "K_c2", "c")},
        },
    }
