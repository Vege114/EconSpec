"""Compare finite policy menus under common shocks and innovation capacity paths."""

from __future__ import annotations

import math
import re
from dataclasses import replace
from itertools import pairwise

from . import data_compute as dc
from . import instruments as im
from .model import NUMBER_PATTERN, SpecError, fields

MAX_POLICIES = 8
MAX_SHOCKS = 5
MAX_CAPACITIES = 12
MAX_POINTS = 96
_ID = {"type": "string", "pattern": r"^[a-zA-Z一-鿿][a-zA-Z0-9一-鿿_-]{0,31}$"}
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_MODEL = im.MODEL_SCHEMA["properties"]
_POLICY_KEYS = ("subsidies", "data_income_tax", "household_data_share", "public_rent_share")
_BASIS = ("gross", "net")


def _object(properties, required):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


SCHEMA = _object(
    {
        "base": _MODEL["base"],
        "policies": {
            "type": "array",
            "items": _object({"id": _ID, **{k: _MODEL[k] for k in _POLICY_KEYS}}, ("id",)),
            "minItems": 1,
            "maxItems": MAX_POLICIES,
        },
        "capacities": {
            "type": "array",
            "items": _MODEL["innovation_capacity"],
            "minItems": 1,
            "maxItems": MAX_CAPACITIES,
            "uniqueItems": True,
            "description": "Optional null first, then strictly decreasing positive caps on K_c2.",
        },
        "shocks": {
            "type": "array",
            "items": _object(
                {
                    "id": _ID,
                    "parameters": {
                        **_MODEL["base"]["properties"]["parameters"],
                        "minProperties": 1,
                    },
                },
                ("id", "parameters"),
            ),
            "maxItems": MAX_SHOCKS,
            "description": "Independent overrides of base parameters. The base is always included.",
        },
        "budget": {"anyOf": [_NUMBER, {"type": "null"}]},
        "budget_basis": {"enum": list(_BASIS), "default": "gross"},
    },
    ("base", "policies"),
)


def _identifier(raw, path, seen):
    if not isinstance(raw, str) or not re.fullmatch(_ID["pattern"], raw):
        raise SpecError(
            "invalid_id", path, "Begin with a letter. Use up to 32 letters, digits, - or _."
        )
    if raw in seen:
        raise SpecError("duplicate_id", path, "Choose a distinct identifier.")
    return raw


def _menu(items, base):
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_POLICIES:
        raise SpecError("invalid_policies", "policies", f"Supply 1–{MAX_POLICIES} policies.")
    menu = {}
    for i, raw in enumerate(items):
        path = f"policies[{i}]"
        fields(raw, path, ("id",), _POLICY_KEYS)
        name = _identifier(raw["id"], path + ".id", menu)
        options = {key: raw[key] for key in _POLICY_KEYS if key in raw}
        try:
            model = im.parse({"kind": im.KIND, "base": base.to_dict(), **options})
        except SpecError as exc:
            raise SpecError(exc.code, exc.path.replace("model", path, 1), exc.message) from exc
        if model in menu.values():
            raise SpecError("duplicate_policy", path, "These instruments duplicate another policy.")
        menu[name] = model
    return menu


def _shocks(items, base):
    if not isinstance(items, list) or len(items) > MAX_SHOCKS:
        raise SpecError("invalid_shocks", "shocks", f"Supply up to {MAX_SHOCKS} shocks.")
    cases = {"base": base}
    for i, raw in enumerate(items):
        path = f"shocks[{i}]"
        fields(raw, path, ("id", "parameters"))
        name = _identifier(raw["id"], path + ".id", cases)
        change = fields(raw["parameters"], path + ".parameters", (), dc.PARAMETERS)
        if not change:
            raise SpecError("empty_shock", path + ".parameters", "Override at least one parameter.")
        try:
            settings = replace(base, **change)
        except SpecError as exc:
            raise SpecError(exc.code, exc.path.replace("model", path, 1), exc.message) from exc
        if settings in cases.values():
            raise SpecError("duplicate_shock", path, "Each parameter scenario must be distinct.")
        cases[name] = settings
    return cases


