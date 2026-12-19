"""Innovation compute subsidy in the static Xie, Wei & Li (2026) economy.

Only innovation procurement receives the discount. The processor collects
the same price from both sectors, and a lump-sum household tax closes the
government account. The policy is an extension, not a reported paper result.
"""

from __future__ import annotations

import math

from . import data_compute as dc
from .model import SpecError, fields

KIND = "policy.innovation_compute"
POLICY_FIELDS = (
    "rate",
    "p_Kc1",
    "p_Kc2",
    "production_payment",
    "production_subsidy",
    "compute_bill",
    "entrant_payment",
    "subsidy",
    "tax",
    "government_balance",
    "gross_profit",
    "entry_cost",
    "household_profit",
)
CANDIDATE_FIELDS = (*dc.QUANTITIES, *dc.PRICES, *POLICY_FIELDS)


def policy_rate(rate: object) -> float:
    value = dc.number(rate, "rate")
    if not 0 <= value < 1:
        raise SpecError("invalid_rate", "rate", "Use an innovation subsidy rate in [0, 1).")
    return value


def _range_error() -> SpecError:
    return SpecError(
        "numeric_range",
        "model.parameters",
        "Cannot resolve an interior policy equilibrium. Check parameter scales and subsidy rate.",
    )


def compile_policy(p: dc.Parameters, rate: object) -> dict:
    """List the paper primitives and identify every added policy assumption."""
    rate = policy_rate(rate)
    a, b = dc.weights(p, "market")
    return {
        "model": p.to_dict(),
        "rate": rate,
        "numeraire": "consumption",
        "source": "Xie, Wei & Li (2026), DOI 10.19744/j.cnki.11-1235/f.2026.0033",
        "assumptions": {
            "target": "Only innovation compute K_c2 is eligible. No resale or relabeling.",
            "settlement": "The processor receives p_Kc on both uses. The entrant pays (1-rate)*p_Kc.",
            "financing": "The household takes its contemporaneous lump-sum tax as given. No debt or collection cost.",
            "ownership": "All net profits accrue to the household. New product-line profits finance entry inputs.",
            "welfare": "W = log(c) - phi*d^2/2. Transfers affect welfare through consumption.",
            "comparison": "Same primitives at rate 0. The planner uses the original resource constraints.",
        },
        "unknowns": ["L_s", "kappa"],
        "domain": "0 <= rate < 1, 0 < L_s < 1, 0 < kappa < 1",
        "weights": {"a": a, "b": b, "q": 1 - rate},
        "definitions": {
            "s": "L_s",
            "k": "kappa",
            "q": "1 - rate",
            "a": "1/gamma",
            "b": "1 - a",
            "h": "1 - eta2",
            "M": "N + delta_N",
            "r": "delta_N / M",
            "Gamma": "1 / (gamma - 1) + eta1",
        },
        "equations": {
            "resources": {
                "source": "Paper (10)–(14)",
                "system": [
                    "L_s + L_c = 1",
                    "d = s/chi_s",
                    "K_c = L_c/chi_c",
                    "K_c1 = (1-k)*K_c",
                    "K_c2 = k*K_c",
                ],
            },
            "technology": {
                "source": "Paper (4)–(8)",
                "system": [
                    "delta_N = N^theta * d^eta2 * K_c2^h",
                    "Y_v = d^eta1 * (K_c1/M)^(1-eta1)",
                    "c = M^(1/b)*Y_v",
                    "p_v = (c/Y_v)^(1/gamma)",
                    "pi = c/(gamma*M)",
                ],
            },
            "production": {
                "source": "Paper (5)–(7), (10) and non-eligibility assumption",
                "system": [
                    "M*p_D1*d = b*eta1*c",
                    "p_Kc1*K_c1 = b*(1-eta1)*c",
                    "p_Kc1 = p_Kc = w*chi_c",
                    "production_payment = p_Kc1*K_c1",
                    "production_subsidy = 0",
                ],
            },
            "innovation": {
                "source": "Paper (8)–(9) with policy net price",
                "system": [
                    "p_Kc2 = q*p_Kc",
                    "p_D2*d = pi*delta_N*eta2",
                    "p_Kc2*K_c2 = pi*delta_N*h",
                    "entry_cost = p_D2*d + p_Kc2*K_c2 = pi*delta_N",
                ],
            },
            "data": {
                "source": "Paper (3), (11)–(12)",
                "system": ["p_d/c = phi*d", "(M*p_D1+p_D2)*d = w*s + p_d*d"],
            },
            "government": {
                "source": "Added fiscal and settlement assumptions",
                "system": [
                    "compute_bill = p_Kc*K_c2",
                    "entrant_payment = p_Kc2*K_c2",
                    "subsidy = rate*compute_bill",
                    "entrant_payment + subsidy = compute_bill",
                    "production_payment + entrant_payment + subsidy = w*L_c",
                    "government_balance = tax - subsidy - production_subsidy = 0",
                ],
            },
            "household": {
                "source": "Paper (1)–(3), (9), (13) with a lump-sum tax",
                "system": [
                    "gross_profit = M*pi",
                    "household_profit = gross_profit - entry_cost = N*pi",
                    "c + tax = w + household_profit + p_d*d",
                    "log_c = log(c)",
                    "privacy = -phi*d^2/2",
                    "W = log_c + privacy",
                ],
            },
        },
        "derivation": [
            "Add firm and entrant data spending, then use intermediary balance and household supply to recover w/c.",
            "Divide compute expenditures by their respective price wedges before summing gross receipts.",
            "Equate the two expressions for w/c. Equate sectoral gross compute prices separately.",
        ],
        "zero_residuals": {
            "labor_17_policy": "(b*eta1+a*r*eta2)/s - phi*d/chi_s - (b*(1-eta1)+a*r*h/q)/(1-s)",
            "compute_18_policy": "a*r*h/(q*k) - b*(1-eta1)/(1-k)",
        },
    }


