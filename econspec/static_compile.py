"""Compile economic primitives to named equations and a reduced linear solve."""

from . import production, solver
from .static_model import StaticEconomy


def _structural_rank(rows: list[dict]) -> int:
    """Maximum bipartite matching of equation and variable occurrences."""
    matched = {}

    def augment(i, seen):
        for var in rows[i]["variables"]:
            if var in seen:
                continue
            seen.add(var)
            if var not in matched or augment(matched[var], seen):
                matched[var] = i
                return True
        return False

    return sum(augment(i, set()) for i in range(len(rows)))


def compile_static(model: StaticEconomy) -> dict:
    goods, factor = model.goods, model.factor
    reduced = production.revenue_system(model) if factor else solver.compile_model(model.exchange())
    dropped = reduced["dropped_market"]
    variables = {f"p.{g}": "positive" for g in goods}
    rows = []

    def equation(name, text, refs, source, active=True):
        rows.append(
            {
                "id": name,
                "expression": text,
                "variables": refs,
                "source": source,
                "used_for_closure": active,
            }
        )

    for h in model.households:
        income = f"I.{h.id}"
        variables[income] = "positive"
        receipts = {f"p.{g}": q for g, q in h.endowment.items() if q}
        receipts.update({f"profit.{f.id}": f.owners[h.id] for f in model.firms if f.owners[h.id]})
        rhs = " + ".join(f"({q})*{k}" for k, q in receipts.items())
        equation(f"income.{h.id}", f"{income} = {rhs}", [income, *receipts], h.source)
        spending, refs = [], [income]
        for g in goods:
            c, p = f"c.{h.id}.{g}", f"p.{g}"
            variables[c] = "positive" if h.shares[g] else "nonnegative"
            spending.append(f"{p}*{c}")
            refs.extend((p, c))
            equation(
                f"demand.{h.id}.{g}",
                f"{p}*{c} = ({h.shares[g]})*{income}",
                [p, c] + ([income] if h.shares[g] else []),
                h.source,
            )
        equation(f"budget.{h.id}", f"{' + '.join(spending)} = {income}", refs, h.source, False)
    for f in model.firms:
        x, y, pi = (f"{v}.{f.id}" for v in ("input", "output", "profit"))
        p, w = f"p.{f.output}", f"p.{factor}"
        variables.update({x: "positive", y: "positive", pi: "positive"})
        equation(f"technology.{f.id}", f"{y} = ({f.productivity})*sqrt({x})", [y, x], f.source)
        equation(f"optimality.{f.id}", f"2*{w}*{y} = {p}*({f.productivity})^2", [w, y, p], f.source)
        equation(f"profit.{f.id}", f"{pi} = {p}*{y} - {w}*{x}", [pi, p, y, w, x], f.source)
    sources = model.raw.get("market_sources", {})
    for g in goods:
        buyers = [f"c.{h.id}.{g}" for h in model.households]
        if g == factor:
            buyers.extend(f"input.{f.id}" for f in model.firms)
        sellers = [f"output.{f.id}" for f in model.firms if f.output == g]
        rhs = " + ".join([str(model.resources[g]), *sellers])
        equation(
            f"market.{g}",
            f"{' + '.join(buyers)} = {rhs}",
            buyers + sellers,
            sources.get(g, f"model.markets[{model.raw['markets'].index(g)}]"),
            g != dropped,
        )
    unit = f"p.{model.numeraire}"
    equation("normalization", f"{unit} = 1", [unit], "model.numeraire")
    active = [row for row in rows if row["used_for_closure"]]
    return {
        "goods": list(goods),
        "numeraire": model.numeraire,
        "parameters": {k: str(v) for k, v in model.parameters.items()},
        "variables": variables,
        "equations": rows,
        "reduced_system": reduced,
        "diagnostics": {
            "unknowns": len(variables),
            "active_equations": len(active),
            "structural_rank": _structural_rank(active),
            "dropped_market": dropped,
            "existence": "check_positive_solution",
            "uniqueness": "at_most_one_positive_normalized_equilibrium",
            "basis": "sales_feedback_column_sum_at_most_half"
            if factor
            else "positive_exchange_shares",
        },
    }
