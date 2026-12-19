"""Infinite-horizon knowledge investment with a priced stock and a spillover.

An original EconSpec model, separate from the appendix-IV growth diagnostic.
Households take prices, aggregate knowledge and lump-sum taxes as given.
The last regime is on a balanced growth path, including its full utility tail.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    Subnormal,
    Underflow,
    localcontext,
)
from fractions import Fraction
from sys import float_info

from .model import NUMBER_PATTERN, SpecError, fields, rational

KIND = "growth.knowledge_compute"
PARAMETERS = (
    "beta",
    "sigma",
    "alpha",
    "productivity",
    "innovation_efficiency",
    "depreciation",
    "initial_knowledge",
)
TIMINGS = ("announced_temporary", "permanent", "temporary", "announced")
REFERENCES = ("baseline", "permanent", "temporary", "announced", "corrective")
BRANCHES = ("active", "idle")
MAX_PERIODS = 80
TOL = Decimal("1e-9")
# Use extra precision around sigma=1, and for the difference between gross
# growth and the survival rate at the investment threshold.
_CONTEXT = Context(
    prec=110,
    Emin=-99999,
    Emax=99999,
    rounding=ROUND_HALF_EVEN,
    traps=[DivisionByZero, InvalidOperation, Overflow, Subnormal, Underflow],
)
_ONE, _ZERO = Decimal(1), Decimal(0)
_MIN_SEPARATION = Decimal("1e-75")

_POS = (
    "knowledge",
    "next_knowledge",
    "output",
    "consumption",
    "asset_price",
    "wage",
    "rental",
    "gross_return",
    "knowledge_factor",
    "consumption_factor",
)
_NONNEG = ("rate", "innovation_compute", "new_knowledge", "compute_payment", "subsidy", "tax")
_SIGNED = ("government_balance", "utility", "continuation")
_TAIL_POS = ("growth_factor", "consumption_ratio", "asset_price", "discount_ratio")
_TAIL_NONNEG = ("rate", "investment_share")
LEVELS = frozenset(
    (
        *_POS,
        *_NONNEG,
        *_TAIL_POS,
        *_TAIL_NONNEG,
        "equivalent_consumption",
        "government_balance",
        "long_run_growth",
    )
)
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_BRANCH = {"enum": list(BRANCHES)}
_TIME = {"type": "integer", "minimum": 0, "maximum": MAX_PERIODS - 1}


def _object(props, required=None):
    return {
        "type": "object",
        "properties": props,
        "required": list(props if required is None else required),
        "additionalProperties": False,
    }


MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "parameters": _object(dict.fromkeys(PARAMETERS, _NUMBER)),
        "policy": _object(
            {
                "rate": _NUMBER,
                "delay": _TIME,
                "duration": {"type": "integer", "minimum": 1, "maximum": MAX_PERIODS - 1},
                "timing": {"enum": list(TIMINGS)},
            },
            ("rate", "delay", "duration"),
        ),
        "periods": {"type": "integer", "minimum": 2, "maximum": MAX_PERIODS},
        "source": {"type": "string", "minLength": 1, "maxLength": 500},
    },
    ("kind", "parameters", "policy", "periods"),
)
_ROW_SCHEMA = _object(
    {"t": _TIME, "branch": _BRANCH, **dict.fromkeys((*_POS, *_NONNEG, *_SIGNED), _NUMBER)}
)
_TAIL_SCHEMA = _object(
    {"start": _TIME, "branch": _BRANCH, **dict.fromkeys((*_TAIL_POS, *_TAIL_NONNEG), _NUMBER)}
)
CANDIDATE_FIELDS = ("path", "tail", "W", "long_run_growth", "equivalent_consumption")
CANDIDATE_SCHEMA = _object(
    {
        "path": {"type": "array", "minItems": 2, "maxItems": MAX_PERIODS, "items": _ROW_SCHEMA},
        "tail": _TAIL_SCHEMA,
        "W": _NUMBER,
        "long_run_growth": _NUMBER,
        "equivalent_consumption": _NUMBER,
        "residual": _NUMBER,
    },
    CANDIDATE_FIELDS,
)


def _range_error():
    return SpecError(
        "numeric_range",
        "model.parameters",
        "The path or utility tail cannot be represented reliably. "
        "Rescale quantities or move away from extreme returns or discounting.",
    )


def _integer(value, path, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise SpecError("invalid_period", path, f"Use an integer from {lo} to {hi}.")
    return value


@dataclass(frozen=True, slots=True)
class Growth:
    beta: Fraction
    sigma: Fraction
    alpha: Fraction
    productivity: Fraction
    innovation_efficiency: Fraction
    depreciation: Fraction
    initial_knowledge: Fraction
    rate: Fraction
    delay: int
    duration: int
    timing: str
    periods: int
    source: str = ""

    def to_dict(self):
        return {
            "kind": KIND,
            "parameters": {key: str(getattr(self, key)) for key in PARAMETERS},
            "policy": {
                "rate": str(self.rate),
                "delay": self.delay,
                "duration": self.duration,
                "timing": self.timing,
            },
            "periods": self.periods,
            **({"source": self.source} if self.source else {}),
        }

    def reference(self, name):
        if name == "baseline":
            return replace(self, timing="permanent", rate=Fraction(0))
        if name == "corrective":
            return replace(self, timing="permanent", rate=1 - self.alpha)
        if name not in REFERENCES:
            raise SpecError("invalid_timing", "model.policy.timing", f"Choose from {REFERENCES}.")
        return replace(self, timing=name)

    @property
    def first(self):
        return self.delay if self.timing in ("announced", "announced_temporary") else 0

    @property
    def temporary(self):
        return self.timing in ("temporary", "announced_temporary")

    @property
    def tail_start(self):
        return self.first + (self.duration if self.temporary else 0) if self.rate else 0

    def rate_at(self, t):
        active = t >= self.first and (not self.temporary or t < self.first + self.duration)
        return self.rate if active else Fraction(0)


def parse(spec: dict) -> Growth:
    fields(spec, "model", ("kind", "parameters", "policy", "periods"), ("source",))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    raw = fields(spec["parameters"], "model.parameters", PARAMETERS)
    args = {}
    for key in PARAMETERS:
        path = "model.parameters." + key
        q = rational(raw[key], path, digits=40)
        if key in ("alpha", "beta"):
            valid, hint = 0 < q < 1, "strictly between zero and one"
        elif key == "depreciation":
            valid, hint = 0 <= q <= 1, "in [0, 1]"
        else:
            valid, hint = q > 0, "positive"
        if not valid:
            raise SpecError("invalid_parameter", path, f"{key} must be {hint}.")
        args[key] = q
    plan = fields(spec["policy"], "model.policy", ("rate", "delay", "duration"), ("timing",))
    rate = rational(plan["rate"], "model.policy.rate", digits=40)
    if not 0 <= rate < 1:
        raise SpecError("invalid_rate", "model.policy.rate", "Use a subsidy in [0, 1).")
    timing = plan.get("timing", TIMINGS[0])
    if timing not in TIMINGS:
        raise SpecError("invalid_timing", "model.policy.timing", f"Choose from {TIMINGS}.")
    delay = _integer(plan["delay"], "model.policy.delay", 0, MAX_PERIODS - 1)
    duration = _integer(plan["duration"], "model.policy.duration", 1, MAX_PERIODS - 1)
    periods = _integer(spec["periods"], "model.periods", 2, MAX_PERIODS)
    last_switch = delay + duration if timing == "announced_temporary" else max(delay, duration)
    if periods <= last_switch:
        raise SpecError(
            "short_path",
            "model.periods",
            "Include the final policy switch for the selected timing and each comparison.",
        )
    source = spec.get("source", "")
    if (
        not isinstance(source, str)
        or ("source" in spec and not source.strip())
        or len(source) > 500
    ):
        raise SpecError("invalid_source", "model.source", "Provide 1–500 characters.")
    return Growth(
        **args,
        rate=rate,
        delay=delay,
        duration=duration,
        timing=timing,
        periods=periods,
        source=source,
    )


# Indexed primitive equations. The displayed window never imposes zero terminal assets.
_EQUATIONS = (
    ("initial", "K[0] = initial_knowledge", ["knowledge"]),
    ("production", "Y = A*k^alpha*(Kbar*L)^(1-alpha), k=Kbar=K, L=1", ["knowledge", "output"]),
    ("capital_demand", "r*K = alpha*Y", ["rental", "knowledge", "output"]),
    ("labor_demand", "w = (1-alpha)*Y", ["wage", "output"]),
    ("compute", "payment = (1-rate)*I", ["compute_payment", "rate", "innovation_compute"]),
    ("innovation", "Z = xi*I", ["new_knowledge", "innovation_compute"]),
    (
        "free_entry",
        "0 <= I perpendicular to 1-rate-xi*p >= 0",
        ["innovation_compute", "rate", "asset_price"],
    ),
    ("accumulation", "K' = omega*K + Z", ["knowledge", "next_knowledge", "new_knowledge"]),
    ("subsidy", "subsidy = rate*I", ["subsidy", "rate", "innovation_compute"]),
    ("government", "tax = subsidy", ["tax", "subsidy"]),
    ("balance", "government_balance = tax - subsidy", ["government_balance", "tax", "subsidy"]),
    (
        "household",
        "C + tax + p*K' = w + (r+omega*p)*K",
        ["consumption", "tax", "asset_price", "next_knowledge", "wage", "rental", "knowledge"],
    ),
    (
        "euler",
        "p*C^(-sigma) = beta*(r'+omega*p')*(C')^(-sigma)",
        ["asset_price", "consumption", "rental"],
    ),
    ("utility", "u = log C if sigma=1, else (C^(1-sigma)-1)/(1-sigma)", ["utility", "consumption"]),
    ("continuation", "V = u + beta*V'", ["utility", "continuation"]),
    ("return", "gross_return*p = r'+omega*p'", ["gross_return", "asset_price", "rental"]),
    (
        "knowledge_factor",
        "knowledge_factor*K = K'",
        ["knowledge_factor", "knowledge", "next_knowledge"],
    ),
    ("consumption_factor", "consumption_factor*C = C'", ["consumption_factor", "consumption"]),
    (
        "balanced_tail",
        "C'/C = K'/K = g, p'=p, beta*g^(1-sigma)<1",
        ["consumption_factor", "knowledge_factor", "asset_price"],
    ),
)
_AUDITS = (
    ("output_market", "C + I = Y", ["consumption", "innovation_compute", "output"]),
    ("research_profit", "p*Z = payment", ["asset_price", "new_knowledge", "compute_payment"]),
    ("firm_profit", "w + r*K = Y", ["wage", "rental", "knowledge", "output"]),
    (
        "transversality",
        "lim beta^t*C^(-sigma)*p*K' = 0",
        ["asset_price", "consumption", "next_knowledge"],
    ),
)


def compile_problem(m: Growth) -> dict:
    return {
        "kind": KIND,
        "model_origin": "original_extension",
        "source": m.source or "EconSpec illustrative knowledge economy",
        "parameters": m.to_dict()["parameters"],
        "policy": m.to_dict()["policy"],
        "numeraire": "one unit of final output, also the gross price of one compute unit",
        "horizon": "infinite, perfect foresight from date zero",
        "objective": "maximize sum_t beta^t * u(C[t]) over consumption and nonnegative patent holdings",
        "display_periods": m.periods,
        "tail_start": m.tail_start,
        "policy_path": [str(m.rate_at(t)) for t in range(m.periods)],
        "assumptions": [
            "A continuum of price-taking households treats aggregate knowledge, prices and lump-sum taxes as given.",
            "Each household supplies one unit of labor. Patent rights are tradable and holdings are nonnegative.",
            "New patents first earn rents next period. Used patents can trade below replacement cost.",
            "The stationary policy tail follows a balanced growth path and satisfies transversality.",
        ],
        "definitions": {
            "K": "knowledge at the start of a period",
            "Kbar": "economy-wide knowledge per worker",
            "Z": "new_knowledge",
            "I": "innovation_compute",
            "C": "consumption",
            "Y": "output",
            "w": "wage",
            "r": "rental per patent",
            "p": "ex-dividend asset_price",
            "omega": "1-depreciation",
            "xi": "innovation_efficiency",
            "A": "productivity",
            "M": "omega+xi*A",
            "prime": "next date",
        },
        "variables": {
            **dict.fromkeys(_POS, "positive"),
            **dict.fromkeys(_NONNEG, "nonnegative"),
            **dict.fromkeys(_SIGNED, "real"),
        },
        "equations": [
            {
                "id": key,
                "expression": expr,
                "variables": variables,
                "used_for_closure": (key, expr, variables) in _EQUATIONS,
                "source": "EconSpec knowledge economy, docs/knowledge-growth.md",
            }
            for key, expr, variables in (*_EQUATIONS, *_AUDITS)
        ],
        "reduced_system": {
            "method": "balanced_growth_tail_then_backward_induction",
            "terminal_growth": "max(omega, (beta*(omega+alpha*A*xi/(1-rate)))^(1/sigma))",
            "finite_conditions": ["0 < g < M", "beta*g^(1-sigma) < 1"],
            "backward_step": "x=C/K. At the replacement cost, x=M*x'/(consumption_factor+xi*x'). If x>A, set I=0 and recover p from Euler.",
            "corrective_rate": str(1 - m.alpha),
        },
    }


def _d(q: Fraction) -> Decimal:
    return Decimal(q.numerator) / q.denominator


@dataclass(frozen=True, slots=True)
class _Technology:
    beta: Decimal
    sigma: Decimal
    alpha: Decimal
    A: Decimal
    xi: Decimal
    omega: Decimal

    @property
    def rent(self):
        return self.alpha * self.A

    @property
    def M(self):
        return self.omega + self.xi * self.A


def _technology(m):
    return _Technology(
        _d(m.beta),
        _d(m.sigma),
        _d(m.alpha),
        _d(m.productivity),
        _d(m.innovation_efficiency),
        _d(1 - m.depreciation),
    )


@dataclass(frozen=True, slots=True)
class _State:
    """Consumption and compute per unit of beginning-of-period knowledge."""

    x: Decimal
    i: Decimal
    price: Decimal

    @property
    def branch(self):
        return "active" if self.i else "idle"


def _private_return(m):
    subsidy = m.rate_at(m.tail_start)
    return 1 - m.depreciation + m.alpha * m.productivity * m.innovation_efficiency / (1 - subsidy)


def _tail_conditions(m):
    """Compare beta*R with M^sigma, R^sigma and omega^sigma before rounding g."""
    omega = 1 - m.depreciation
    output = m.productivity * m.innovation_efficiency
    private = _private_return(m)
    discounted = m.beta * private
    num, den = m.sigma.numerator, m.sigma.denominator

    def compare(base):
        if base in (0, 1):
            return discounted - base
        # Preserve exact equalities at resource, utility and investment
        # thresholds without accepting unbounded integer exponentiation.
        if max(num, den) <= 64:
            return discounted**den - base**num
        left, right = _d(discounted).ln(), _d(m.sigma) * _d(base).ln()
        if abs(left - right) <= Decimal("1e-55") * max(_ONE, abs(left), abs(right)):
            raise _range_error()
        return left - right

    return compare(omega + output) < 0, compare(private) < 0, compare(omega) > 0


def _steady(p, m):
    rate = m.rate_at(m.tail_start)
    resources, finite, active = _tail_conditions(m)
    if not resources:
        raise SpecError(
            "nonpositive_consumption",
            "model.policy.rate",
            f"At permanent rate {rate}, the balanced growth path requires all output or more for investment.",
        )
    if not finite:
        raise SpecError(
            "divergent_welfare",
            "model.parameters",
            f"At permanent rate {rate}, beta*g^(1-sigma) must be below one for a finite utility tail.",
        )
    cap = _d((1 - rate) / m.innovation_efficiency)
    if active:
        # Exact multiplication before conversion keeps beta*R=1 stationary.
        growth = _d(m.beta * _private_return(m)) ** (_ONE / p.sigma)
        if not p.omega < growth < p.M:
            raise _range_error()
        investment = (growth - p.omega) / p.xi
        state = _State(p.A - investment, investment, cap)
    else:
        growth = p.omega
        # No new patents are issued. The old ones have a discounted rental value.
        price = p.beta * p.rent / (growth**p.sigma - p.beta * growth)
        state = _State(p.A, _ZERO, price)
    ratio = p.beta * growth ** (_ONE - p.sigma)
    if ratio >= 1:
        raise _range_error()
    return state, growth, ratio


def _previous(p, rate, future):
    cap = _d(1 - rate) / p.xi
    discounted = p.beta * (p.rent + p.omega * future.price)
    growth_c = (discounted / cap) ** (_ONE / p.sigma)
    surplus = p.A * growth_c - p.omega * future.x
    if surplus > 0:
        denominator = growth_c + p.xi * future.x
        return _State(p.M * future.x / denominator, surplus / denominator, cap)
    # Secondary-market prices can adjust even when physical investment cannot.
    idle_ratio = p.omega * future.x / p.A
    return _State(p.A, _ZERO, discounted / idle_ratio**p.sigma)


def _utility(c, sigma):
    if sigma == 1:
        return c.ln()
    return (c ** (_ONE - sigma) - 1) / (_ONE - sigma)


def _tail_value(c, p, g, ratio):
    if p.sigma == 1:
        return c.ln() / (1 - p.beta) + p.beta * g.ln() / (1 - p.beta) ** 2
    return (c ** (1 - p.sigma) / (1 - ratio) - 1 / (1 - p.beta)) / (1 - p.sigma)


def _portable(x):
    if isinstance(x, dict):
        return {k: _portable(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_portable(v) for v in x]
    if isinstance(x, Decimal):
        v = float(x)
        if not math.isfinite(v) or (x and abs(v) < float_info.min):
            raise _range_error()
        return v
    return x


def _path(m):
    p = _technology(m)
    T = m.tail_start
    steady, g, ratio = _steady(p, m)
    states = [steady] * m.periods
    for t in range(T - 1, -1, -1):
        states[t] = _previous(p, m.rate_at(t), states[t + 1])
    tail = {
        "start": T,
        "branch": steady.branch,
        "rate": _d(m.rate_at(T)),
        "growth_factor": g,
        "consumption_ratio": steady.x,
        "investment_share": steady.i / p.A,
        "asset_price": steady.price,
        "discount_ratio": ratio,
    }

    K = _d(m.initial_knowledge)
    path = []
    for t, state in enumerate(states):
        future = states[t + 1] if t + 1 < m.periods else steady
        rate = _d(m.rate_at(t))
        C, I = state.x * K, state.i * K
        Z = p.xi * I
        next_K = p.omega * K + Z
        path.append(
            {
                "t": t,
                "branch": state.branch,
                "rate": rate,
                "knowledge": K,
                "next_knowledge": next_K,
                "output": p.A * K,
                "consumption": C,
                "innovation_compute": I,
                "new_knowledge": Z,
                "asset_price": state.price,
                "wage": (1 - p.alpha) * p.A * K,
                "rental": p.rent,
                "compute_payment": (1 - rate) * I,
                "subsidy": rate * I,
                "tax": rate * I,
                "government_balance": _ZERO,
                "gross_return": (p.rent + p.omega * future.price) / state.price,
                "knowledge_factor": next_K / K,
                "consumption_factor": future.x * next_K / C,
                "utility": _utility(C, p.sigma),
            }
        )
        K = next_K

    for t in reversed(range(m.periods)):
        row = path[t]
        row["continuation"] = (
            _tail_value(row["consumption"], p, g, ratio)
            if t >= T
            else row["utility"] + p.beta * path[t + 1]["continuation"]
        )
    W = path[0]["continuation"]
    if p.sigma == 1:
        equivalent = ((1 - p.beta) * W).exp()
    else:
        # Sum the positive power mean directly to avoid subtracting nearly
        # equal numbers when the normalized utility approaches its upper limit.
        exponent = 1 - p.sigma
        power = (1 - p.beta) * path[T]["consumption"] ** exponent / (1 - ratio)
        for t in reversed(range(T)):
            power = (1 - p.beta) * path[t]["consumption"] ** exponent + p.beta * power
        equivalent = power ** (_ONE / exponent)
    return _portable(
        {
            "path": path,
            "tail": tail,
            "W": W,
            "long_run_growth": g - 1,
            "equivalent_consumption": equivalent,
        }
    )


def _number(raw, path):
    q = rational(raw, path, digits=400)
    z = _d(q)
    if z and not Decimal("2.2250738585072014e-308") <= abs(z) <= Decimal("1.7976931348623157e308"):
        raise SpecError(
            "invalid_candidate", path, "Supply a finite, normal binary64 value or zero."
        )
    return z


def _read(m, candidate):
    fields(candidate, "candidate", CANDIDATE_FIELDS, ("residual",))
    if "residual" in candidate:
        _number(candidate["residual"], "candidate.residual")
    rows = candidate["path"]
    if not isinstance(rows, list) or len(rows) != m.periods:
        raise SpecError("invalid_count", "candidate.path", f"Provide exactly {m.periods} dates.")

    def block(raw, path, key, positive, nonnegative, signed=()):
        fields(raw, path, (key, "branch", *positive, *nonnegative, *signed))
        t = _integer(raw[key], path + "." + key, 0, m.periods - 1)
        if raw["branch"] not in BRANCHES:
            raise SpecError("invalid_candidate", path + ".branch", f"Choose from {BRANCHES}.")
        result = {key: t, "branch": raw["branch"]}
        for k in (*positive, *nonnegative, *signed):
            v = _number(raw[k], path + "." + k)
            if (k in positive and v <= 0) or (k in nonnegative and v < 0):
                raise SpecError("invalid_candidate", path + "." + k, "Value outside its domain.")
            result[k] = v
        return result

    path = [
        block(row, f"candidate.path[{t}]", "t", _POS, _NONNEG, _SIGNED)
        for t, row in enumerate(rows)
    ]
    tail = block(candidate["tail"], "candidate.tail", "start", _TAIL_POS, _TAIL_NONNEG)
    values = {k: _number(candidate[k], "candidate." + k) for k in CANDIDATE_FIELDS[2:]}
    return path, tail, values


def _check_margins(m, p, path, tail, active, check, distance, flag):
    """Test small Euler differences independently of the level equations.

    The reported branch sequence is an input. No branch is chosen. Recover
    only the consumption needed for welfare from the implied ratios. Do not
    subtract rounded binary64 levels to determine small differences.
    """
    T = m.tail_start
    cap = _d((1 - m.rate_at(T)) / m.innovation_efficiency)

    if active:
        private = _private_return(m)
        # Log form of g^sigma = beta*R.  The relative resource, investment,
        # and discount margins are 1-g/M, 1-omega/g, and 1-g/R.
        log_g = _d(m.beta * private).ln() / p.sigma
        growth = log_g.exp()
        consumption = p.M * (1 - (log_g - p.M.ln()).exp()) / p.xi
        investment = (
            growth * (1 - (p.omega.ln() - log_g).exp()) / p.xi if p.omega else growth / p.xi
        )
        discount = (log_g - _d(private).ln()).exp()
        if (
            p.xi * consumption <= _MIN_SEPARATION * p.M
            or p.xi * investment <= _MIN_SEPARATION * growth
            or (m.beta * private != 1 and abs(growth - 1) <= _MIN_SEPARATION)
        ):
            raise _range_error()
        check("tail_replacement_price", tail["asset_price"], cap)
        if T:
            marginal = (p.rent + p.omega * cap) / consumption**p.sigma
    else:
        growth = p.omega
        consumption, investment = p.A, _ZERO
        discount = (p.beta.ln() + (1 - p.sigma) * growth.ln()).exp()
        # Cancelling the resale value on both sides of Euler prevents a
        # large pricing error being masked by an almost patient household.
        coefficient = growth**p.sigma - p.beta * growth
        check("tail_idle_price", tail["asset_price"] * coefficient, p.beta * p.rent)
        if T:
            marginal = p.rent / ((1 - discount) * p.A**p.sigma)

    if 1 - discount <= _MIN_SEPARATION:
        raise _range_error()
    check("tail_consumption_margin", tail["consumption_ratio"], consumption)
    check("tail_investment_margin", tail["investment_share"] * p.A, investment)
    distance("tail_consumption_share", tail["investment_share"], investment / p.A, _ONE)
    distance("tail_discount_margin", tail["discount_ratio"], discount, _ONE)
    distance("tail_growth_net", tail["growth_factor"], growth, _ONE)
    distance("tail_growth_resources", tail["growth_factor"], growth, p.M)
    distance("tail_growth_investment", tail["growth_factor"], growth, p.omega)
    # d = g/R on the active branch. A reported growth factor may also
    # approach the welfare boundary even if it is far from M and omega.
    if active:
        distance("tail_growth_discount", tail["growth_factor"], growth, _d(private))

    # Along the candidate labels track lambda_t=(r+omega*p_t)*(K_t/C_t)^sigma.
    # Using high-precision lambda avoids amplifying rounded next-period prices
    # and consumption ratios when current investment is very close to zero.
    ratios = [(consumption, growth)] * m.periods
    for t in reversed(range(T)):
        row = path[t]
        cap = _d((1 - m.rate_at(t)) / m.innovation_efficiency)
        z = ((p.beta * marginal / cap).ln() / p.sigma).exp()
        excess = p.A * z - p.omega
        uncertainty = _MIN_SEPARATION * max(p.A * z, p.omega)
        if 0 < abs(excess) <= uncertainty:
            raise _range_error()
        if row["branch"] == "active":
            flag(f"positive_investment_margin[{t}]", excess > 0)
            check(
                f"transition_investment[{t}]",
                row["innovation_compute"] * (p.xi + z),
                row["knowledge"] * excess,
            )
            check(
                f"transition_consumption[{t}]",
                row["consumption"] * (p.xi + z),
                row["knowledge"] * p.M,
            )
            marginal = (p.rent + p.omega * cap) * ((p.xi + z) / p.M) ** p.sigma
            x = p.M / (p.xi + z)
            ratios[t] = x, x * z
        elif p.omega:
            flag(f"transition_idle[{t}]", excess <= 0)
            check(
                f"transition_idle_price[{t}]",
                row["asset_price"] * (p.omega / p.A) ** p.sigma,
                p.beta * marginal,
            )
            marginal = p.rent / p.A**p.sigma + p.beta * p.omega ** (1 - p.sigma) * marginal
            ratios[t] = p.A, p.omega
        else:
            flag(f"transition_idle[{t}]", False)
            break

    # Near unit consumption and beta=1 a tiny, locally admissible change in
    # each reported C can change lifetime utility by a large amount. Anchor
    # welfare to the initial stock and the candidate's normalized identities.
    stock = _d(m.initial_knowledge)
    consumption_for_utility = []
    for t, (x, factor) in enumerate(ratios):
        c = stock * x
        check(f"implied_stock[{t}]", path[t]["knowledge"], stock)
        check(f"implied_consumption[{t}]", path[t]["consumption"], c)
        distance(f"unit_consumption[{t}]", path[t]["consumption"], c, _ONE)
        consumption_for_utility.append(c)
        stock *= factor
    return growth, discount, consumption_for_utility


def _verify(m, candidate):
    path, tail, values = _read(m, candidate)
    p = _technology(m)
    beta, exponent = p.beta, 1 - p.sigma
    g = tail["growth_factor"]
    discount = beta * g**exponent
    T = m.tail_start
    errors = {}
    near = []

    def check(name, lhs, rhs, *, signed=False):
        lhs, rhs = Decimal(lhs), Decimal(rhs)
        scale = max(abs(lhs), abs(rhs), _ONE if signed else _ZERO)
        errors[name] = 0.0 if lhs == rhs else float(abs(lhs - rhs) / scale)

    def flag(name, condition):
        errors[name] = 0.0 if condition else 1.0

    def distance(name, reported, expected, boundary):
        # If the true level rounds to the displayed binary64 number, its
        # distance to a nearby boundary need not retain 9 significant digits.
        # All other values must satisfy the relative test on that distance.
        if reported == Decimal(str(float(expected))):
            check(name, _ZERO, _ZERO)
        else:
            check(name, reported - boundary, expected - boundary)

    def felicity(c):
        if not exponent:
            return c.ln()
        return ((exponent * c.ln()).exp() - 1) / exponent

    check("initial", path[0]["knowledge"], _d(m.initial_knowledge))
    check("tail_start", tail["start"], T)
    check("tail_rate", tail["rate"], _d(m.rate_at(T)))
    distance("tail_net_rate", tail["rate"], _d(m.rate_at(T)), _ONE)
    flag("tail_rate_domain", tail["rate"] < 1)
    check("tail_discount", tail["discount_ratio"], discount)
    # Enforce the model's strict tail conditions before applying residual
    # tolerances. Nearby feasible paths can have tiny residuals even when
    # the specified model is infeasible. The idle case implies
    # beta*private <= omega^sigma < private^sigma and is always summable.
    resource_ok, summable, active = _tail_conditions(m)
    flag("tail_resources_from_primitives", resource_ok)
    flag("tail_branch_from_primitives", tail["branch"] == ("active" if active else "idle"))
    finite = discount < 1 and tail["discount_ratio"] < 1 and summable
    flag("transversality", finite)
    flag("tail_consumption_domain", 0 < g < p.M and 0 <= tail["investment_share"] < 1)
    if resource_ok and summable:
        exact_growth, exact_discount, consumption = _check_margins(
            m, p, path, tail, active, check, distance, flag
        )
        check("tail_net_growth_margin", values["long_run_growth"], exact_growth - 1)
    else:
        exact_growth, exact_discount = g, discount
        consumption = [row["consumption"] for row in path]
    check(
        "tail_euler",
        tail["asset_price"] * g**p.sigma,
        beta * (p.rent + p.omega * tail["asset_price"]),
    )
    check("long_run_growth", values["long_run_growth"], g - 1, signed=True)
    check("welfare", values["W"], path[0]["continuation"], signed=True)

    for t, z in enumerate(path):

        def test(name, lhs, rhs, *, signed=False, date=t):
            check(f"{name}[{date}]", lhs, rhs, signed=signed)

        next_row = path[t + 1] if t + 1 < m.periods else None
        next_C = next_row["consumption"] if next_row else z["consumption"] * g
        next_P = next_row["asset_price"] if next_row else tail["asset_price"]
        next_R = next_row["rental"] if next_row else p.rent
        rate = _d(m.rate_at(t))
        K, K1, C, Y = z["knowledge"], z["next_knowledge"], z["consumption"], z["output"]
        I, Z, P = z["innovation_compute"], z["new_knowledge"], z["asset_price"]
        test("date", z["t"], t)
        test("rate", z["rate"], rate)
        distance(f"net_rate[{t}]", z["rate"], rate, _ONE)
        flag(f"rate_domain[{t}]", z["rate"] < 1)
        # Production and marginal products given the spillover, with L=1.
        test("production", Y, p.A * K**p.alpha * K ** (1 - p.alpha))
        test("capital_demand", z["rental"] * K, p.alpha * Y)
        test("labor_demand", z["wage"], (1 - p.alpha) * Y)
        test("firm_profit", z["wage"] + z["rental"] * K, Y)
        test("output_market", C + I, Y)
        test("compute", z["compute_payment"], (1 - rate) * I)
        test("innovation", Z, p.xi * I)
        test("research_profit", P * Z, z["compute_payment"])
        test("free_entry", max(p.xi * P, 1 - rate), 1 - rate)
        flag(f"investment_branch[{t}]", z["branch"] == ("active" if I else "idle"))
        if I:
            test("active_price", p.xi * P, 1 - rate)
        if I <= TOL * Y and abs(p.xi * P - (1 - rate)) <= TOL * (1 - rate):
            near.append(t)
        test("accumulation", K1, p.omega * K + Z)
        if next_row:
            test("carryover", K1, next_row["knowledge"])
        test("asset_market", P * K1, P * p.omega * K + z["compute_payment"])
        test("subsidy", z["subsidy"], rate * I)
        test("compute_receipts", z["compute_payment"] + z["subsidy"], I)
        test("government", z["tax"], z["subsidy"])
        test("government_balance", z["government_balance"], 0)
        test("household", C + z["tax"] + P * K1, z["wage"] + (z["rental"] + p.omega * P) * K)

        payoff = next_R + p.omega * next_P
        test("return", P * z["gross_return"], payoff)
        test("euler", P * (next_C / C) ** p.sigma, beta * payoff)
        test("knowledge_growth", K1, z["knowledge_factor"] * K)
        test("consumption_growth", next_C, z["consumption_factor"] * C)
        test("utility", z["utility"], felicity(C), signed=True)
        test("implied_utility", z["utility"], felicity(consumption[t]), signed=True)
        if next_row:
            test(
                "continuation",
                z["continuation"],
                z["utility"] + beta * next_row["continuation"],
                signed=True,
            )

        if t >= T:
            flag(f"tail_branch[{t}]", z["branch"] == tail["branch"])
            test("balanced_knowledge", K1, g * K)
            test("balanced_consumption", next_C, g * C)
            distance(f"net_knowledge_growth[{t}]", z["knowledge_factor"], exact_growth, _ONE)
            distance(f"net_consumption_growth[{t}]", z["consumption_factor"], exact_growth, _ONE)
            test("balanced_price", P, tail["asset_price"])
            test("balanced_consumption_ratio", C, tail["consumption_ratio"] * K)
            test("balanced_investment", I, tail["investment_share"] * Y)
            if finite:
                # u(C*g)=g^(1-sigma)*u(C)+u(g), also valid for log utility.
                value = (felicity(consumption[t]) + beta * felicity(exact_growth) / (1 - beta)) / (
                    1 - exact_discount
                )
                test("tail_value", z["continuation"], value, signed=True)

    if finite:
        # Independently add the finite prefix and the geometric tail.
        cT = consumption[T]
        tail_value = (felicity(cT) + beta * felicity(exact_growth) / (1 - beta)) / (
            1 - exact_discount
        )
        welfare = sum(beta**t * felicity(consumption[t]) for t in range(T)) + beta**T * tail_value
        check("lifetime_utility", values["W"], welfare, signed=True)
        if exponent:
            mass = sum(beta**t * consumption[t] ** exponent for t in range(T))
            mass += beta**T * cT**exponent / (1 - exact_discount)
            equivalent = (((1 - beta) * mass).ln() / exponent).exp()
        else:
            equivalent = ((1 - beta) * welfare).exp()
        check("constant_consumption", values["equivalent_consumption"], equivalent)
        distance(
            "equivalent_consumption_margin", values["equivalent_consumption"], equivalent, _ONE
        )

    residual = max(errors.values())
    return {
        "valid": residual <= float(TOL),
        "residual": residual,
        "tolerance": float(TOL),
        "residuals": errors,
        "near_switch_periods": near,
        "finite_tail": finite and resource_ok and 0 < g < p.M,
    }


def verify(m: Growth, candidate: dict) -> dict:
    """Audit a supplied path from primitives without solving for any decision."""
    try:
        with localcontext(_CONTEXT):
            return _verify(m, candidate)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def _checked(m):
    try:
        with localcontext(_CONTEXT):
            row = _path(m)
        check = verify(m, row)
        if not check["valid"]:
            raise _range_error()
        return {**row, "residual": check["residual"]}, check
    except SpecError as exc:
        if exc.code in ("invalid_candidate", "invalid_number"):
            raise _range_error() from exc
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def _compare(a, b):
    z, x = a["path"][0], b["path"][0]
    changes = {
        "delta_W": a["W"] - b["W"],
        "delta_growth": a["long_run_growth"] - b["long_run_growth"],
        "equivalent_gain": a["equivalent_consumption"] / b["equivalent_consumption"] - 1,
        "delta_initial_consumption": z["consumption"] - x["consumption"],
        "delta_initial_compute": z["innovation_compute"] - x["innovation_compute"],
        "delta_initial_tax": z["tax"] - x["tax"],
    }
    if not all(math.isfinite(v) for v in changes.values()):
        raise _range_error()
    tol = float(TOL) * max(1, abs(a["W"]), abs(b["W"]))
    return {
        **changes,
        "sign_tolerance": tol,
        "welfare_gain": changes["delta_W"] > 0 if abs(changes["delta_W"]) > tol else None,
    }


def solve(m: Growth) -> dict:
    """Keep a valid transition even when a permanent comparison is infeasible."""
    candidate, checks = _checked(m)
    controls, reference_checks, errors = {}, {}, {}
    for name in REFERENCES:
        try:
            controls[name], reference_checks[name] = _checked(m.reference(name))
        except SpecError as exc:
            if exc.code not in ("nonpositive_consumption", "divergent_welfare", "numeric_range"):
                raise
            controls[name] = reference_checks[name] = None
            errors[name] = exc.to_dict()

    comparisons, comparison_errors = {}, {}
    pairs = {
        "vs_baseline": (candidate, controls["baseline"]),
        "vs_corrective": (candidate, controls["corrective"]),
        **{
            name + "_vs_baseline": (row, controls["baseline"])
            for name, row in controls.items()
            if name != "baseline"
        },
    }
    for key, (row, reference) in pairs.items():
        if row is None or reference is None:
            comparisons[key] = None
            continue
        try:
            comparisons[key] = _compare(row, reference)
        except SpecError as exc:
            comparisons[key] = None
            comparison_errors[key] = exc.to_dict()
    # At the corrective rate the private Euler condition implements the
    # planner's allocation. This check applies only to an admissible optimum.
    optimal = controls["corrective"]
    if optimal is not None:
        for row in (candidate, *controls.values()):
            if row is None:
                continue
            tol = float(TOL) * max(1, abs(row["W"]), abs(optimal["W"]))
            if row["W"] - optimal["W"] > tol:
                raise _range_error()
    return {
        "status": "verified",
        "converged": True,
        "candidate": candidate,
        "checks": checks,
        **controls,
        "reference_checks": reference_checks,
        "reference_errors": errors,
        "comparison_status": "partial" if errors or comparison_errors else "complete",
        "comparison": comparisons,
        "comparison_errors": comparison_errors,
        "corrective_rate": float(1 - m.alpha) if float(1 - m.alpha) < 1 else str(1 - m.alpha),
    }