def _allocation(p: dc.Parameters, rate: float) -> tuple[float, float, float]:
    """Eliminate s and k given r, then solve the one-dimensional entry equation."""
    a, b = dc.weights(p, "market")
    h, q = 1 - p.eta2, 1 - rate
    B = b * (1 - p.eta1)

    def conditional(r: float) -> tuple[float, float]:
        # Only compute gets a discount. The data price adjusts endogenously.
        s = dc.storage(p, b * p.eta1 + a * r * p.eta2, B + a * r * (h / q))
        return s, a * h / (q * B + a * r * h)

    def gap(t: float) -> float:
        # t = log(delta_N/N). Cancel the no-entry boundary before taking logs.
        s, k_over_r = conditional(dc.sigmoid(t))
        log_r = min(0.0, t) - math.log1p(math.exp(-abs(t)))
        return (
            t
            - h * log_r
            - (p.theta - 1) * math.log(p.N)
            - p.eta2 * math.log(s / p.chi_s)
            - h * (math.log((1 - s) / p.chi_c) + math.log(k_over_r))
        )

    r = dc.sigmoid(dc.logit_root(gap))
    s, k_over_r = conditional(r)
    k = r * k_over_r
    if not 0 < k < 1:
        raise _range_error()
    # Avoid loss of the small production share near a full subsidy.
    production_share = 1 - k if k < 0.999 else q * B / (q * B + a * r * h)
    return s, k, production_share


def solve(p: dc.Parameters, rate: object) -> dict[str, float]:
    """Return an independently checked market allocation at the specified rate."""
    rate = policy_rate(rate)
    _, b = dc.weights(p, "market")
    try:
        s, k, production_share = _allocation(p, rate)
        d, K = s / p.chi_s, (1 - s) / p.chi_c
        K1, K2 = K * production_share, K * k
        delta = p.N**p.theta * d**p.eta2 * K2 ** (1 - p.eta2)
        M = p.N + delta
        log_c = p.Gamma * math.log(M) + p.eta1 * math.log(d) + (1 - p.eta1) * math.log(K1)
        c = math.exp(log_c)
        privacy = -0.5 * p.phi * d**2
        pi = c / (p.gamma * M)
        p2 = pi * delta * p.eta2 / d
        pc = b * (1 - p.eta1) * c / K1
        net = (1 - rate) * pc
        subsidy = rate * (pc * K2)
        row = {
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
            "W": log_c + privacy,
            "Y_v": d**p.eta1 * (K1 / M) ** (1 - p.eta1),
            "p_v": M ** (1 / (p.gamma - 1)),
            "pi": pi,
            "p_D1": b * p.eta1 * c / (M * d),
            "p_D2": p2,
            "p_Kc": pc,
            "w": pc / p.chi_c,
            "p_d": c * p.phi * d,
            "rate": rate,
            "p_Kc1": pc,
            "p_Kc2": net,
            "production_payment": pc * K1,
            "production_subsidy": 0.0,
            "compute_bill": pc * K2,
            "entrant_payment": net * K2,
            "subsidy": subsidy,
            "tax": subsidy,
            "government_balance": 0.0,
            "gross_profit": M * pi,
            "entry_cost": p2 * d + net * K2,
            "household_profit": p.N * pi,
        }
        if not all(map(math.isfinite, row.values())):
            raise _range_error()
        checks = verify(p, rate, row)
        if not checks["valid"]:
            raise _range_error()
        row["residual"] = checks["residual"]
        return row
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc


