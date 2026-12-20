"""Two-window minimum distance on raw annual BEA data and a conditional OLG exercise.

Only tools/fetch_moments.py goes online. An exported input contains every source
row, the estimation design and the assumptions needed by the policy experiment.
"""

from __future__ import annotations

import hashlib
import random
import re
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Context, Decimal, localcontext

from . import olg
from .model import NUMBER_PATTERN, SpecError, fields, rational

_CONTEXT = Context(prec=50)
_METADATA = {
    "publisher": "U.S. Bureau of Economic Analysis",
    "sector": "Nonfinancial corporate business",
    "frequency": "annual",
    "unit": "million current USD",
}
_URL = {
    "nipa": "https://apps.bea.gov/national/Release/TXT/NipaDataA.txt",
    "assets": "https://apps.bea.gov/national/FixedAssets/Release/TXT/FixedAssets.txt",
}
_CODES = {
    "nipa": {
        "A455RC": "1.14 line 17, gross value added",
        "B456RC": "1.14 line 18, consumption of fixed capital",
        "A460RC": "1.14 line 20, compensation of employees",
        "W325RC": "1.14 line 23, taxes on production and imports less subsidies",
        "W326RC": "1.14 line 24, net operating surplus",
    },
    "assets": {"k1pnofi2es00": "6.1 line 4, year-end current-cost net fixed assets"},
}
# Digest of the exact selected rows, each followed by LF, in the released example.
_REFERENCE = {
    "nipa": "cc5b6d8a4fc3acc84be7b595ba751e3a06ed9c9b4e3b26b2a242c87d893c856d",
    "assets": "0e5072bfd04d09a9887630fc45b3d0d5c04abc946b0250c459be253956cb5d20",
}
_RELEASE = {
    "nipa": (
        "Wed, 25 Nov 2026 13:30:02 GMT",
        "ee5f1db60c96fa17784a6efe7c728f57a993187318b2989bea2fd296fd7f5b3c",
    ),
    "assets": (
        "Wed, 30 Sep 2026 12:41:55 GMT",
        "486d6b364cfcdf15b6d3779256563b911865920ade7d96566413baa9114b7a93",
    ),
}
_ROW = r'^([A-Za-z0-9]+),([0-9]{4}),"(-?(?:0|[1-9][0-9]{0,2}(?:,[0-9]{3}){0,3}))"$'
_DIGEST = r"^[0-9a-f]{64}$"
_WINDOWS = ("early", "late")
_SHARES = ("labor_share", "depreciation_share")
_POLICY_INPUTS = tuple(k for k in olg.PARAMETERS if k not in ("alpha", "depreciation"))
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}