def parse_capacities(items):
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_CAPACITIES:
        raise SpecError("invalid_grid", "capacities", f"Supply 1–{MAX_CAPACITIES} capacity levels.")
    result = []
    previous = math.inf
    for i, raw in enumerate(items):
        if i == 0 and raw is None:
            result.append(None)
            continue
        path = f"capacities[{i}]"
        cap = dc.number(raw, path)
        if not 0 < cap < previous or cap > 1e308:
            raise SpecError("invalid_capacity", path, "Use strictly decreasing positive caps.")
        previous = cap
        result.append(cap)
    return result


def _check(equations, signed=()):
    residuals = {}
    for key, (lhs, rhs) in equations.items():
        if not math.isfinite(lhs) or not math.isfinite(rhs):
            raise SpecError("numeric_range", key, "Nonfinite accounting value.")
        scale = max(float(key in signed), abs(lhs), abs(rhs))
        residuals[key] = lhs / scale - rhs / scale if scale else 0.0
    worst = max(map(abs, residuals.values()))
    if worst > dc.TOL:
        raise SpecError(
            "accounting_mismatch",
            max(residuals, key=lambda k: abs(residuals[k])),
            "The independent accounting check failed.",
        )
    return {"valid": True, "residual": worst, "residuals": residuals}


def _cash(m: im.Mix, z: dict) -> dict:
    """Rebuild public financing and count the permit payment once on each side."""
    production, innovation, data = (
        z["production_subsidy"],
        z["innovation_subsidy"],
        z["data_subsidy"],
    )
    gross = math.fsum((production, innovation, data))
    net = math.fsum((gross, -z["data_tax"], -z["public_data_revenue"], -z["public_rent"]))
    permit_payment = z["K_c2"] * z["permit_price"]
    private_entry = z["p_D2_net"] * z["d"] + z["entrant_payment"] + permit_payment
    M = m.base.N + z["delta_N"]
    checks = _check(
        {
            "production": (production, m.subsidies.production_compute * (z["p_Kc"] * z["K_c1"])),
            "innovation": (innovation, m.subsidies.innovation_compute * (z["p_Kc"] * z["K_c2"])),
            "data": (data, m.subsidies.data_purchase * ((M * z["p_D1"] + z["p_D2"]) * z["d"])),
            "gross": (gross, z["subsidy"]),
            "net": (net, z["tax"]),
            "permit": (permit_payment, z["capacity_rent"]),
            "rent_distribution": (z["public_rent"] + z["household_rent"], permit_payment),
            "entry": (private_entry, z["entry_cost"]),
            "profit": (z["household_profit"] + private_entry, z["gross_profit"]),
            "data_rights": (
                z["public_data_revenue"] + z["data_tax"] + z["household_data_income"],
                z["p_d"] * z["d"],
            ),
            "household": (
                z["c"] + net,
                z["w"] + m.base.N * z["pi"] + z["household_data_income"] + z["household_rent"],
            ),
        }
    )
    return {
        "gross": gross,
        "net": net,
        "checks": checks,
        **{
            k: z[k]
            for k in (
                "production_subsidy",
                "innovation_subsidy",
                "data_subsidy",
                "data_tax",
                "public_data_revenue",
                "capacity_rent",
                "public_rent",
                "household_rent",
                "government_balance",
            )
        },
    }


def _real(p: dc.Parameters, z: dict) -> dict:
    """Recover resources and welfare using only quantities and technology."""
    storage = p.chi_s * z["d"]
    production = p.chi_c * z["K_c1"]
    innovation = p.chi_c * z["K_c2"]
    total = math.fsum((storage, production, innovation))
    loss = 0.5 * p.phi * z["d"] ** 2
    welfare = math.log(z["c"]) - loss
    log_c = (
        p.Gamma * math.log(p.N + z["delta_N"])
        + p.eta1 * math.log(z["d"])
        + (1 - p.eta1) * math.log(z["K_c1"])
    )
    checks = _check(
        {
            "labor": (total, 1.0),
            "storage": (storage, z["L_s"]),
            "compute": (production + innovation, z["L_c"]),
            "log_consumption": (log_c, math.log(z["c"])),
            "privacy": (loss, -z["privacy"]),
            "welfare": (welfare, z["W"]),
        },
        ("log_consumption", "welfare"),
    )
    return {
        "storage_labor": storage,
        "production_labor": production,
        "innovation_labor": innovation,
        "total_labor": total,
        "consumption": z["c"],
        "privacy_loss": loss,
        "welfare": welfare,
        "checks": checks,
    }