def verify(p: dc.Parameters, rate: object, candidate: dict) -> dict:
    """Check primitives, sectoral decisions and every cash flow without finding roots."""
    rate = policy_rate(rate)
    fields(candidate, "candidate", CANDIDATE_FIELDS, ("residual",))
    z = {key: dc.number(candidate[key], f"candidate.{key}") for key in CANDIDATE_FIELDS}
    s, k, d, K = z["L_s"], z["kappa"], z["d"], z["K_c"]
    K1, K2, c, y, delta = (z[key] for key in ("K_c1", "K_c2", "c", "Y_v", "delta_N"))
    if not (0 < s < 1 and 0 < k < 1 and min(d, K, K1, K2, c, y, delta, z["L_c"]) > 0):
        raise SpecError("invalid_candidate", "candidate", "Expected an interior allocation.")
    pv, pi, p1, p2, pc, pd, w = (z[key] for key in dc.PRICES)
    pc1, pc2, tax, subsidy = (z[key] for key in ("p_Kc1", "p_Kc2", "tax", "subsidy"))
    if min(pv, pi, p1, p2, pc, w, pc1, pc2) <= 0 or pd < 0:
        raise SpecError(
            "invalid_candidate", "candidate", "Use positive prices and profit, p_d ≥ 0."
        )
    residuals = {}

    def check(name: str, lhs: float, rhs: float, *, level=False) -> None:
        if not (math.isfinite(lhs) and math.isfinite(rhs)):
            raise _range_error()
        # Small transfers should not escape verification by falling below an
        # absolute tolerance. For signed log utility use a unit scale floor.
        scale = max(float(level), abs(lhs), abs(rhs))
        residuals[name] = lhs / scale - rhs / scale if scale else 0.0

    try:
        M = p.N + delta
        r, h, q = delta / M, 1 - p.eta2, 1 - rate
        a, b = 1 / p.gamma, (p.gamma - 1) / p.gamma
        check("policy_rate", z["rate"], rate)
        check("net_rate", 1 - z["rate"], q)
        check("labor", s + z["L_c"], 1.0)
        check("storage", d * p.chi_s, s)
        check("compute", K * p.chi_c, z["L_c"])
        check("compute_split", K1 + K2, K)
        check("innovation_share", K2 / K, k)
        check("entry_8", delta, p.N**p.theta * d**p.eta2 * K2**h)
        check("production_6", y, d**p.eta1 * (K1 / M) ** (1 - p.eta1))
        check("ces_4", math.log(c), math.log(y) + math.log(M) / b, level=True)
        check("consumption", math.log(c), z["log_c"], level=True)
        check("privacy", z["privacy"], -0.5 * p.phi * d**2)
        check("welfare_13", z["W"], z["log_c"] + z["privacy"], level=True)
        check(
            "labor_17_policy",
            (b * p.eta1 + a * r * p.eta2) / s,
            p.phi * d / p.chi_s + (b * (1 - p.eta1) + a * r * h / q) / (1 - s),
        )
        # Use K1/K instead of subtracting k from one near full subsidy.
        check("compute_18_policy", a * r * h / (q * k), b * (1 - p.eta1) / (K1 / K))
        check("supply_3", pd / c, p.phi * d)
        check("final_demand_5", pv, (c / y) ** (1 / p.gamma))
        check("final_revenue", M * pv * y, c)
        check("profit_7", pi + p1 * d + pc1 * K1 / M, pv * y)
        check("line_profit", p.gamma * M * pi, c)
        check("firm_data", p1 * d, b * pv * y * p.eta1)
        check("firm_compute", pc1 * K1 / M, b * pv * y * (1 - p.eta1))
        check("entrant_data", p2 * d, pi * delta * p.eta2)
        check("entrant_compute", pc2 * K2, pi * delta * h)
        check("entry_profit_9", pi * delta, p2 * d + pc2 * K2)
        check("processor_10", pc, w * p.chi_c)
        check("intermediary_12", (M * p1 + p2) * d, w * s + pd * d)

        # Reconcile the two sectors separately before aggregating the processor's receipts.
        check("production_price", pc1, pc)
        check("production_payment", z["production_payment"], pc1 * K1)
        check("production_subsidy", z["production_subsidy"], 0.0)
        check("innovation_price", pc2, q * pc)
        check("innovation_gross", z["compute_bill"], pc * K2)
        check("innovation_net", z["entrant_payment"], pc2 * K2)
        check("subsidy_formula", subsidy, rate * pc * K2)
        check("innovation_settlement", z["entrant_payment"] + subsidy, z["compute_bill"])
        check(
            "processor_receipts",
            z["production_payment"] + z["entrant_payment"] + subsidy,
            w * z["L_c"],
        )
        check("government_budget", tax, subsidy + z["production_subsidy"])
        check(
            "government_balance", z["government_balance"] + subsidy + z["production_subsidy"], tax
        )
        check("balanced_budget", z["government_balance"], 0.0)
        check("gross_profit", z["gross_profit"], M * pi)
        check("entry_cost", z["entry_cost"], p2 * d + z["entrant_payment"])
        check("profit_ownership", z["household_profit"], p.N * pi)
        check("profit_distribution", z["household_profit"] + z["entry_cost"], z["gross_profit"])
        check("budget_2_policy", c + tax, w + z["household_profit"] + pd * d)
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
