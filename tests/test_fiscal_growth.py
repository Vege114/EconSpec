"""Independent shooting and market checks for the fiscal growth example."""

import json
import math
import unittest
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

from econspec import dynamic

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "fiscal_growth.json"


def shoot(spec):
    """Eliminate prices and choose c[0] to satisfy the liquidation condition.

    No model parser, symbolic differentiation, Newton rows or reported prices
    enter this control calculation. The initial bracket is for this example.
    """
    p = {k: float(Fraction(v["value"])) for k, v in spec["parameters"].items()}
    a, beta, keep = p["alpha"], p["beta"], 1 - p["delta"]
    labor = (1 - p["labor_rate"]) * (1 - a) / p["chi"]

    def path(c):
        k = spec["states"]["k"]["initial"]
        z = spec["states"]["knowledge"]["initial"]
        history = []
        for t, g in enumerate(spec["series"]["research"]):
            scale = z ** p["eta"] * k**a
            if t:
                # The right side falls with next consumption through hours.
                lo, hi = 0, 4
                for _ in range(58):
                    x = (lo + hi) / 2
                    y = scale * (labor * scale / x) ** ((1 - a) / (1 + a))
                    if x < beta * c * (keep + a * y / k):
                        lo = x
                    else:
                        hi = x
                c = (lo + hi) / 2
            hours = (labor * scale / c) ** (1 / (1 + a))
            y = scale * hours ** (1 - a)
            investment = y - c - g
            wage = (1 - a) * y / hours
            k = keep * k + investment
            z = (1 - p["decay"]) * z + g
            history.append(
                {
                    "c": c,
                    "hours": hours,
                    "w": wage,
                    "y": y,
                    "investment": investment,
                    "next_k": k,
                    "next_knowledge": z,
                }
            )
        return k - beta * p["weight"] * c, history

    lo, hi = 1.0, 1.05
    if not path(lo)[0] > 0 > path(hi)[0]:
        raise AssertionError("The independent initial consumption bracket failed.")
    for _ in range(55):
        mid = (lo + hi) / 2
        if path(mid)[0] > 0:
            lo = mid
        else:
            hi = mid
    error, history = path((lo + hi) / 2)
    if abs(error) > 1e-11:
        raise AssertionError("Shooting did not match the terminal condition.")
    value = 0
    for t, v in enumerate(history):
        v["q"] = beta * v["c"] / history[t + 1]["c"] if t + 1 < len(history) else 1 / p["salvage"]
        value += beta**t * (math.log(v["c"]) - p["chi"] * v["hours"] ** 2 / 2)
    value += beta ** len(history) * p["weight"] * math.log(p["salvage"] * history[-1]["next_k"])
    return history, value


class FiscalGrowthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = json.loads(EXAMPLE.read_bytes())
        cls.research = deepcopy(cls.base)
        cls.research["series"]["research"][0] = 0.14
        cls.borrowing = deepcopy(cls.base)
        cls.borrowing["series"]["issuance"][0] = 0.37

    def candidate(self, spec):
        model = dynamic.parse(spec)
        result = dynamic.solve(model)
        self.assertTrue(result["converged"], result["solver"])
        candidate = result["candidate"]
        checks = dynamic.verify(model, candidate)
        self.assertTrue(checks["valid"])
        self.assertLess(checks["residual"], 1e-9)
        self.assertFalse(checks["optimality_proved"])
        return candidate

    def test_shooting_and_government_budget(self):
        for spec in (self.base, self.research):
            solved = self.candidate(spec)
            path, utility = shoot(spec)
            self.assertAlmostEqual(solved["utilities"]["family"], utility, delta=1e-9)
            debt = spec["states"]["debt"]["initial"]
            discounted_surplus, discount = 0, 1
            for t, (node, expected) in enumerate(zip(solved["nodes"], path, strict=True)):
                v = node["values"]
                for name, x in expected.items():
                    self.assertAlmostEqual(v[name], x, delta=1e-9, msg=f"t={t}, {name}")
                for mu in ("mu_family_budget", "mu_firm_installation"):
                    self.assertAlmostEqual(node["multipliers"][mu], 1 / expected["c"], delta=1e-9)
                issue = spec["series"]["issuance"][t]
                g = spec["series"]["research"][t]
                tax = 0.12 * expected["w"] * expected["hours"]
                for name in ("bonds", "debt"):
                    self.assertAlmostEqual(node["states"][name], debt, delta=1e-9)
                    self.assertAlmostEqual(v["next_" + name], issue, delta=1e-9)
                self.assertAlmostEqual(v["labor_tax"], tax, delta=1e-9)
                self.assertAlmostEqual(
                    v["levy"], g + debt - tax - expected["q"] * issue, delta=1e-9
                )
                discounted_surplus += discount * (v["labor_tax"] + v["levy"] - g)
                discount *= expected["q"]
                debt = issue
            self.assertEqual(debt, 0)
            self.assertAlmostEqual(discounted_surplus, 0.3, delta=1e-9)

    def test_research_cost_before_knowledge_gain(self):
        before, after = (self.candidate(s) for s in (self.base, self.research))
        a, b = ([n["values"] for n in r["nodes"]] for r in (before, after))
        self.assertLess(b[0]["investment"], a[0]["investment"])
        self.assertLess(b[0]["c"], a[0]["c"])
        self.assertGreater(b[1]["w"], a[1]["w"])
        self.assertGreater(b[1]["y"], a[1]["y"])
        self.assertGreater(after["utilities"]["family"], before["utilities"]["family"])
        for t, (x, y) in enumerate(zip(a, b, strict=True)):
            self.assertAlmostEqual(y["next_knowledge"] - x["next_knowledge"], 0.04 * 0.9**t)

    def test_debt_timing_changes_levies_at_market_prices(self):
        before, after = (self.candidate(s) for s in (self.base, self.borrowing))
        self.assertAlmostEqual(before["utilities"]["family"], after["utilities"]["family"])
        for t, (x, y) in enumerate(zip(before["nodes"], after["nodes"], strict=True)):
            a, b = x["values"], y["values"]
            for name in ("c", "hours", "investment", "w", "q", "y", "next_k", "next_knowledge"):
                self.assertAlmostEqual(a[name], b[name], delta=1e-9)
            change = {0: -0.05 * a["q"], 1: 0.05}.get(t, 0)
            self.assertAlmostEqual(b["levy"] - a["levy"], change, delta=1e-9)

    def test_terminal_auction_and_liquidation_value(self):
        # Separate the liquidation price from beta, which equals 1/salvage
        # in the baseline. A terminal levy offsets all new bond claims.
        changed = deepcopy(self.base)
        changed["parameters"]["salvage"]["value"] = "6/5"
        changed["series"]["issuance"][-1] = 0.12
        before, after = (self.candidate(s) for s in (self.base, changed))
        a, b = (r["nodes"][-1]["values"] for r in (before, after))
        self.assertAlmostEqual(b["q"], 5 / 6, delta=1e-9)
        self.assertAlmostEqual(b["next_bonds"], 0.12, delta=1e-9)
        self.assertAlmostEqual(b["next_debt"], 0.12, delta=1e-9)
        self.assertAlmostEqual(b["levy"] - a["levy"], -0.1, delta=1e-9)
        self.assertAlmostEqual(b["next_k"], a["next_k"], delta=1e-9)
        gain = 0.96**6 * 3.5 * math.log((6 / 5) / (25 / 24))
        self.assertAlmostEqual(
            after["utilities"]["family"] - before["utilities"]["family"], gain, delta=1e-9
        )

    def test_verify_detects_spurious_resources_prices_and_inheritance(self):
        model = dynamic.parse(self.base)
        solution = self.candidate(self.base)
        for t, block, key, error in (
            (0, "values", "y", "system.goods"),
            (0, "values", "q", "system.treasury"),
            (1, "states", "knowledge", "inherit.knowledge"),
            (1, "states", "debt", "inherit.debt"),
            (5, "values", "next_k", "stationarity.firm.next_k"),
        ):
            altered = deepcopy(solution)
            altered["nodes"][t][block][key] += 0.01
            checks = dynamic.verify(model, altered)
            self.assertFalse(checks["valid"])
            self.assertGreater(abs(checks["residuals"][f"n{t}.{error}"]), checks["tolerance"])