def _object(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _integer(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


def _dataset(name):
    return _object(
        {
            "url": {"const": _URL[name]},
            "last_modified": {"type": "string", "minLength": 1, "maxLength": 80},
            "file_sha256": {"type": "string", "pattern": _DIGEST},
            "rows_sha256": {"type": "string", "pattern": _DIGEST},
            "rows": {
                "type": "array",
                "minItems": 1,
                "maxItems": 505,
                "items": {"type": "string", "pattern": _ROW, "maxLength": 48},
            },
        }
    )


SCHEMA = _object(
    {
        "source": _object(
            {
                **{key: {"const": value} for key, value in _METADATA.items()},
                "retrieved_utc": {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
                **{key: _dataset(key) for key in _URL},
            }
        ),
        "design": _object(
            {
                "early_end": _integer(1900, 2199),
                "fit_end": _integer(1900, 2199),
                "weights": _object(
                    dict.fromkeys(_WINDOWS, _object(dict.fromkeys(_SHARES, _NUMBER)))
                ),
                "bootstrap": _object(
                    {
                        "block_years": _integer(1, 10),
                        "draws": _integer(99, 1999),
                        "seed": _integer(0, 2**31 - 1),
                    }
                ),
            }
        ),
        "policy": _object(
            {
                "years_per_period": _integer(1, 60),
                "alternative_years_per_period": _integer(1, 60),
                "markup_sensitivity": _NUMBER,
                "parameters": _object(dict.fromkeys(_POLICY_INPUTS, _NUMBER)),
            }
        ),
    }
)


def _require(ok, path, message):
    if not ok:
        raise SpecError("invalid_estimation", path, message)


def _number(value, path):
    fraction = rational(value, path)
    return Decimal(fraction.numerator) / fraction.denominator


def _count(value, path, low, high):
    _require(
        type(value) is int and low <= value <= high, path, f"Use an integer in [{low},{high}]."
    )
    return value


def _parse_rows(source, name):
    path = "source." + name
    data = fields(
        source[name], path, ("url", "last_modified", "file_sha256", "rows_sha256", "rows")
    )
    _require(data["url"] == _URL[name], path + ".url", "Use the specified BEA release URL.")
    stamp = data["last_modified"]
    _require(
        isinstance(stamp, str) and stamp.isprintable() and 1 <= len(stamp) <= 80,
        path + ".last_modified",
        "Supply the release's Last-Modified header.",
    )
    for key in ("file_sha256", "rows_sha256"):
        _require(
            isinstance(data[key], str) and re.fullmatch(_DIGEST, data[key]),
            path + "." + key,
            "Use a lower-case SHA-256 digest.",
        )
    rows = data["rows"]
    _require(isinstance(rows, list) and 1 <= len(rows) <= 505, path + ".rows", "Use 1–505 rows.")
    series = {code: {} for code in _CODES[name]}
    for i, raw in enumerate(rows):
        label = f"{path}.rows[{i}]"
        match = isinstance(raw, str) and len(raw) <= 48 and re.fullmatch(_ROW, raw)
        _require(
            match,
            label,
            'Use the original CSV row with quoted thousands, e.g. A455RC,1991,"3,231,237".',
        )
        code, year, value = match.groups()
        _require(code in series, label, f"Expected a series in {tuple(series)}.")
        year = _count(int(year), label, 1900, 2199)
        _require(year not in series[code], label, f"Duplicate {code} observation for {year}.")
        series[code][year] = int(value.replace(",", ""))
    digest = hashlib.sha256(("\n".join(rows) + "\n").encode("ascii")).hexdigest()
    _require(digest == data["rows_sha256"], path + ".rows_sha256", "Selected source rows changed.")
    return series


@dataclass(frozen=True)
class _Year:
    year: int
    factor_income: int
    average_stock: Decimal
    accounting_gap: int
    labor_share: Decimal
    depreciation_share: Decimal
    stock_to_income: Decimal
    net_surplus_share: Decimal


def _observation(year, gva, taxes, pay, cfc, surplus, opening, closing):
    path = f"source.year[{year}]"
    income = gva - taxes
    stock = Decimal(opening + closing) / 2
    gap = income - pay - cfc - surplus
    # Five independently rounded amounts in millions imply a maximum integer gap of two.
    _require(abs(gap) <= 2, path, "Value added less taxes must equal pay + CFC + net surplus ±2.")
    _require(0 < pay < income, path, "Require a labor share strictly between zero and one.")
    _require(
        min(opening, closing) > 0 and 0 < cfc < stock,
        path,
        "Require positive stocks and CFC below average stock.",
    )
    return _Year(
        year,
        income,
        stock,
        gap,
        Decimal(pay) / income,
        Decimal(cfc) / income,
        stock / income,
        Decimal(surplus) / income,
    )


def _clean(source):
    fields(source, "source", (*_METADATA, "retrieved_utc", *_URL))
    for key, value in _METADATA.items():
        _require(source[key] == value, "source." + key, f"Expected {value}.")
    try:
        stamp = source["retrieved_utc"]
        _require(
            date.fromisoformat(stamp).isoformat() == stamp, "source.retrieved_utc", "Use ISO date."
        )
    except (ValueError, TypeError) as exc:
        raise SpecError("invalid_date", "source.retrieved_utc", "Use YYYY-MM-DD.") from exc
    flows = _parse_rows(source, "nipa")
    stocks = _parse_rows(source, "assets")["k1pnofi2es00"]
    gva = flows["A455RC"]
    _require(gva, "source.nipa", "Missing A455RC.")
    years = range(min(gva), max(gva) + 1)
    for code, data in flows.items():
        _require(
            set(data) == set(years),
            "source.nipa",
            f"Require complete consecutive years for {code}.",
        )
    _require(
        set(stocks) == set(range(years.start - 1, years.stop)),
        "source.assets",
        "Supply exactly the matching year-end stocks, including one opening year.",
    )
    return [
        _observation(
            t,
            gva[t],
            flows["W325RC"][t],
            flows["A460RC"][t],
            flows["B456RC"][t],
            flows["W326RC"][t],
            stocks[t - 1],
            stocks[t],
        )
        for t in years
    ]


def _design(design, policy):
    fields(design, "design", ("early_end", "fit_end", "weights", "bootstrap"))
    for key in ("early_end", "fit_end"):
        _count(design[key], "design." + key, 1900, 2199)
    fields(design["weights"], "design.weights", _WINDOWS)
    weights = []
    for name in _WINDOWS:
        path = "design.weights." + name
        pair = fields(design["weights"][name], path, _SHARES)
        values = tuple(_number(pair[key], path + "." + key) for key in _SHARES)
        _require(min(values) > 0, path, "Each target needs positive weight.")
        weights.append(values)
    boot = fields(design["bootstrap"], "design.bootstrap", ("block_years", "draws", "seed"))
    _count(boot["block_years"], "design.bootstrap.block_years", 1, 10)
    _count(boot["draws"], "design.bootstrap.draws", 99, 1999)
    _count(boot["seed"], "design.bootstrap.seed", 0, 2**31 - 1)
    fields(policy, "policy", tuple(SCHEMA["properties"]["policy"]["properties"]))
    for key in ("years_per_period", "alternative_years_per_period"):
        _count(policy[key], "policy." + key, 1, 60)
    fields(policy["parameters"], "policy.parameters", _POLICY_INPUTS)
    markup = _number(policy["markup_sensitivity"], "policy.markup_sensitivity")
    _require(markup >= 1, "policy.markup_sensitivity", "Use a gross markup of at least one.")
    return tuple(weights), markup


@dataclass(frozen=True)
class _Means:
    labor: Decimal
    depreciation: Decimal
    exposure: Decimal


@dataclass(frozen=True)
class _Parameters:
    alpha: Decimal
    annual_depreciation: Decimal


def _means(rows):
    return _Means(
        sum(row.labor_share for row in rows) / len(rows),
        sum(row.depreciation_share for row in rows) / len(rows),
        sum(row.stock_to_income for row in rows) / len(rows),
    )


def _fit(windows, weights, markup=Decimal(1)):
    """Minimize the weighted squared discrepancies for two affine share equations."""
    labor = sum(w[0] * x.labor for x, w in zip(windows, weights)) / sum(w[0] for w in weights)
    xy = sum(w[1] * x.exposure * x.depreciation for x, w in zip(windows, weights))
    xx = sum(w[1] * x.exposure**2 for x, w in zip(windows, weights))
    return _Parameters(1 - markup * labor, xy / xx)


def _audit_fit(windows, weights, markup=Decimal(1)):
    """Cross-check via separate implied estimates and their curvature weights."""
    a, b = windows
    (early_l, early_d), (late_l, late_d) = weights
    mix = early_l / (early_l + late_l)
    alpha = mix * (1 - markup * a.labor) + (1 - mix) * (1 - markup * b.labor)
    ratio = (late_d / early_d) * (b.exposure / a.exposure) ** 2
    delta = (a.depreciation / a.exposure + ratio * b.depreciation / b.exposure) / (1 + ratio)
    return _Parameters(alpha, delta)


def _targets(windows, weights, params, markup=Decimal(1)):
    targets = []
    score = [Decimal(0), Decimal(0)]
    curvature = [Decimal(0), Decimal(0)]
    for name, x, w in zip(_WINDOWS, windows, weights):
        for j, (actual, fitted, slope) in enumerate(
            (
                (x.labor, (1 - params.alpha) / markup, -1 / markup),
                (x.depreciation, x.exposure * params.annual_depreciation, x.exposure),
            )
        ):
            error = fitted - actual
            score[j] += w[j] * slope * error
            curvature[j] += w[j] * slope**2
            targets.append(
                {
                    "window": name,
                    "moment": _SHARES[j],
                    "weight": w[j],
                    "target": actual,
                    "fitted": fitted,
                    "error": error,
                    "weighted_squared_error": w[j] * error**2,
                    "slope": slope,
                }
            )
    return {
        "parameters": asdict(params),
        "assumed_markup": markup,
        "targets": targets,
        "objective": sum(t["weighted_squared_error"] for t in targets),
        "jacobian_rank": sum(x > 0 for x in curvature),
        "max_scaled_score": max(abs(s / c) for s, c in zip(score, curvature)),
    }


def _simulation(weights, fit):
    """Artificial accounts with paired nonzero shocks and known group moments."""
    sample = []
    truth = _Parameters(Decimal("0.32"), Decimal("0.08"))
    for t in range(20):
        income = 100_000 + (t // 2) * 2_000
        opening = 150_000 + t * 4_000
        closing = opening + 4_000
        shock = 1 if t % 2 == 0 else -1
        pay = (68 + shock) * income // 100
        cfc = 8 * (opening + closing) // 200 - shock * income // 200
        surplus = income - pay - cfc
        sample.append(_observation(t, income + 7000, 7000, pay, cfc, surplus, opening, closing))
    windows = (_means(sample[:10]), _means(sample[10:]))
    estimate = fit(windows, weights)
    recovery = max(
        abs(estimate.alpha - truth.alpha),
        abs(estimate.annual_depreciation - truth.annual_depreciation),
    )
    _require(recovery < Decimal("1e-35"), "simulation", "Known-parameter recovery failed.")
    return {
        "kind": "synthetic_paired_shocks",
        "observations": len(sample),
        "truth": asdict(truth),
        "max_parameter_error": recovery,
        **_targets(windows, weights, estimate),
    }


def _validate_moments(train, holdout, params):
    """Condition on realized stocks and factor income. No holdout series enters fitting."""
    by_year = []
    for row in holdout:
        predictions = {
            "labor_share": 1 - params.alpha,
            "depreciation_share": row.stock_to_income * params.annual_depreciation,
        }
        predictions["net_surplus_share"] = 1 - sum(predictions.values())
        by_year.append(
            {
                "year": row.year,
                **{
                    key: {
                        "actual": getattr(row, key),
                        "fitted": value,
                        "error": value - getattr(row, key),
                    }
                    for key, value in predictions.items()
                },
            }
        )
    errors = {}
    for name in (*_SHARES, "net_surplus_share"):
        series = [row[name]["error"] for row in by_year]
        errors[name] = {
            "mean_error": sum(series) / len(series),
            "rmse": (sum(e**2 for e in series) / len(series)).sqrt(),
        }
    mean = _means(train).labor
    sd = (sum((row.labor_share - mean) ** 2 for row in train) / len(train)).sqrt()
    return {
        "untargeted_train_labor_share_sd": {"observed": sd, "fitted": 0, "error": -sd},
        "holdout": by_year,
        "holdout_errors": errors,
        "conditional_on": ["factor_income", "average_stock"],
        "surplus_is_accounting_residual": True,
    }


def _bootstrap(groups, weights, options, fit):
    rng = random.Random(options["seed"])
    length = options["block_years"]

    def resample(group):
        batch = []
        size = len(group)
        while len(batch) < size:
            start = int(rng.random() * size)
            batch.extend(group[(start + j) % size] for j in range(length))
        return _means(batch[:size])

    n = options["draws"]
    draws = [fit(tuple(map(resample, groups)), weights) for _ in range(n)]
    # Nearest ranks, expressed exactly for the 2.5 and 97.5 percentiles.
    indices = ((n - 1) // 40, (39 * n - 1) // 40)
    ordered = sorted(draws, key=lambda x: (round(x.alpha, 30), round(x.annual_depreciation, 30)))
    pairs = tuple(ordered[i] for i in indices)
    deltas = sorted(x.annual_depreciation for x in draws)
    return {
        "method": "circular_blocks_within_window",
        **options,
        "percentile_95": {
            "alpha": [x.alpha for x in pairs],
            "annual_depreciation": [deltas[i] for i in indices],
        },
    }, pairs


def _policy_case(policy, name, params, years, archive):
    depreciation = 1 - (1 - params.annual_depreciation) ** years
    model = olg.parse(
        {
            "kind": olg.KIND,
            "periods": 1,
            "parameters": {
                **policy["parameters"],
                "alpha": format(params.alpha, ".12f"),
                "depreciation": format(depreciation, ".12f"),
            },
        }
    )
    if archive is None:
        solution = olg.solve(model)
        candidate, checks = solution["candidate"], solution["checks"]
    else:
        candidate = archive["policy"]["cases"][name]["candidate"]
        checks = olg.verify(model, candidate)
    path = f"result.policy.cases.{name}.candidate"
    _require(checks["valid"], path, "The archived OLG paths fail the original equations.")
    comparison = candidate["comparison"]
    gains = {
        "initial_old": comparison["initial_old"]["consumption_equivalent"],
        "birth_0": comparison["cohorts"][0]["consumption_equivalent"],
        "steady": comparison["steady"]["consumption_equivalent"],
    }

    def preferred(ce):
        if abs(float(ce)) <= olg.TOLERANCE:
            return "unresolved"
        return "policy" if float(ce) > 0 else "baseline"

    return {
        "annual_parameters": asdict(params),
        "years_per_period": years,
        "period_depreciation": depreciation,
        "model": model.to_dict(),
        "candidate": candidate,
        "equation_residual": checks["residual"],
        "consumption_equivalent": {k: float(v) for k, v in gains.items()},
        "preferred": {k: preferred(v) for k, v in gains.items()},
    }


def _sensitivity(policy, main, recent, wedge, pairs, archive):
    years = policy["years_per_period"]
    scenarios = {
        "estimated": (main, years),
        "late_weight_x4": (recent, years),
        "low_alpha_draw": (pairs[0], years),
        "high_alpha_draw": (pairs[1], years),
        "markup": (wedge, years),
        "alternative_period": (main, policy["alternative_years_per_period"]),
    }
    cases = {
        name: _policy_case(policy, name, params, length, archive)
        for name, (params, length) in scenarios.items()
    }
    reversals = {
        group: [
            name
            for name, case in cases.items()
            if {preferred, case["preferred"][group]} == {"baseline", "policy"}
        ]
        for group, preferred in cases["estimated"]["preferred"].items()
    }
    return {
        "cases": cases,
        "reversals_vs_estimated": reversals,
        "preference_tolerance": olg.TOLERANCE,
    }


def _publish(value):
    if isinstance(value, Decimal):
        # Keep 15 significant digits. Suppress 50-digit arithmetic noise at exact identities.
        return 0.0 if abs(value) < Decimal("1e-35") else float(format(value, ".15g"))
    if isinstance(value, dict):
        return {k: v if k == "candidate" else _publish(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_publish(x) for x in value]
    return value


def _evaluate(spec, fit, archive=None):
    fields(spec, "estimation", ("source", "design", "policy"))
    source, design, policy = (spec[k] for k in ("source", "design", "policy"))
    weights, markup = _design(design, policy)
    simulation = _simulation(weights, fit)
    rows = _clean(source)
    early, end = design["early_end"], design["fit_end"]
    groups = (
        [r for r in rows if r.year <= early],
        [r for r in rows if early < r.year <= end],
    )
    holdout = [r for r in rows if r.year > end]
    boot = design["bootstrap"]
    _require(
        min(map(len, groups)) >= 2 * boot["block_years"] and len(holdout) >= 2,
        "design",
        "Each fit window needs at least two full blocks. Reserve at least two later years.",
    )
    means = tuple(map(_means, groups))
    main = fit(means, weights)
    estimate = _targets(means, weights, main)
    validation = _validate_moments(groups[0] + groups[1], holdout, main)
    uncertainty, pairs = _bootstrap(groups, weights, boot, fit)

    reweighted = (weights[0], tuple(4 * w for w in weights[1]))
    recent = fit(means, reweighted)
    wedge = fit(means, weights, markup)
    _require(
        0 < wedge.alpha < 1,
        "policy.markup_sensitivity",
        "The assumed markup implies an inadmissible capital elasticity.",
    )
    alternatives = {
        "late_weight_x4": _targets(means, reweighted, recent),
        "markup": _targets(means, weights, wedge, markup),
    }
    experiment = _sensitivity(policy, main, recent, wedge, pairs, archive)
    scores = max(
        item["max_scaled_score"] for item in (simulation, estimate, *alternatives.values())
    )
    _require(scores < Decimal("1e-35"), "estimate", "The weighted normal equations failed.")
    residual = max(case["equation_residual"] for case in experiment["cases"].values())
    return _publish(
        {
            "status": "estimated",
            "simulation": simulation,
            "source": {
                **_METADATA,
                "retrieved_utc": source["retrieved_utc"],
                **{
                    k: {
                        **{field: value for field, value in source[k].items() if field != "rows"},
                        "series": dict(_CODES[k]),
                        "row_count": len(source[k]["rows"]),
                        "matches_reference_rows": source[k]["rows_sha256"] == _REFERENCE[k],
                        "matches_reference_metadata": (
                            source[k]["last_modified"],
                            source[k]["file_sha256"],
                        )
                        == _RELEASE[k],
                    }
                    for k in _URL
                },
            },
            "sample": {
                name: {"first": group[0].year, "last": group[-1].year, "years": len(group)}
                for name, group in zip((*_WINDOWS, "holdout"), (*groups, holdout))
            },
            "cleaning": [
                "Validate selected CSV rows and units, remove thousands separators, align years.",
                "Require a complete panel, including one opening stock. No interpolation.",
                "Subtract production taxes net of subsidies from gross value added.",
                "Check compensation + fixed capital consumption + net surplus within USD 2 million.",
                "Average consecutive year-end net stocks. Divide by factor income before averaging.",
            ],
            "cleaned": [asdict(row) for row in rows],
            "estimate": estimate,
            "validation": validation,
            "uncertainty": uncertainty,
            "alternative_estimates": alternatives,
            "identification": {
                "at_fixed_markup": "Four share moments, two parameters, rank two.",
                "free_markup": "Only (1-alpha)/markup and annual depreciation are identified.",
                "limitations": [
                    "Nominal current-cost stocks mix price and asset-composition changes.",
                    "Constant shares omit rents, changing technology and sectoral shifts.",
                    "Block percentiles condition on the selected windows and data vintage.",
                    "Only alpha and depreciation enter the teaching OLG from these estimates.",
                    "Policy rankings are conditional model comparisons, not causal estimates.",
                ],
            },
            "policy": experiment,
            "checks": {
                "valid": True,
                "max_accounting_gap_millions": max(abs(r.accounting_gap) for r in rows),
                "max_scaled_score": scores,
                "residual": max(residual, float(scores), float(simulation["max_parameter_error"])),
                "tolerance": olg.TOLERANCE,
            },
        }
    )


def run(spec: dict) -> dict:
    """Recover synthetic parameters first, then estimate, test and run policy cases."""
    with localcontext(_CONTEXT):
        return _evaluate(spec, _fit)


def _compare(expected, recorded, path):
    # Stored policy candidates were already audited with olg.verify, without re-solving.
    if expected is recorded:
        return
    if isinstance(expected, dict):
        fields(recorded, path, tuple(expected))
        for k, value in expected.items():
            _compare(value, recorded[k], f"{path}.{k}")
    elif isinstance(expected, list):
        _require(
            isinstance(recorded, list) and len(recorded) == len(expected), path, "Wrong row count."
        )
        for i, value in enumerate(expected):
            _compare(value, recorded[i], f"{path}[{i}]")
    elif isinstance(expected, float):
        _require(
            type(recorded) in (int, float, Decimal)
            and Decimal(str(expected)) == Decimal(str(recorded)),
            path,
            "Numerical value differs from the independent calculation.",
        )
    else:
        _require(
            type(recorded) is type(expected) and recorded == expected, path, "Unexpected value."
        )


def verify(spec: dict, result: dict) -> dict:
    """Rebuild moments via implied estimates and verify every archived OLG candidate."""
    try:
        with localcontext(_CONTEXT):
            _require(isinstance(result, dict), "result", "Supply an estimation report.")
            expected = _evaluate(spec, _audit_fit, result)
            _compare(expected, result, "result")
            return expected["checks"]
    except SpecError as exc:
        return {"valid": False, "residual": 1.0, "error": exc.to_dict()}
    except (KeyError, TypeError, IndexError, ValueError, ArithmeticError):
        return {
            "valid": False,
            "residual": 1.0,
            "error": {"path": "result.policy", "message": "Malformed policy evidence."},
        }
