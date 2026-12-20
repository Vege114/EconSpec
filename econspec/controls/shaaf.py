"""Independent, target-free numerical check of Shaaf's Solow worksheet.

The sole argument to run is the frozen input-map.json. Work in output space:
invert capital requirements numerically for each row, find the positive
replacement balance for each saving rate, and maximize sustainable consumption
by interval search. Only the Python standard library is required.
"""

from decimal import Context, Decimal, localcontext


def _zero(balance):
    """Bracket then bisect the positive crossing from negative to positive."""
    lo, hi = Decimal(0), Decimal(1)
    while balance(hi) < 0:
        lo, hi = hi, 2 * hi
    if balance(hi) == 0:
        return hi
    for _ in range(160):
        mid = (lo + hi) / 2
        gap = balance(mid)
        if gap == 0:
            return mid
        if gap < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _maximum(consumption):
    """Bracket the peak of a strictly concave function, then narrow by thirds."""
    lo, hi = Decimal(0), Decimal(1)
    while consumption(hi) > consumption(hi / 2):
        hi *= 2
    for _ in range(160):
        left, right = (2 * lo + hi) / 3, (lo + 2 * hi) / 3
        if consumption(left) < consumption(right):
            lo = left
        else:
            hi = right
    return (lo + hi) / 2


def run(inputs: dict) -> dict:
    """Return model predictions only, with no artifact reads or solver imports."""
    with localcontext(Context(prec=64)):
        p = {key: Decimal(str(cell["value"])) for key, cell in inputs["parameters"].items()}
        rates = {s["id"]: Decimal(str(s["saving_rate"])) for s in inputs["scenarios"]}
        if p["population_growth"] or p["efficiency_growth"]:
            raise ValueError("The frozen exercise specifies zero population and efficiency growth")
        scale, alpha, d = p["productivity"], p["alpha"], p["depreciation"]
        if not (scale > 0 and 0 < alpha < 1 and 0 < d <= 1):
            raise ValueError("Expected A > 0, 0 < alpha < 1, and 0 < d <= 1")
        if set(rates) != {"s1", "s2"} or not all(0 < rate <= 1 for rate in rates.values()):
            raise ValueError("Expected the two positive saving rates s1 and s2")

        def capital(y):
            return (y / scale) ** (1 / alpha)

        golden_y = _maximum(lambda y: y - d * capital(y))
        golden_k = capital(golden_y)
        solutions = {}
        for name, rate in rates.items():
            # Dividing the replacement bill by y excludes the zero fixed point.
            y = _zero(lambda output, s=rate: d * capital(output) / output - s)
            k = capital(y)
            solutions[name] = {
                "k_star": k,
                "y_star": y,
                "i_star": d * k,
                "c_star": y - d * k,
                "k_golden": golden_k,
            }
        change = {
            key: float(solutions["s2"][key] - value) for key, value in solutions["s1"].items()
        }
        steady = {
            name: {key: float(value) for key, value in values.items()}
            for name, values in solutions.items()
        }

        table_grid = inputs["table"]["k"]
        figure_grids = {
            fig: range(max(inputs["figures"][fig]["capital_labels"]) + 1) for fig in ("6", "7")
        }
        grid = sorted(set(table_grid).union(*figure_grids.values()))
        rows, alternatives = {}, []
        for k in grid:
            if k < 0:
                raise ValueError("Capital per worker must be nonnegative")
            y = _zero(lambda output, stock=k: capital(output) - stock) if k else Decimal(0)
            replacement = d * k
            row = {
                "k": k,
                "y": float(y),
                "I": float(replacement),
                "c_prime": float(y - replacement),
            }
            options = {"k": k, "c_replacement": row["c_prime"]}
            for j, scenario in enumerate(("s1", "s2"), start=1):
                consumption = (1 - rates[scenario]) * y
                investment = y - consumption
                following = (1 - d) * k + investment
                row[f"{scenario}_y"] = float(investment)
                row[f"Gk{j}"] = float((following - k) / k) if k else None
                options[f"c_{scenario}"] = float(consumption)
                options[f"delta_k{j}"] = float(following - k)
                options[f"gross_Gk{j}"] = float(following / k) if k else None
            row["c"] = options["c_s1"]
            rows[k] = row
            alternatives.append(options)

        # Check the returned precision against the forward equations.
        a, A, delta = float(alpha), float(scale), float(d)
        residuals = {
            "production": max(abs(r["y"] - A * k**a) for k, r in rows.items()),
            "replacement": max(abs(r["I"] - delta * k) for k, r in rows.items()),
            "sustainable": max(abs(r["y"] - r["I"] - r["c_prime"]) for r in rows.values()),
            "golden_rule": abs(a * A * float(golden_k) ** (a - 1) - delta),
        }
        for j, name in enumerate(("s1", "s2"), start=1):
            rate, star = float(rates[name]), steady[name]
            residuals[f"saving_{name}"] = max(
                abs(r[f"{name}_y"] - rate * r["y"]) for r in rows.values()
            )
            residuals[f"balance_{name}"] = max(
                abs(r["y"] - options[f"c_{name}"] - r[f"{name}_y"])
                for r, options in zip(rows.values(), alternatives)
            )
            residuals[f"growth_{name}"] = max(
                abs(k * r[f"Gk{j}"] - r[f"{name}_y"] + r["I"]) for k, r in rows.items() if k
            )
            residuals[f"steady_{name}"] = max(
                abs(star["y_star"] - A * star["k_star"] ** a),
                abs(star["i_star"] - delta * star["k_star"]),
                abs(star["i_star"] - rate * star["y_star"]),
                abs(star["y_star"] - star["c_star"] - star["i_star"]),
            )

        return {
            "rows": [rows[k] for k in table_grid],
            "steady": steady,
            "counterfactual": change,
            "figures": {fig: [rows[k].copy() for k in ks] for fig, ks in figure_grids.items()},
            "alternatives": alternatives,
            "diagnostics": {"max_residual": max(residuals.values()), "residuals": residuals},
            "assumptions": {
                "productivity": "Use the worksheet normalization for A. No A cell is given.",
                "steady": "Select the positive fixed point. The origin is also stationary.",
                "counterfactual": "Use the s2 minus s1 difference in positive steady states.",
                "phase": "Supplement (8) with k_next=(1-d)k+i. Read Gk as (k_next-k)/k. "
                "The denominator is unspecified. Also report changes and gross factors. "
                "Ratios at zero capital are undefined.",
                "consumption": "Read c as consumption under s1 and c_prime as y-I. Neither "
                "heading selects a rate. Keep both saving-based consumptions and "
                "replacement-based consumption as candidates for either heading.",
                "figures": "Number plots by worksheet order. Infer unit capital steps from zero "
                "through the last numeric label, assigning the second bin of Figure 7 "
                "to zero. Series identities and vertical measurements are unavailable "
                "in the input map. All series are candidate predictions.",
            },
        }