def _point(index, name, shock, model, budget, basis):
    point = {
        "index": index,
        "policy": name,
        "shock": shock,
        "capacity": model.innovation_capacity,
        "model": model.to_dict(),
    }
    try:
        result = im.solve(model)
        if not all(a["valid"] for a in (result["checks"], *result["reference_checks"].values())):
            raise SpecError("unverified_comparison", "model", "At least one audit failed.")
        z = result["candidate"]
        cash, real = _cash(model, z), _real(model.base, z)
        slack = None if budget is None else budget - cash[basis]
        if slack is not None and not math.isfinite(slack):
            raise SpecError("numeric_range", "budget", "Cannot represent this fiscal margin.")
    except SpecError as exc:
        return {**point, "status": "unsolved", "error": exc.to_dict()}
    except ArithmeticError:
        return {
            **point,
            "status": "unsolved",
            "error": SpecError("numeric_range", "model", "Accounting overflow.").to_dict(),
        }
    return {
        **point,
        "status": "verified",
        **{
            k: result[k]
            for k in ("candidate", "checks", "baseline", "neutral", "planner", "reference_checks")
        },
        "vs_baseline": result["comparison"]["vs_baseline"],
        "vs_neutral": result["comparison"]["vs_neutral"],
        "cash": cash,
        "real": real,
        "within_budget": None if slack is None else slack >= 0,
        "budget_slack": slack,
    }


def _switches(path):
    """The unconstrained demand at a slack endpoint gives the cap at the switch."""
    switches, gaps = [], []
    for high, low in pairwise(path):
        edge = {
            "policy": high["policy"],
            "shock": high["shock"],
            "upper_index": high["index"],
            "lower_index": low["index"],
        }
        if high["status"] != "verified" or low["status"] != "verified":
            gaps.append({**edge, "reason": "unsolved_endpoint"})
            continue
        a, b = high["candidate"], low["candidate"]
        if a["capacity_binding"] == b["capacity_binding"]:
            continue
        cap = a["K_c2"]
        if a["capacity_binding"] or cap < low["capacity"]:
            gaps.append({**edge, "reason": "inconsistent_branch"})
            continue
        try:
            model = replace(im.parse(high["model"]), innovation_capacity=cap)
            tie = im.solve_market(model)
            checks = im.verify(model, tie)
            if (
                tie["capacity_branch"] != "threshold"
                or not checks["valid"]
                or not checks["near_switch"]
            ):
                gaps.append({**edge, "reason": "unverified_threshold"})
                continue
        except SpecError as exc:
            gaps.append({**edge, "reason": "unsolved_threshold", "error": exc.to_dict()})
            continue
        switches.append(
            {
                **edge,
                "status": "located",
                "capacity": cap,
                "candidate": tie,
                "checks": checks,
            }
        )
    return switches, gaps


def _rank(menu, points):
    """Use a common neutral institution within every shock/cap cell."""
    rows = []
    for name in menu:
        samples = [p for p in points if p["policy"] == name]
        complete = all(p["status"] == "verified" for p in samples)
        worst = min(samples, key=lambda p: p["vs_neutral"]["delta_W"]) if complete else None
        over = any(p.get("within_budget") is False for p in samples)
        rows.append(
            {
                "policy": name,
                "status": "undetermined" if not complete else "over_budget" if over else "eligible",
                "score": worst["vs_neutral"]["delta_W"] if worst else None,
                "worst_index": worst["index"] if worst else None,
                "max_gross": max(p["cash"]["gross"] for p in samples) if complete else None,
                "max_net": max(p["cash"]["net"] for p in samples) if complete else None,
                "indices": [p["index"] for p in samples],
            }
        )
    order = {"eligible": 0, "over_budget": 1, "undetermined": 2}
    rows.sort(key=lambda x: (order[x["status"]], -(x["score"] or 0), x["max_gross"] or 0))
    best = rows[0] if rows[0]["status"] == "eligible" else None
    return {"ranking": rows, "recommendation": best}


