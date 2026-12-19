"""Incidence of an innovation compute subsidy with heterogeneous data suppliers."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
from fractions import Fraction
from math import exp, fsum, hypot, isfinite, log, sqrt

from . import data_compute as dc
from . import policy
from .model import NAME_PATTERN, NUMBER_PATTERN, SpecError, fields, identifier, rational

KIND = "policy.households"
MAX_GROUPS = 16
MAX_ROOTS = 8
SIGN_TOL = 1e-10
SHARES = ("population", "labor_share", "profit_share", "tax_share")
HOUSEHOLD_FIELDS = ("c", "d", "W", "privacy", "labor_income", "profit", "tax", "data_income")
AGGREGATES = (*policy.CANDIDATE_FIELDS, "mean_log_c")
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}


def _object(properties):
    return {
        "type": "object",
        "required": list(properties),
        "properties": properties,
        "additionalProperties": False,
    }


MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "base": _object(
            {
                "kind": {"const": dc.KIND},
                "parameters": {
                    **_object(dict.fromkeys(dc.PARAMETERS, _NUMBER)),
                    "required": [],
                    "description": "Household phi values replace the reference calibration phi.",
                },
            }
        ),
        "rate": _NUMBER,
        "households": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_GROUPS,
            "items": _object(
                {
                    "id": {"type": "string", "pattern": NAME_PATTERN},
                    **dict.fromkeys((*SHARES, "phi"), _NUMBER),
                }
            ),
            "description": "Each share column sums to one. Population and per capita phi are positive.",
        },
    }
)
CANDIDATE_SCHEMA = _object(
    {
        **dict.fromkeys(AGGREGATES, _NUMBER),
        "households": {
            "type": "object",
            "additionalProperties": _object(dict.fromkeys(HOUSEHOLD_FIELDS, _NUMBER)),
        },
    }
)


@dataclass(frozen=True, slots=True)
class Household:
    id: str
    population: Fraction
    labor_share: Fraction
    profit_share: Fraction
    tax_share: Fraction
    phi: float

    def to_dict(self):
        # Exact shares keep thirds and other repeating decimals round-trippable.
        return {"id": self.id, **{k: str(getattr(self, k)) for k in SHARES}, "phi": self.phi}


@dataclass(frozen=True, slots=True)
class Economy:
    base: dc.Parameters
    rate: float
    households: tuple[Household, ...]

    def to_dict(self):
        return {
            "kind": KIND,
            "base": self.base.to_dict(),
            "rate": self.rate,
            "households": [h.to_dict() for h in self.households],
        }


def parse(raw: dict) -> Economy:
    fields(raw, "model", ("kind", "base", "rate", "households"))
    if raw["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    try:
        base = dc.parse_spec(raw["base"])
    except SpecError as exc:
        path = exc.path.replace("model", "model.base", 1)
        raise SpecError(exc.code, path, exc.message) from exc
    rate = dc.number(raw["rate"], "model.rate")
    if not 0 <= rate < 1:
        raise SpecError("invalid_rate", "model.rate", "Use a rate in [0, 1).")
    groups = raw["households"]
    if not isinstance(groups, list) or not 1 <= len(groups) <= MAX_GROUPS:
        raise SpecError("invalid_count", "model.households", f"Use 1–{MAX_GROUPS} groups.")
    households = []
    for i, item in enumerate(groups):
        path = f"model.households[{i}]"
        fields(item, path, ("id", *SHARES, "phi"))
        name = identifier(item["id"], path + ".id")
        if any(h.id == name for h in households):
            raise SpecError("duplicate_id", path + ".id", "Give each group a unique name.")
        shares = {}
        for key in SHARES:
            q = rational(item[key], path + "." + key)
            if not 0 <= q <= 1:
                raise SpecError("invalid_share", path + "." + key, "Use a group share in [0,1].")
            shares[key] = q
        if shares["population"] < Fraction(1, 10**8):
            raise SpecError("invalid_population", path + ".population", "Use at least 1e-8.")
        phi = dc.number(item["phi"], path + ".phi")
        if not 1e-8 <= phi <= 1e8:
            raise SpecError("invalid_parameter", path + ".phi", "Use phi in [1e-8,1e8].")
        households.append(Household(name, **shares, phi=phi))
    for key in SHARES:
        if sum(getattr(h, key) for h in households) != 1:
            raise SpecError(
                "share_sum", "model.households", f"{key} must sum exactly to 1. Try fractions."
            )
    return Economy(base, rate, tuple(households))


def compile_problem(m: Economy) -> dict:
    """Retain the original firm, innovation and government equations."""
    out = policy.compile_policy(m.base, m.rate)
    out.update(
        model=m.to_dict(),
        unknowns=[
            "L_s",
            "kappa",
            "p_d",
            *[f"{k}.{h.id}" for h in m.households for k in ("c", "d")],
        ],
        domain="0 <= rate < 1, 0 < L_s,kappa < 1, p_d > 0, c_i > 0, d_i > 0",
        derivation=[
            "Given storage labor, recover compute allocation, product entry and the wage.",
            "Recover the common data price from intermediary receipts less storage wages.",
            "Solve each price-taking household's budget and data FOC, then clear aggregate data.",
        ],
    )
    out["assumptions"].update(
        financing="Contemporaneous lump-sum tax. Each group takes its fixed tax bill as given.",
        ownership="Labor, net dividends N*pi and the tax are divided by distinct group shares.",
        welfare="W = sum_i n_i*(log(c_i) - phi_i*d_i^2/2). Individual allocations are per capita.",
        comparison="Same households and endowments at zero subsidy.",
        privacy="Only household phi enters. base.parameters.phi is reference metadata.",
    )
    out["definitions"].update(
        n_i="Population share of group i",
        phi_i="Per capita marginal privacy cost coefficient of group i",
        d_i="Per capita data supplied by group i",
        c_i="Per capita consumption of group i",
    )
    equations = out["equations"]
    equations["data"] = {
        "source": "Paper (11)–(12) with a common price for household data",
        "system": ["(M*p_D1+p_D2)*d = w*L_s + p_d*d", "d = sum_i n_i*d_i"],
    }
    equations["household"] = {
        "source": "Population-weighted extension of paper (1)–(3), (9), (13)",
        "system": [
            "gross_profit = M*pi",
            "household_profit = gross_profit - entry_cost = N*pi",
            "c + tax = w + household_profit + p_d*d",
            "c = sum_i n_i*c_i",
            "log_c = log(c)",
            "mean_log_c = sum_i n_i*log(c_i)",
            "privacy = sum_i n_i*privacy_i",
            "W = mean_log_c + privacy",
        ],
    }
    for i, h in enumerate(m.households):
        equations[f"household.{h.id}"] = {
            "source": f"model.households[{i}]",
            "group": h.to_dict(),
            "system": [
                "n_i*labor_income_i = labor_share_i*w",
                "n_i*profit_i = profit_share_i*household_profit",
                "n_i*tax_i = tax_share_i*tax",
                "data_income_i = p_d*d_i",
                "c_i + tax_i = labor_income_i + profit_i + data_income_i",
                "p_d/c_i = phi_i*d_i",
                "privacy_i = -phi_i*d_i^2/2",
                "W_i = log(c_i) + privacy_i",
            ],
        }
    out["zero_residuals"].update(
        labor_17_policy="(b*eta1+a*r*eta2)/s - p_d/(c*chi_s) - (b*(1-eta1)+a*r*h/q)/(1-s)",
        data_market="sum_i n_i*d_i - s/chi_s",
    )
    return out


def _range_error():
    return SpecError("numeric_range", "model", "Cannot resolve the interior household economy.")


def verify(m: Economy, candidate: dict) -> dict:
    """Recheck original choices, technology and settlements without solving any roots."""
    fields(candidate, "candidate", (*AGGREGATES, "households"))
    z = {k: dc.number(candidate[k], f"candidate.{k}") for k in AGGREGATES}
    groups = fields(
        candidate["households"], "candidate.households", tuple(h.id for h in m.households)
    )
    if min(z["p_d"], z["d"], z["c"]) <= 0:
        raise SpecError(
            "invalid_candidate", "candidate", "Require positive data price, data and consumption."
        )
    rows = {}
    for h in m.households:
        path = f"candidate.households.{h.id}"
        raw = fields(groups[h.id], path, HOUSEHOLD_FIELDS)
        row = {k: dc.number(raw[k], f"{path}.{k}") for k in HOUSEHOLD_FIELDS}
        if min(row["c"], row["d"]) <= 0:
            raise SpecError("invalid_candidate", path, "Require positive consumption and data.")
        rows[h.id] = row

    def total(key):
        return fsum(float(h.population) * rows[h.id][key] for h in m.households)

    def check(name, lhs, rhs, *, level=False):
        if not isfinite(lhs) or not isfinite(rhs):
            raise _range_error()
        scale = max(float(level), abs(lhs), abs(rhs))
        residuals[name] = lhs / scale - rhs / scale if scale else 0.0

    try:
        # The aggregate firm and fiscal checks use p_d/c in the wage equation.
        # Substitute that observed ratio for phi*d. Discard the representative
        # household identities and test their heterogeneous replacements below.
        phi = z["p_d"] / z["c"] / z["d"]
        aggregate = {k: z[k] for k in policy.CANDIDATE_FIELDS}
        aggregate["privacy"] = -0.5 * phi * z["d"] ** 2
        aggregate["W"] = z["log_c"] + aggregate["privacy"]
        shared = policy.verify(replace(m.base, phi=phi), m.rate, aggregate)
        residuals = {
            k: v
            for k, v in shared["residuals"].items()
            if k not in ("supply_3", "privacy", "welfare_13")
        }
        for h in m.households:
            row = rows[h.id]
            name = f"households.{h.id}."
            check(
                name + "labor_income",
                row["labor_income"],
                float(h.labor_share / h.population) * z["w"],
            )
            check(
                name + "profit",
                row["profit"],
                float(h.profit_share / h.population) * z["household_profit"],
            )
            check(name + "tax", row["tax"], float(h.tax_share / h.population) * z["tax"])
            check(name + "data_income", row["data_income"], z["p_d"] * row["d"])
            income = fsum([row["labor_income"], row["profit"], row["data_income"], -row["tax"]])
            check(name + "budget", row["c"], income)
            check(name + "supply", z["p_d"] / row["c"], h.phi * row["d"])
            check(name + "privacy", row["privacy"], -0.5 * h.phi * row["d"] ** 2)
            check(name + "welfare", row["W"], log(row["c"]) + row["privacy"], level=True)
        check("data_market", total("d"), z["d"])
        check("consumption_market", total("c"), z["c"])
        check("data_payments", total("data_income"), z["p_d"] * z["d"])
        check("labor_income", total("labor_income"), z["w"])
        check("dividends", total("profit"), z["household_profit"])
        check("tax_incidence", total("tax"), z["tax"])
        if m.rate and z["subsidy"] <= 0:
            residuals["positive_subsidy"] = 1.0
        check("privacy", total("privacy"), z["privacy"])
        weighted = fsum(float(h.population) * log(rows[h.id]["c"]) for h in m.households)
        check("mean_log_c", weighted, z["mean_log_c"], level=True)
        check("welfare", total("W"), z["W"], level=True)
        check("welfare_decomposition", z["mean_log_c"] + z["privacy"], z["W"], level=True)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc
    residual = max(map(abs, residuals.values()))
    return {
        "valid": residual <= dc.TOL,
        "residual": residual,
        "tolerance": dc.TOL,
        "residuals": residuals,
    }


def _firms(m: Economy, s: float):
    p = m.base
    a, b = dc.weights(p, "market")
    q = 1 - m.rate
    d, K = s / p.chi_s, (1 - s) / p.chi_c
    k = dc.conditional_kappa(p, s, a / q, b)
    if not 0 < k < 1:
        raise _range_error()
    delta = p.N**p.theta * d**p.eta2 * (k * K) ** (1 - p.eta2)
    r = delta / (p.N + delta)
    # Ratios to total consumption are sufficient for household decisions.
    wage = (b * (1 - p.eta1) + a * r * (1 - p.eta2) / q) / (1 - s)
    price = fsum((b * p.eta1, a * r * p.eta2, -wage * s)) / d
    if not all(map(isfinite, (delta, wage, price))) or delta <= 0:
        raise _range_error()
    return d, K, k, delta, wage, price


def _price_limit(m: Economy) -> float:
    """The price-zero endpoint satisfies the homogeneous zero-privacy equations."""

    def price(s):
        if s == 0 or s == 1:
            return 1.0 if s == 0 else -1.0
        return _firms(m, s)[-1]

    return dc.bisect_zero(price, 0, 1)


def _allocation(m: Economy, s: float, *, full=False):
    """For a fixed storage share return excess data supply or the full candidate."""
    p = m.base
    d, K, k, delta, wage, price = _firms(m, s)
    if not price > 0:
        raise _range_error()
    M, K1, K2 = p.N + delta, (1 - k) * K, k * K
    dividends = p.N / M / p.gamma
    tax = m.rate * wage * p.chi_c * K2
    choices = {}
    for h in m.households:
        labor = float(h.labor_share / h.population) * wage
        profit = float(h.profit_share / h.population) * dividends
        bill = float(h.tax_share / h.population) * tax
        cash = fsum((labor, profit, -bill))
        disc = hypot(cash, 2 * price / sqrt(h.phi))
        # Stable positive root even for negative income before selling data.
        if cash >= 0:
            consumption = (cash + disc) / 2
            data = price / (h.phi * consumption)
        else:
            data = (disc - cash) / (2 * price)
            consumption = price / (h.phi * data)
        choices[h.id] = (data, consumption, labor, profit, bill)
    if not full:
        excess = fsum(float(h.population) * choices[h.id][0] for h in m.households) - d
        if not isfinite(excess):
            raise _range_error()
        return excess
    _, b = dc.weights(p, "market")
    log_c = p.Gamma * log(M) + p.eta1 * log(d) + (1 - p.eta1) * log(K1)
    c = exp(log_c)
    w, pd, pi = wage * c, price * c, c / (p.gamma * M)
    pc = w * p.chi_c
    p2 = pi * delta * p.eta2 / d
    net = (1 - m.rate) * pc
    if m.rate and not tax * c:
        raise _range_error()
    rows = {}
    for h in m.households:
        data, consumption, labor, profit, bill = choices[h.id]
        privacy = -0.5 * h.phi * data**2
        rows[h.id] = {
            "c": consumption * c,
            "d": data,
            "W": log(consumption * c) + privacy,
            "privacy": privacy,
            "labor_income": labor * c,
            "profit": profit * c,
            "tax": bill * c,
            "data_income": pd * data,
        }
    privacy = fsum(float(h.population) * rows[h.id]["privacy"] for h in m.households)
    mean_log_c = fsum(float(h.population) * log(rows[h.id]["c"]) for h in m.households)
    return {
        "L_s": s,
        "L_c": 1 - s,
        "kappa": k,
        "d": d,
        "K_c": K,
        "K_c1": K1,
        "K_c2": K2,
        "delta_N": delta,
        "c": c,
        "log_c": log_c,
        "privacy": privacy,
        "W": mean_log_c + privacy,
        "mean_log_c": mean_log_c,
        "Y_v": d**p.eta1 * (K1 / M) ** (1 - p.eta1),
        "p_v": M ** (1 / (p.gamma - 1)),
        "pi": pi,
        "p_D1": b * p.eta1 * c / (M * d),
        "p_D2": p2,
        "p_Kc": pc,
        "w": w,
        "p_d": pd,
        "rate": m.rate,
        "p_Kc1": pc,
        "p_Kc2": net,
        "production_payment": pc * K1,
        "production_subsidy": 0.0,
        "compute_bill": pc * K2,
        "entrant_payment": net * K2,
        "subsidy": tax * c,
        "tax": tax * c,
        "government_balance": 0.0,
        "gross_profit": M * pi,
        "entry_cost": p2 * d + net * K2,
        "household_profit": p.N * pi,
        "households": rows,
    }


def _market(m: Economy) -> dict:
    # Refine the ends of the positive-price range. Never interpolate across
    # failed evaluations or silently select one of several observed roots.
    grid = {i / 256 for i in range(1, 256)}
    for i in range(9, 41):
        grid.update((2.0**-i, 1 - 2.0**-i))
    roots, failures = [], []
    report = {
        "method": "storage_grid_bisection",
        "scope": "interior_sign_changes_and_sampled_zeros",
        "uniqueness": "not_proved",
        "samples": 0,
        "roots": [],
        "failed_samples": 0,
        "unresolved_brackets": 0,
    }
    try:
        upper = _price_limit(m)
        report["zero_price_endpoint"] = upper
    except (ArithmeticError, ValueError) as exc:
        upper = None
        failures.append(exc)
    previous = None
    for t in sorted(grid) if upper else ():
        s = upper * t
        report["samples"] += 1
        try:
            gap = _allocation(m, s)
        except (ArithmeticError, ValueError) as exc:
            report["failed_samples"] += 1
            failures.append(exc)
            previous = None
            continue
        start = previous
        previous = s, gap
        if gap != 0 and (start is None or start[1] == 0 or (start[1] > 0) == (gap > 0)):
            continue
        lo = s if gap == 0 else start[0]
        try:
            root = s if lo == s else dc.bisect_zero(lambda x: _allocation(m, x), lo, s)
            candidate = _allocation(m, root, full=True)
            checks = verify(m, candidate)
            if not checks["valid"]:
                raise SpecError(
                    "invalid_equilibrium", "candidate", "Independent verification failed."
                )
            roots.append({"candidate": candidate, "checks": checks})
            report["roots"].append({"lower": lo, "upper": s, "L_s": root})
            if len(roots) == MAX_ROOTS:
                report["truncated"] = True
                break
        except (ArithmeticError, ValueError) as exc:
            report["unresolved_brackets"] += 1
            failures.append(exc)
    report["roots_found"] = len(roots)
    if failures:
        exc = failures[0]
        report["first_error"] = (exc if isinstance(exc, SpecError) else _range_error()).to_dict()
    if len(roots) == 1 and not failures:
        return {"status": "equilibrium", "converged": True, "solver": report, **roots[0]}
    status = "multiple_equilibria" if len(roots) > 1 else "not_converged"
    return {
        "status": status,
        "converged": False,
        "solver": report,
        "equilibria": roots,
        "candidate": None,
        "checks": {"valid": False, "reason": status},
    }


def _comparison(m: Economy, base, policy_row):
    rows, gainers, losers = {}, [], []
    for h in m.households:
        before, after = base["households"][h.id], policy_row["households"][h.id]
        changes = {"delta_" + k: after[k] - before[k] for k in HOUSEHOLD_FIELDS}
        changes["weighted_delta_W"] = float(h.population) * changes["delta_W"]
        rows[h.id] = changes
        if changes["delta_W"] > SIGN_TOL:
            gainers.append(h.id)
        elif changes["delta_W"] < -SIGN_TOL:
            losers.append(h.id)
    return {
        "delta_c": policy_row["c"] - base["c"],
        "delta_d": policy_row["d"] - base["d"],
        "delta_W": policy_row["W"] - base["W"],
        "sign_tolerance": SIGN_TOL,
        "gainers": gainers,
        "losers": losers,
        "households": rows,
    }


def solve(m: Economy) -> dict:
    """Compute incidence only when each regime has a single verified sampled root."""
    result = _market(m)
    baseline = _market(replace(m, rate=0.0)) if m.rate else deepcopy(result)
    comparison = None
    if result["converged"] and baseline["converged"]:
        comparison = _comparison(m, baseline["candidate"], result["candidate"])
    return {**result, "baseline": baseline, "comparison": comparison}
