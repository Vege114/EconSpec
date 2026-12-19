"""Two-period overlapping generations, saving and pay-as-you-go pensions.

Compare two permanent payroll tax rates from common inherited capital.
Report complete lifetimes, including retirement after the displayed horizon.
The verifier evaluates primitives and never solves the capital recursion.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from sys import float_info

from .model import NUMBER_PATTERN, SpecError, fields, rational

KIND = "olg.diamond"
MAX_PERIODS = 80
TOLERANCE = 1e-10
_CONTEXT = Context(prec=64)
REQUIRED = (
    "productivity",
    "alpha",
    "beta",
    "depreciation",
    "population_growth",
    "initial_capital",
    "payroll_tax",
)
PARAMETERS = (*REQUIRED, "baseline_tax")
_CASES = {"baseline": "baseline_tax", "policy": "payroll_tax"}
_POSITIVE = (
    "capital",
    "output",
    "wage",
    "rental",
    "gross_return",
    "saving",
    "young_consumption",
    "old_consumption",
    "next_capital",
    "next_wage",
    "next_gross_return",
    "retirement_consumption",
)
_NONNEGATIVE = ("contribution", "benefit", "next_benefit")
_STATE = (*_POSITIVE, *_NONNEGATIVE, "gross_investment", "net_investment", "W")
_CHANGES = ("capital", "output", "saving", "young_consumption", "retirement_consumption", "W")
_DELTA = (*(f"delta_{k}" for k in _CHANGES), "consumption_equivalent")
_OLD = ("delta_old_consumption", "delta_W", "consumption_equivalent")
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_TIME = {"type": "integer", "minimum": 0, "maximum": MAX_PERIODS - 1}


def _object(properties, required=None):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties if required is None else required),
        "additionalProperties": False,
    }


def _array(items):
    return {"type": "array", "minItems": 1, "maxItems": MAX_PERIODS, "items": items}


def _numbers(keys):
    return dict.fromkeys(keys, _NUMBER)


MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "periods": {"type": "integer", "minimum": 1, "maximum": MAX_PERIODS},
        "parameters": _object(_numbers(PARAMETERS), REQUIRED),
    }
)
_REGIME = _object(
    {
        "tax_rate": _NUMBER,
        "path": _array(_object({"t": _TIME, **_numbers(("workers", "retirees", *_STATE))})),
        "steady": _object(_numbers(_STATE)),
    }
)
CANDIDATE_SCHEMA = _object(
    {
        "baseline": _REGIME,
        "policy": _REGIME,
        "comparison": _object(
            {
                "initial_old": _object(_numbers(_OLD)),
                "cohorts": _array(_object({"birth": _TIME, **_numbers(_DELTA)})),
                "steady": _object(_numbers(_DELTA)),
            }
        ),
    }
)


@dataclass(frozen=True, slots=True)
class Economy:
    periods: int
    productivity: Fraction
    alpha: Fraction
    beta: Fraction
    depreciation: Fraction
    population_growth: Fraction
    initial_capital: Fraction
    payroll_tax: Fraction
    baseline_tax: Fraction = Fraction()

    def __post_init__(self):
        if type(self.periods) is not int or not 1 <= self.periods <= MAX_PERIODS:
            raise SpecError(
                "invalid_count", "model.periods", f"Use an integer from 1 to {MAX_PERIODS}."
            )
        for key in PARAMETERS:
            path = f"model.parameters.{key}"
            value = rational(getattr(self, key), path)
            if key == "alpha":
                valid, note = 0 < value < 1, "in (0,1)"
            elif key == "depreciation":
                valid, note = 0 <= value <= 1, "in [0,1]"
            elif key == "population_growth":
                valid, note = value > -1, "greater than -1"
            elif key in _CASES.values():
                valid, note = 0 <= value < 1, "in [0,1)"
            else:
                valid, note = value > 0, "positive"
            if not valid:
                raise SpecError("invalid_parameter", path, f"Use a value {note}.")
            object.__setattr__(self, key, value)

    def to_dict(self):
        return {
            "kind": KIND,
            "periods": self.periods,
            "parameters": {k: str(getattr(self, k)) for k in PARAMETERS},
        }


def parse(spec: dict) -> Economy:
    fields(spec, "model", ("kind", "parameters", "periods"))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    return Economy(
        spec["periods"],
        **fields(spec["parameters"], "model.parameters", REQUIRED, ("baseline_tax",)),
    )


_DIAMOND = "Diamond (1965), American Economic Review 55(5), 1127, 1130–1132, (1), (8)–(10)"
_PAYG = "MIT 14.451, OLG Handout, p. 11, with a wage-based contribution"
_MODEL = "EconSpec log utility, Cobb–Douglas technology and partial depreciation"
_COHORT = "EconSpec comparison at common inherited capital"


def compile_problem(m: Economy) -> dict:
    """Time-indexed templates apply separately to each tax case."""
    equations = []

    def row(key, expression, variables, source, active=True):
        equations.append(
            {
                "id": key,
                "expression": expression,
                "variables": variables.split(),
                "source": source,
                "used_for_closure": active,
            }
        )

    row("initial", "capital[0] = initial_capital", "capital", _COHORT)
    row("workers", "workers[t] = G^t", "workers", _DIAMOND)
    row("retirees", "G*retirees = workers", "retirees workers", _DIAMOND)
    row("output", "output = productivity*capital^alpha", "output capital", _MODEL)
    row("wage", "wage = (1-alpha)*output", "wage output", _DIAMOND)
    row("rental", "rental*capital = alpha*output", "rental capital output", _DIAMOND)
    row("profit", "output = wage + rental*capital", "output wage rental capital", _DIAMOND, False)
    row("gross_return", "gross_return = 1-depreciation+rental", "gross_return rental", _MODEL)
    row("contribution", "contribution = tax_rate*wage", "contribution wage", _PAYG)
    row("benefit", "benefit = G*contribution", "benefit contribution", _PAYG)
    row(
        "fund",
        "workers*contribution = retirees*benefit",
        "workers contribution retirees benefit",
        _PAYG,
        False,
    )
    row(
        "young_budget",
        "young_consumption+saving+contribution = wage",
        "young_consumption saving contribution wage",
        _PAYG,
    )
    row(
        "net_budget",
        "young_consumption+saving = (1-tax_rate)*w(capital)",
        "young_consumption saving capital",
        _PAYG,
        False,
    )
    row(
        "old_budget",
        "old_consumption = G*capital*gross_return+benefit",
        "old_consumption capital gross_return benefit",
        _PAYG,
    )
    row("accumulation", "saving = G*next_capital", "saving next_capital", _DIAMOND)
    row(
        "gross_investment",
        "gross_investment = saving-(1-depreciation)*capital",
        "gross_investment saving capital",
        _MODEL,
    )
    row(
        "net_investment",
        "net_investment = saving-capital",
        "net_investment saving capital",
        _MODEL,
    )
    row(
        "forward_wage",
        "next_wage = (1-alpha)*productivity*next_capital^alpha",
        "next_wage next_capital",
        _MODEL,
    )
    row(
        "forward_return",
        "next_gross_return = 1-depreciation+alpha*productivity*next_capital^(alpha-1)",
        "next_gross_return next_capital",
        _MODEL,
    )
    row("forward_benefit", "next_benefit = G*tax_rate*next_wage", "next_benefit next_wage", _PAYG)
    row(
        "retirement_budget",
        "retirement_consumption = saving*next_gross_return+next_benefit",
        "retirement_consumption saving next_gross_return next_benefit",
        _PAYG,
    )
    row(
        "lifetime_budget",
        "young_consumption+retirement_consumption/next_gross_return = (1-tax_rate)*wage+next_benefit/next_gross_return",
        "young_consumption retirement_consumption next_gross_return wage next_benefit",
        _PAYG,
        False,
    )
    row(
        "euler",
        "retirement_consumption = beta*next_gross_return*young_consumption",
        "retirement_consumption next_gross_return young_consumption",
        _MODEL,
    )
    row(
        "saving_euler",
        "R(x)*G*x+G*tax_rate*w(x) = beta*R(x)*((1-tax_rate)*w(capital)-G*x), x=next_capital",
        "capital next_capital",
        _MODEL,
        False,
    )
    row(
        "welfare",
        "W = log(young_consumption)+beta*log(retirement_consumption)",
        "W young_consumption retirement_consumption",
        _MODEL,
    )
    row(
        "resources",
        "young_consumption+old_consumption/G+G*next_capital = output+(1-depreciation)*capital",
        "young_consumption old_consumption next_capital output capital",
        _DIAMOND + " with partial depreciation",
        False,
    )
    row("link", "capital[t+1] = next_capital[t]", "capital next_capital", _DIAMOND)
    row(
        "cohort_link",
        "old_consumption[t+1] = retirement_consumption[t]",
        "old_consumption retirement_consumption",
        _PAYG,
        False,
    )
    row("stationarity", "next_capital = capital", "next_capital capital", _MODEL)
    row(
        "stationary_euler",
        "R(k)*G*k+G*tax_rate*w(k) = beta*R(k)*((1-tax_rate)*w(k)-G*k), k=capital",
        "capital",
        _MODEL,
        False,
    )
    return {
        "model": m.to_dict(),
        "numeraire": "current consumption good",
        "sources": [
            {"work": _DIAMOND, "url": "https://assets.aeaweb.org/asset-server/files/9443.pdf"},
            {
                "work": _PAYG,
                "url": "https://web.mit.edu/14.451/OldFiles/www/OLG_Handout.pdf#page=11",
            },
        ],
        "cases": _CASES.copy(),
        "indices": {
            "path": f"t = 0,...,{m.periods - 1}. Forward prices include t+1 for the last cohort.",
            "links": "Adjacent displayed dates only. Initial capital is common to the two cases.",
            "steady": "Use stationarity instead of initial and link conditions. Omit population levels and fund.",
        },
        "variables": {
            **dict.fromkeys((*_POSITIVE, "workers", "retirees"), "positive"),
            **dict.fromkeys(_NONNEGATIVE, "nonnegative"),
            "W": "real",
            "net_investment": "real",
            "gross_investment": "real",
        },
        "equations": equations,
        "reduced_system": [
            "G = 1+population_growth, B = (1-alpha)*productivity, D = alpha*productivity",
            "F(x) = x*(1+beta+tax_rate*B/(D+(1-depreciation)*x^(1-alpha)))",
            "G*F(next_capital) = beta*(1-tax_rate)*wage",
            "steady: z = capital^(1-alpha), z*(1+beta+tax_rate*B/(D+(1-depreciation)*z)) = beta*(1-tax_rate)*B/G",
        ],
        "comparison": {
            "delta_W": "Policy minus baseline utility for each birth date and separately in steady state.",
            "initial_old": "Previous consumption held fixed. delta_W = beta*log(policy_old/baseline_old).",
            "consumption_equivalent": "exp(delta_W/(1+beta))-1 for full lives, policy_old/baseline_old-1 for the initial old.",
        },
    }


def _range_error():
    return SpecError(
        "numeric_range",
        "model.parameters",
        "Cannot represent or verify the transition at these scales. Rescale or shorten the path.",
    )


def _decimal(q):
    return Decimal(q.numerator) / Decimal(q.denominator)


def _publish(value):
    if isinstance(value, dict):
        return {k: _publish(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_publish(v) for v in value]
    if isinstance(value, Decimal):
        result = float(value)
        if not math.isfinite(result) or (value and abs(result) < float_info.min):
            raise _range_error()
        return result
    return value


def _next_capital(rhs, alpha, beta, rental_scale, undepreciated, levy):
    """Solve the strictly increasing household/asset-market equation.

    rhs = beta*(1-tax)*wage/G and levy = tax*(1-alpha)*productivity.
    The interval follows from 0 <= levy/(D+q*x**(1-alpha)) <= levy/D.
    """
    c = 1 + beta
    low = rhs / (c + levy / rental_scale)
    high = rhs / c
    if not levy or not undepreciated:
        return low
    x = low
    for _ in range(120):
        term = undepreciated * x ** (1 - alpha)
        den = rental_scale + term
        residual = x * (c + levy / den) - rhs
        if abs(residual) <= Decimal("1e-46") * rhs:
            return x
        if residual > 0:
            high = x
        else:
            low = x
        derivative = c + levy * (rental_scale + alpha * term) / den**2
        trial = x - residual / derivative
        x = trial if low < trial < high else (low * high).sqrt()
    raise _range_error()


def _stationary(alpha, beta, B, D, q, G, tax):
    """Solve for z=k**(1-alpha), using the cancellation-safe positive root."""
    target = beta * (1 - tax) * B / G
    a = (1 + beta) * q
    b = (1 + beta) * D + tax * B - target * q
    c = target * D
    if not a:
        z = c / b
    else:
        disc = (b * b + 4 * a * c).sqrt()
        z = 2 * c / (b + disc) if b >= 0 else (disc - b) / (2 * a)
    return z ** (1 / (1 - alpha))


def _regime(m, rate):
    tax = _decimal(rate)
    A, alpha, beta = map(_decimal, (m.productivity, m.alpha, m.beta))
    q, G = 1 - _decimal(m.depreciation), 1 + _decimal(m.population_growth)
    B, D = (1 - alpha) * A, alpha * A

    def row(k, *, steady=False):
        y = A * k**alpha
        wage, rental = (1 - alpha) * y, alpha * y / k
        gross = q + rental
        contribution = tax * wage
        benefit = G * contribution
        net = (1 - tax) * wage
        next_k = k if steady else _next_capital(beta * net / G, alpha, beta, D, q, tax * B)
        future_output = A * next_k**alpha
        future_wage = (1 - alpha) * future_output
        future_return = q + alpha * future_output / next_k
        future_benefit = G * tax * future_wage
        saving = G * next_k
        young = (net + future_benefit / future_return) / (1 + beta)
        retirement = future_return * saving + future_benefit
        return {
            "capital": k,
            "output": y,
            "wage": wage,
            "rental": rental,
            "gross_return": gross,
            "contribution": contribution,
            "benefit": benefit,
            "saving": saving,
            "gross_investment": saving - q * k,
            "net_investment": saving - k,
            "young_consumption": young,
            "old_consumption": gross * G * k + benefit,
            "next_capital": next_k,
            "next_wage": future_wage,
            "next_gross_return": future_return,
            "next_benefit": future_benefit,
            "retirement_consumption": retirement,
            "W": young.ln() + beta * retirement.ln(),
        }

    capital = _decimal(m.initial_capital)
    workers = Decimal(1)
    path = []
    for t in range(m.periods):
        state = row(capital)
        path.append({"t": t, "workers": workers, "retirees": workers / G, **state})
        capital = state["next_capital"]
        workers *= G
    steady = row(_stationary(alpha, beta, B, D, q, G, tax), steady=True)
    # This policy label must identify the exact input even when both rates
    # round to the same JSON number (possibly 1, outside the model's domain).
    label = float(rate)
    return {
        "tax_rate": label if Fraction(str(label)) == rate else str(rate),
        "path": path,
        "steady": steady,
    }


def _difference(base, policy, m):
    beta = _decimal(m.beta)

    def cohort(x, y):
        delta = {f"delta_{k}": y[k] - x[k] for k in _CHANGES}
        delta["consumption_equivalent"] = (delta["delta_W"] / (1 + beta)).exp() - 1
        return delta

    old0 = base["path"][0]["old_consumption"]
    old1 = policy["path"][0]["old_consumption"]
    change = _decimal((1 + m.population_growth) * (m.payroll_tax - m.baseline_tax))
    old_change = change * base["path"][0]["wage"]
    return {
        "initial_old": {
            "delta_old_consumption": old_change,
            "delta_W": beta * (old1 / old0).ln(),
            "consumption_equivalent": old_change / old0,
        },
        "cohorts": [
            {"birth": t, **cohort(x, y)}
            for t, (x, y) in enumerate(zip(base["path"], policy["path"]))
        ],
        "steady": cohort(base["steady"], policy["steady"]),
    }


def solve(m: Economy) -> dict:
    """Simulate permanent policies and independently compute both steady states."""
    try:
        with localcontext(_CONTEXT):
            cases = {k: _regime(m, getattr(m, rate)) for k, rate in _CASES.items()}
            cases["comparison"] = _difference(cases["baseline"], cases["policy"], m)
            candidate = _publish(cases)
        checks = verify(m, candidate)
        if not checks["valid"]:
            raise _range_error()
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc
    return {"status": "verified", "converged": True, "candidate": candidate, "checks": checks}


def verify(m: Economy, candidate: dict) -> dict:
    """Audit both paths, their separate stationary values and all welfare changes.

    No transition root finder or stationary quadratic. The final cohort is
    checked at its own future prices and pension.
    """
    with localcontext(_CONTEXT):
        return _audit(m, candidate)


def _audit(m, candidate):
    fields(candidate, "candidate", (*_CASES, "comparison"))
    A, alpha, beta = map(_decimal, (m.productivity, m.alpha, m.beta))
    G = 1 + _decimal(m.population_growth)
    q = 1 - _decimal(m.depreciation)
    errors = {}

    def number(value, path):
        return _decimal(rational(value, path, digits=400))

    def check(key, left, right, *scales):
        scale = max(abs(left), abs(right), *map(abs, scales))
        errors[key] = float((left - right) / scale) if scale else 0.0

    def sequence(value, path):
        if not isinstance(value, list) or len(value) != m.periods:
            raise SpecError("invalid_length", path, f"Expected {m.periods} entries.")
        return value

    def values(raw, path, keys, *, index=None, t=None):
        fields(raw, path, keys + ((index,) if index else ()))
        if index and (type(raw[index]) is not int or raw[index] != t):
            raise SpecError("invalid_date", path + "." + index, f"Expected date {t}.")
        z = {k: number(raw[k], f"{path}.{k}") for k in keys}
        for k, v in z.items():
            if (k in (*_POSITIVE, "workers", "retirees") and v <= 0) or (
                k in _NONNEGATIVE and v < 0
            ):
                raise SpecError(
                    "invalid_candidate", f"{path}.{k}", "Check the sign of this quantity."
                )
        return z

    def state(z, path, tax, log_capital=None):
        k, y, w, r = z["capital"], z["output"], z["wage"], z["rental"]
        gross, tax_paid, benefit = z["gross_return"], z["contribution"], z["benefit"]
        cy, co, s = z["young_consumption"], z["old_consumption"], z["saving"]
        x, retirement = z["next_capital"], z["retirement_consumption"]
        fw, fr, fb = z["next_wage"], z["next_gross_return"], z["next_benefit"]
        check(path + ".output", y.ln() - A.ln() - alpha * k.ln(), 0, 1)
        check(path + ".wage", w, (1 - alpha) * y)
        check(path + ".rental", r * k, alpha * y)
        check(path + ".profit", y, w + r * k)
        check(path + ".gross_return", gross, q + r)
        check(path + ".contribution", tax_paid, tax * w)
        check(path + ".benefit", benefit, G * tax_paid)
        check(path + ".young_budget", cy + s + tax_paid, w)
        # Tax and wage may be indistinguishable at output precision.
        net = (1 - tax) * (1 - alpha) * (A.ln() + alpha * k.ln()).exp()
        check(path + ".net_budget", cy + s, net)
        check(path + ".old_budget", co, G * k * gross + benefit)
        check(path + ".accumulation", s, G * x)
        check(path + ".gross_investment", z["gross_investment"] + q * k, s, q * k)
        check(path + ".net_investment", z["net_investment"] + k, s, k)
        # Independently recover the future competitive prices from next capital.
        y_next = (A.ln() + alpha * x.ln()).exp()
        check(path + ".forward_wage", fw, (1 - alpha) * y_next)
        check(path + ".forward_return", fr * x, q * x + alpha * y_next)
        check(path + ".forward_benefit", fb, G * tax * fw)
        check(path + ".retirement_budget", retirement, fr * s + fb)
        check(path + ".lifetime_budget", cy + retirement / fr, (1 - tax) * w + fb / fr)
        check(path + ".euler", retirement, beta * fr * cy)
        # Consumption or benefits can dwarf saving. Rebuild both prices
        # from the reported capital stocks and scale by saving itself.
        R = q + alpha * y_next / x
        pension = G * tax * (1 - alpha) * y_next
        gap = R * G * x + pension - beta * R * (net - G * x)
        check(path + ".saving_euler", gap / (R * G * x * (1 + beta)), 0, 1)
        check(path + ".resources", cy + co / G + G * x, y + q * k)
        check(
            path + ".welfare",
            z["W"] / (1 + beta),
            (cy.ln() + beta * retirement.ln()) / (1 + beta),
            1,
        )
        # A rounded retirement quantity carries an error multiplied by beta
        # in utility. Recover the young consumption/saving ratio from the
        # reported future capital. Apply the budget once, without solving
        # for a price or feeding the corrected capital back into that ratio.
        ratio = (1 + pension / (R * G * x)) / beta
        log_share = ((1 - tax) * (1 - alpha) * A / (G * (1 + ratio))).ln()
        log_x = log_share / (1 - alpha) if log_capital is None else log_share + alpha * log_capital
        log_young = G.ln() + log_x + ratio.ln()
        rent_and_pension = (alpha + tax * (1 - alpha)) * A
        log_old = G.ln() + alpha * log_x + (q * ((1 - alpha) * log_x).exp() + rent_and_pension).ln()
        utility = log_young + beta * log_old
        check(path + ".utility_level", z["W"], utility, 1)
        return log_x, utility

    paths = {}
    steady = {}
    utilities = {}
    for case, parameter in _CASES.items():
        regime = fields(candidate[case], "candidate." + case, ("tax_rate", "path", "steady"))
        rate = getattr(m, parameter)
        tax = _decimal(rate)
        label = rational(regime["tax_rate"], "candidate." + case + ".tax_rate", digits=400)
        errors[case + ".tax_domain"] = float(not 0 <= label < 1)
        errors[case + ".tax_rate"] = float(label != rate)
        check(case + ".net_rate", _decimal(1 - label), _decimal(1 - rate))
        paths[case] = []
        utilities[case] = []
        log_capital = _decimal(m.initial_capital).ln()
        for t, raw in enumerate(sequence(regime["path"], "candidate." + case + ".path")):
            path = f"{case}.path[{t}]"
            z = values(raw, "candidate." + path, ("workers", "retirees", *_STATE), index="t", t=t)
            log_capital, utility = state(z, path, tax, log_capital)
            utilities[case].append(utility)
            check(path + ".workers", z["workers"], G**t)
            check(path + ".retirees", G * z["retirees"], z["workers"])
            check(path + ".fund", z["workers"] * z["contribution"], z["retirees"] * z["benefit"])
            if t == 0:
                check(path + ".initial", z["capital"], _decimal(m.initial_capital))
            else:
                prev = paths[case][-1]
                check(path + ".link", z["capital"], prev["next_capital"])
                check(path + ".cohort_link", z["old_consumption"], prev["retirement_consumption"])
                for name in ("wage", "gross_return", "benefit"):
                    check(path + ".link_" + name, z[name], prev["next_" + name])
            paths[case].append(z)
        path = case + ".steady"
        z = values(regime["steady"], "candidate." + path, _STATE)
        _, utility = state(z, path, tax)
        utilities[case].append(utility)
        check(path + ".stationarity", z["next_capital"], z["capital"])
        check(path + ".retirement", z["retirement_consumption"], z["old_consumption"])
        # Nearly linear production makes an ordinary fixed-point residual
        # uninformative about steady capital. Recompute prices from this k,
        # not the reported wages, and scale by the minimum slope in k^(1-alpha).
        k = z["capital"]
        output = (A.ln() + alpha * k.ln()).exp()
        gross = q + alpha * output / k
        wage = (1 - alpha) * output
        old = gross * G * k + G * tax * wage
        young = (1 - tax) * wage - G * k
        error = (old - beta * gross * young) / (gross * G * k * (1 + beta) * (1 - alpha))
        check(path + ".stationary_euler", error, 0, 1)
        steady[case] = z

    def welfare_change(path, z, utility_change, weight):
        if m.payroll_tax == m.baseline_tax:
            errors[path + ".identical_policy"] = float(any(z.values()))
        check(path + ".welfare", z["delta_W"], utility_change, 1)
        ce = z["consumption_equivalent"]
        if ce <= -1:
            errors[path + ".consumption_equivalent"] = 1.0
        else:
            check(path + ".consumption_equivalent", weight * (1 + ce).ln(), utility_change, 1)

    def cohort(x, y, z, path, t):
        for key in _CHANGES:
            delta = z["delta_" + key]
            check(path + ".delta_" + key, delta, y[key] - x[key], x[key], y[key])
        effect = (
            (y["young_consumption"] / x["young_consumption"]).ln()
            + beta * (y["retirement_consumption"] / x["retirement_consumption"]).ln()
        ) / (1 + beta)
        check(path + ".utility_ratio", z["delta_W"] / (1 + beta), effect, 1)
        change = utilities["policy"][t] - utilities["baseline"][t]
        welfare_change(path, z, change, 1 + beta)

    comp = fields(
        candidate["comparison"], "candidate.comparison", ("initial_old", "cohorts", "steady")
    )
    z = values(comp["initial_old"], "candidate.comparison.initial_old", _OLD)
    k0 = _decimal(m.initial_capital)
    output0 = A * (alpha * k0.ln()).exp()
    wage0 = (1 - alpha) * output0
    old0 = G * (q * k0 + alpha * output0 + _decimal(m.baseline_tax) * wage0)
    old_change = G * _decimal(m.payroll_tax - m.baseline_tax) * wage0
    check("comparison.initial_old.consumption", z["delta_old_consumption"], old_change)
    check("comparison.initial_old.ratio", z["consumption_equivalent"], old_change / old0)
    welfare_change("comparison.initial_old", z, beta * (1 + old_change / old0).ln(), beta)
    for t, raw in enumerate(sequence(comp["cohorts"], "candidate.comparison.cohorts")):
        path = f"comparison.cohorts[{t}]"
        z = values(raw, "candidate." + path, _DELTA, index="birth", t=t)
        cohort(paths["baseline"][t], paths["policy"][t], z, path, t)
    z = values(comp["steady"], "candidate.comparison.steady", _DELTA)
    cohort(steady["baseline"], steady["policy"], z, "comparison.steady", -1)
    residual = max(map(abs, errors.values()))
    return {
        "valid": residual <= TOLERANCE,
        "residual": residual,
        "tolerance": TOLERANCE,
        "residuals": errors,
    }