def _cell_choice(points, shock, cap):
    """The ex post choice need not match the single, ex ante robust recommendation."""
    eligible = [
        p
        for p in points
        if p["shock"] == shock
        and p["capacity"] == cap
        and p["status"] == "verified"
        and p["within_budget"] is not False
    ]
    winner = min(
        eligible, key=lambda p: (-p["vs_neutral"]["delta_W"], p["cash"]["gross"]), default=None
    )
    return {
        "shock": shock,
        "capacity": cap,
        "eligible": len(eligible),
        "index": winner["index"] if winner else None,
        "policy": winner["policy"] if winner else None,
        "score": winner["vs_neutral"]["delta_W"] if winner else None,
    }


def run(spec: dict) -> dict:
    """Evaluate the complete product of a policy menu, shocks and a tightening path."""
    fields(
        spec, "portfolio", ("base", "policies"), ("capacities", "shocks", "budget", "budget_basis")
    )
    try:
        base = dc.parse_spec(spec["base"])
    except SpecError as exc:
        raise SpecError(exc.code, exc.path.replace("model", "base", 1), exc.message) from exc
    menu = _menu(spec["policies"], base)
    shocks = _shocks(spec.get("shocks", []), base)
    caps = parse_capacities(spec.get("capacities", [None]))
    if len(menu) * len(shocks) * len(caps) > MAX_POINTS:
        raise SpecError(
            "grid_size", "portfolio", f"Limit the combined grid to {MAX_POINTS} points."
        )
    budget = spec.get("budget")
    if budget is not None:
        budget = dc.number(budget, "budget")
        if not 0 <= budget <= 1e308:
            raise SpecError("invalid_budget", "budget", "Supply a nonnegative consumption amount.")
    basis = spec.get("budget_basis", "gross")
    if basis not in _BASIS:
        raise SpecError("invalid_basis", "budget_basis", "Select gross or net.")

    points, switches, gaps = [], [], []
    for name, policy in menu.items():
        for shock, params in shocks.items():
            path = []
            for cap in caps:
                model = replace(policy, base=params, innovation_capacity=cap)
                point = _point(len(points), name, shock, model, budget, basis)
                points.append(point)
                path.append(point)
            found, missing = _switches(path)
            switches.extend(found)
            gaps.extend(missing)

    selection = _rank(menu, points)
    solved = [p for p in points if p["status"] == "verified"]
    treated = [p for p in solved if p["cash"]["gross"] > 0]
    yes = [p["index"] for p in treated if p["vs_neutral"]["joint"] is True]
    no = [p["index"] for p in treated if p["vs_neutral"]["joint"] is False]
    reversals = [
        p["index"]
        for p in treated
        if p["vs_baseline"]["delta_W"] > 1e-10 and p["vs_neutral"]["delta_W"] < -1e-10
    ]
    return {
        "base": base.to_dict(),
        "policies": [
            {"id": name, **{k: v for k, v in m.to_dict().items() if k in _POLICY_KEYS}}
            for name, m in menu.items()
        ],
        "shocks": [
            {"id": name, "parameters": p.to_dict()["parameters"]} for name, p in shocks.items()
        ],
        "capacities": caps,
        "budget": budget,
        "budget_basis": basis,
        "points": points,
        "summary": {
            "attempted": len(points),
            "verified": len(solved),
            "unsolved": len(points) - len(solved),
            "over_budget": sum(p["within_budget"] is False for p in solved),
            "positive_subsidy": len(treated),
            "joint_improvements": len(yes),
            "joint_rejections": len(no),
            "undetermined": len(treated) - len(yes) - len(no),
            "eligible": sum(row["status"] == "eligible" for row in selection["ranking"]),
            "switches": len(switches),
        },
        "scope": "finite_grid",
        "objective": "Maximize the minimum vs_neutral.delta_W among complete, budget-feasible policies.",
        "tie_break": "lower_max_gross_then_input_order",
        **selection,
        "by_capacity": [
            {"capacity": cap, **_rank(menu, [p for p in points if p["capacity"] == cap])}
            for cap in caps
        ],
        "by_cell": [_cell_choice(points, shock, cap) for shock in shocks for cap in caps],
        "switches": switches,
        "unresolved_intervals": gaps,
        "witness": yes[0] if yes else None,
        "counterexample": no[0] if no else None,
        "baseline_reversals": reversals,
    }
