"""Linearized three-equation New Keynesian economy with a monetary innovation.

Solve three contemporaneous equations for the response coefficients. Independently
check the original equations, a closed form, and the tail beyond the display window.
All calculations concern deviations from a zero-inflation steady state.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .model import NUMBER_PATTERN, SpecError, fields, rational
from .solver import _render, _solve_linear

KIND = "dsge.new_keynesian"
MAX_PERIODS = 40
_CASES = {"baseline": "baseline_reset_probability", "policy": "reset_probability"}
_PARAMETERS = ("beta", "sigma", "chi", "phi_pi", "phi_x", "persistence", "shock", *_CASES.values())
_RESPONSES = ("output_gap", "inflation", "nominal_rate", "real_rate")
_SERIES = ("shock", *_RESPONSES)
_DELTAS = tuple("delta_" + key for key in _RESPONSES)
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}


def _object(properties):
    return {
        "type": "object",
        "required": list(properties),
        "properties": properties,
        "additionalProperties": False,
    }


def _path(keys):
    date = {"type": "integer", "minimum": 0, "maximum": MAX_PERIODS - 1}
    return {
        "type": "array",
        "minItems": 1,
        "maxItems": MAX_PERIODS,
        "items": _object({"t": date, **dict.fromkeys(keys, _NUMBER)}),
    }


MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "periods": {"type": "integer", "minimum": 1, "maximum": MAX_PERIODS},
        "parameters": _object(dict.fromkeys(_PARAMETERS, _NUMBER)),
    }
)
_REGIME = _object({"reset_probability": _NUMBER, "path": _path(_SERIES)})
CANDIDATE_SCHEMA = _object({**dict.fromkeys(_CASES, _REGIME), "comparison": _path(_DELTAS)})


@dataclass(frozen=True, slots=True)
class Economy:
    periods: int
    beta: Fraction
    sigma: Fraction
    chi: Fraction
    phi_pi: Fraction
    phi_x: Fraction
    persistence: Fraction
    shock: Fraction
    baseline_reset_probability: Fraction
    reset_probability: Fraction

    def __post_init__(self):
        if type(self.periods) is not int or not 1 <= self.periods <= MAX_PERIODS:
            raise SpecError("invalid_count", "model.periods", f"Use 1–{MAX_PERIODS} quarters.")
        for key in _PARAMETERS:
            path = f"model.parameters.{key}"
            q = rational(getattr(self, key), path)
            if key == "beta" or key in _CASES.values():
                valid, domain = 0 < q < 1, "strictly between zero and one"
            elif key == "persistence":
                valid, domain = 0 <= q < 1, "in [0,1)"
            elif key == "sigma":
                valid, domain = q > 0, "positive"
            elif key != "shock":
                valid, domain = q >= 0, "nonnegative"
            else:
                valid, domain = True, ""
            if not valid:
                raise SpecError("invalid_parameter", path, f"{key} must be {domain}.")
            object.__setattr__(self, key, q)

    def to_dict(self):
        return {
            "kind": KIND,
            "periods": self.periods,
            "parameters": {key: _render(getattr(self, key)) for key in _PARAMETERS},
        }


def parse(spec: dict) -> Economy:
    fields(spec, "model", ("kind", "parameters", "periods"))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    return Economy(spec["periods"], **fields(spec["parameters"], "model.parameters", _PARAMETERS))


def _slope(m, probability):
    sticky = 1 - probability
    return probability * (1 - m.beta * sticky) * (m.sigma + m.chi) / sticky


def _diagnose(m, probability):
    # For y = M E[y'] + b u, det(M) < 1 and trace(M) > 0 in the input domain.
    # The last strict Schur stability test is the sign of det(I-M).
    k = _slope(m, probability)
    divisor = m.sigma + m.phi_x + k * m.phi_pi
    trace = (m.sigma + k + m.beta * (m.sigma + m.phi_x)) / divisor
    determinant = m.sigma * m.beta / divisor
    p1 = 1 - trace + determinant
    return {
        "reset_probability": _render(probability),
        "kappa": _render(k),
        "trace": _render(trace),
        "determinant": _render(determinant),
        "det_I_minus_M": _render(p1),
        "status": "determinate" if p1 > 0 else ("indeterminate" if p1 < 0 else "unit_root"),
    }


def compile_problem(m: Economy) -> dict:
    """Equations apply to each regime and every quarter, including the tail."""
    gali = "Galí (August 2006), The Basic New Keynesian Model, ch. 3, "
    rows = (
        (
            "calvo",
            "kappa=q*(1-beta*(1-q))*(sigma+chi)/(1-q)",
            "Eric Sims (2024), A High-Level Overview of the New Keynesian Model, p. 1",
        ),
        (
            "is",
            "sigma*(x[t]-E_t x[t+1]) + i[t] - E_t pi[t+1] = 0",
            gali + "(22), natural rate deviation zero",
        ),
        ("phillips", "pi[t] = beta*E_t pi[t+1] + kappa*x[t]", gali + "(21)"),
        ("rule", "i[t] = phi_pi*pi[t] + phi_x*x[t] + u[t]", gali + "(25), in deviations"),
        ("shock", "u[0]=shock, E_t u[t+1]=persistence*u[t]", gali + "§4.1.1"),
        ("real_rate", "r[t]=i[t]-E_t pi[t+1]", gali + "§4.1.1"),
        ("unique", "kappa*(phi_pi-1)+(1-beta)*phi_x > 0", gali + "(27)"),
    )
    return {
        "kind": KIND,
        "model": m.to_dict(),
        "equations": [
            {"id": key, "expression": expr, "source": source} for key, expr, source in rows
        ],
        "variables": {
            "x": "output_gap",
            "pi": "inflation",
            "i": "nominal_rate",
            "r": "real_rate",
            "u": "shock",
            "q": dict(_CASES),
        },
        "scope": (
            "Infinite-horizon quarterly log deviations. Compare two Calvo reset probabilities "
            "at the same policy innovation. No interest-rate floor or smoothing."
        ),
        "diagnostics": {name: _diagnose(m, getattr(m, key)) for name, key in _CASES.items()},
    }


def _response(m, probability):
    """Solve for the responses of x, pi and i to one unit of the AR(1) state."""
    rho = m.persistence
    one, zero = Fraction(1), Fraction()
    coefficients = (
        (m.sigma * (1 - rho), -rho, one),
        (-_slope(m, probability), 1 - m.beta * rho, zero),
        (-m.phi_x, -m.phi_pi, one),
    )
    x, pi, i = _solve_linear(coefficients, (zero, zero, one))
    response = dict(zip(_RESPONSES, (x, pi, i, i - rho * pi), strict=True))
    path = []
    u = m.shock
    for t in range(m.periods):
        path.append({"t": t, "shock": u, **{key: z * u for key, z in response.items()}})
        u *= rho
    return path


def _publish(path):
    return [{"t": row["t"], **{k: _render(v) for k, v in row.items() if k != "t"}} for row in path]


def solve(m: Economy) -> dict:
    diagnostics = {name: _diagnose(m, getattr(m, key)) for name, key in _CASES.items()}
    solved = {}
    for name, key in _CASES.items():
        if diagnostics[name]["status"] == "determinate":
            solved[name] = _response(m, getattr(m, key))
    cases = {
        name: {"reset_probability": diagnostics[name]["reset_probability"], "path": _publish(path)}
        for name, path in solved.items()
    }
    if len(solved) != len(_CASES):
        # Do not select a particular path for a non-unique equilibrium, even
        # when the three equations admit a nonsingular proportional solution.
        status = {d["status"] for d in diagnostics.values()}
        return {
            "status": "indeterminate" if "indeterminate" in status else "unit_root",
            "converged": False,
            "candidate": None,
            "diagnostics": diagnostics,
            "partial": {
                k: {"response": case, "checks": _check_case(m, k, case)[1]}
                for k, case in cases.items()
            },
            "checks": {"valid": False, "reason": "no_unique_comparison"},
        }
    comparison = [
        {"t": t, **{"delta_" + k: p[k] - b[k] for k in _RESPONSES}}
        for t, (b, p) in enumerate(zip(solved["baseline"], solved["policy"], strict=True))
    ]
    candidate = {**cases, "comparison": _publish(comparison)}
    checks = verify(m, candidate)
    if not checks["valid"]:
        raise SpecError(
            "verification_failed", "candidate", "An exact monetary response failed its audit."
        )
    return {
        "status": "verified",
        "converged": True,
        "arithmetic": "exact",
        "diagnostics": diagnostics,
        "candidate": candidate,
        "checks": checks,
    }


def _read_path(m, rows, base, keys):
    if not isinstance(rows, list) or len(rows) != m.periods:
        raise SpecError("invalid_length", base, f"Expected {m.periods} quarterly observations.")
    result = []
    for t, row in enumerate(rows):
        path = f"{base}[{t}]"
        fields(row, path, ("t", *keys))
        if type(row["t"]) is not int or row["t"] != t:
            raise SpecError("invalid_date", path + ".t", f"Expected quarter {t}.")
        # Powers of persistence can have more digits than primitive inputs.
        result.append({k: rational(row[k], f"{path}.{k}", digits=1500) for k in keys})
    return result


def _check_case(m, name, case):
    """Closed form from Galí §4.1.1 plus substitution into the primitive equations."""
    base = "candidate." + name
    fields(case, base, ("reset_probability", "path"))
    probability = getattr(m, _CASES[name])
    q = rational(case["reset_probability"], base + ".reset_probability")
    path = _read_path(m, case["path"], base + ".path", _SERIES)
    # Independently reconstruct the slope and Taylor condition, without the
    # compiled transition matrix or any call to the linear solver.
    k = (1 / (1 - probability) - m.beta) * probability * (m.sigma + m.chi)
    margin = k * (m.phi_pi - 1) + (1 - m.beta) * m.phi_x
    if margin <= 0:
        return path, {"valid": False, "reason": "no_unique_path", "margin": _render(margin)}
    rho = m.persistence
    b = 1 - m.beta * rho
    denominator = b * (m.sigma * (1 - rho) + m.phi_x) + k * (m.phi_pi - rho)
    residuals = {"reset_probability": _render(q - probability)}
    for t, row in enumerate(path):
        x, pi, i, real = (row[key] for key in _RESPONSES)
        if t + 1 < m.periods:
            ex, epi = path[t + 1]["output_gap"], path[t + 1]["inflation"]
        else:
            # The display cutoff is not the end of the economic horizon.
            ex, epi = rho * x, rho * pi
        u = m.shock * rho**t
        scaled = u / denominator
        gaps = {
            "innovation_path": row["shock"] - u,
            "is": m.sigma * (x - ex) + i - epi,
            "phillips": pi - m.beta * epi - k * x,
            "rule": i - m.phi_pi * pi - m.phi_x * x - row["shock"],
            "real_rate": real - i + epi,
            "reference_output_gap": x + b * scaled,
            "reference_inflation": pi + k * scaled,
            "reference_nominal_rate": i - (m.sigma * (1 - rho) * b - rho * k) * scaled,
            "reference_real_rate": real - m.sigma * (1 - rho) * b * scaled,
        }
        residuals.update({f"path[{t}].{key}": _render(value) for key, value in gaps.items()})
    return path, {
        "valid": all(v == "0" for v in residuals.values()),
        "margin": _render(margin),
        "residuals": residuals,
    }


def verify(m: Economy, candidate: dict) -> dict:
    """Verify all IRF observations and their differences as exact rational values."""
    fields(candidate, "candidate", (*_CASES, "comparison"))
    baseline, base = _check_case(m, "baseline", candidate["baseline"])
    policy, alt = _check_case(m, "policy", candidate["policy"])
    diff = _read_path(m, candidate["comparison"], "candidate.comparison", _DELTAS)
    gaps = {
        f"comparison[{t}].delta_{key}": _render(d["delta_" + key] - p[key] + b[key])
        for t, (d, b, p) in enumerate(zip(diff, baseline, policy, strict=True))
        for key in _RESPONSES
    }
    valid = base["valid"] and alt["valid"] and all(v == "0" for v in gaps.values())
    return {
        "valid": valid,
        "scope": (
            "Exact linearized equations, independent closed-form IRFs, "
            "local determinacy and differences."
        ),
        "residual": 0 if valid else None,
        "baseline": base,
        "policy": alt,
        "residuals": gaps,
    }
