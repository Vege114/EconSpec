"""Present-value control for Diamond allocations, independent of transition solving.

Uses only primitives and published initial and next-period stocks. This module
does not import the equilibrium engine, pricing equations or its verifier.
"""

from decimal import Decimal, localcontext
from fractions import Fraction


def _d(x):
    q = Fraction(str(x))
    return Decimal(q.numerator) / Decimal(q.denominator)


def audit(model, candidate):
    with localcontext() as ctx:
        ctx.prec = 56
        p = {k: _d(v) for k, v in model["parameters"].items()}
        a, A, b = p["alpha"], p["productivity"], p["beta"]
        keep = 1 - p["depreciation"]
        g = 1 + p["population_growth"]
        base = p.get("baseline_tax", Decimal(0))
        policy = p["payroll_tax"]
        k0 = p["initial_capital"]
        errors = {}

        def check(key, x, expected):
            actual = _d(x)
            scale = max(abs(actual), abs(expected), Decimal("1e-35"))
            errors[key] = float(abs(actual - expected) / scale)

        def price(k):
            y = A * k**a
            return (1 - a) * y, keep + a * y / k

        def household(key, row, tax):
            k, x = map(_d, (row["capital"], row["next_capital"]))
            w, _ = price(k)
            w1, R1 = price(x)
            H = (1 - tax) * w + g * tax * w1 / R1
            young = H / (1 + b)
            retirement = b * R1 * young
            check(key + ".young", row["young_consumption"], young)
            check(key + ".old", row["retirement_consumption"], retirement)
            check(
                key + ".budget",
                _d(row["young_consumption"]) + _d(row["retirement_consumption"]) / R1,
                H,
            )
            check(key + ".saving", row["saving"], g * x)
            check(key + ".net_income", young + g * x, (1 - tax) * w)
            return H, R1

        w0, R0 = price(k0)
        gains = candidate["comparison"]
        initial = (policy - base) * w0 / (R0 * k0 + base * w0)
        check("initial_old", gains["initial_old"]["consumption_equivalent"], initial)
        for t in range(model["periods"] + 1):
            steady = t == model["periods"]
            label = "steady" if steady else f"birth[{t}]"
            values = []
            for name, tax in (("baseline", base), ("policy", policy)):
                side = candidate[name]
                row = side["steady"] if steady else side["path"][t]
                expected_stock = (
                    row["next_capital"]
                    if steady
                    else (side["path"][t - 1]["next_capital"] if t else k0)
                )
                check(label + "." + name + ".stock", row["capital"], _d(expected_stock))
                values.append(household(label + "." + name, row, tax))
            (Hb, Rb), (Hp, Rp) = values
            change = gains["steady"] if steady else gains["cohorts"][t]
            cev = Hp / Hb * (Rp / Rb) ** (b / (1 + b)) - 1
            # The published stock is rounded to binary64. Use the relative
            # scale of the gross factor when checking a near-zero difference.
            errors[label + ".welfare"] = float(
                abs(_d(change["consumption_equivalent"]) - cev) / max(1, abs(cev))
            )
        worst = max(errors, key=errors.get)
        return {
            "valid": errors[worst] <= 1e-10,
            "largest_error": errors[worst],
            "condition": worst,
            "equations": len(errors),
            "residuals": errors,
        }
