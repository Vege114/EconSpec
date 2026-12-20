"""Independent static price, transfers, growth accounting and tamper tests."""

import json
import math
import unittest
from contextlib import ExitStack
from copy import deepcopy
from decimal import localcontext
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, climate, network
from econspec.jsonio import decode_json, encode_json

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def example():
    return json.loads((EXAMPLES / "climate.json").read_text(encoding="utf-8"))


def short():
    s = example()
    s["transition"]["periods"] = 2
    return s


def leaves(obj):
    for k, v in obj.items() if isinstance(obj, dict) else enumerate(obj):
        if isinstance(v, (list, dict)):
            for path in leaves(v):
                yield k, *path
        else:
            yield (k,)


def grain_excess(price):
    """Original farm and workshop FOCs with L=2 and K=1/2, independent of sales feedback."""
    grain = 16 * 0.95 / price
    tools = (32 * (price - 0.4)) ** (1 / 3)
    workshop_sales = (price - 0.4) * tools
    tax = 0.5 * (0.1 * grain + 0.8 * tools)
    workers = 0.95 * grain / 2 + workshop_sales / 4 + 0.75 * tax
    owners = workshop_sales / 2 + 0.25 * tax
    return 0.75 * workers + 0.375 * owners + workshop_sales / 4 - grain


class ClimateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = climate.parse(example())
        cls.r = climate.solve(cls.m)
        cls.z = cls.r["candidate"]

    def test_compiled_sources_and_portable_numbers(self):
        self.assertEqual(climate.parse(self.m.to_dict()), self.m)
        compiled = climate.compile_problem(self.m)
        rows = compiled["equations"]
        self.assertEqual({r["id"] for r in rows}, set(self.r["checks"]["residuals"]))
        self.assertEqual(len(rows), len(self.r["checks"]["residuals"]))
        self.assertTrue(all(r["expression"] and r["source"] for r in rows))
        self.assertEqual(self.r["status"], "verified")
        self.assertTrue(self.r["converged"] and self.r["checks"]["valid"])
        self.assertLess(self.r["checks"]["residual"], 1e-13)
        self.assertEqual(self.r["checks"]["violations"], [])
        decoded = decode_json(encode_json(self.z, pretty=True).encode())
        self.assertTrue(climate.verify(self.m, decoded)["valid"])
        json.dumps([compiled, climate.MODEL_SCHEMA, climate.CANDIDATE_SCHEMA], allow_nan=False)

    def test_static_zero_tax_matches_original_network_and_zero_policy_change(self):
        base = json.loads((EXAMPLES / "production_network.json").read_text(encoding="utf-8"))
        self.assertEqual(self.m.base.to_dict(), base)
        z = self.z["baseline"]["static"]
        original = network.solve(network.parse(base))["candidate"]
        self.assertEqual({k: z[k] for k in original}, original)
        self.assertEqual(z["total_emissions"], 4)
        self.assertEqual(z["emissions"], {"farm": 0.8, "workshop": 3.2})
        self.assertEqual(z["tax_revenue"], 0)
        for change in ({"carbon_tax": 0}, {"emissions_intensity": {"grain": 0, "tools": 0}}):
            model = climate.parse({**short(), **change})
            pair = climate.solve(model)["candidate"]
            self.assertEqual(pair["policy"], pair["baseline"])
            for section in pair["comparison"].values():
                for value in section.values():
                    self.assertFalse(any(value.values()) if isinstance(value, dict) else value)
            if "emissions_intensity" in change:
                self.assertEqual(pair["policy"]["summary"]["terminal_carbon"], 0)

    def test_solve_static_by_independent_quantity_bisection(self):
        lo, hi = 1, 3
        self.assertLess(grain_excess(lo), 0)
        self.assertGreater(grain_excess(hi), 0)
        for _ in range(60):
            mid = (lo + hi) / 2
            if grain_excess(mid) < 0:
                lo = mid
            else:
                hi = mid
        price = (lo + hi) / 2
        row = self.z["policy"]["static"]
        self.assertAlmostEqual(row["prices"]["tools"], price, places=13)
        self.assertAlmostEqual(row["firms"]["farm"]["output"], 16 * 0.95 / price, places=13)
        self.assertAlmostEqual(
            row["firms"]["workshop"]["output"], (32 * (price - 0.4)) ** (1 / 3), places=13
        )
        self.assertAlmostEqual(row["total_emissions"], 3.72871521259986)
        self.assertAlmostEqual(row["tax_revenue"], 1.86435760629993)
        change = self.z["comparison"]["static"]
        self.assertAlmostEqual(change["consumption_equivalent"]["workers"], 0.084110532522758)
        self.assertAlmostEqual(change["consumption_equivalent"]["owners"], -0.14361975578330)

    def test_carbon_revenue_equals_physical_tax_and_per_capita_refunds(self):
        for case, tax in (("baseline", 0), ("policy", 0.5)):
            for row in [self.z[case]["static"], *self.z[case]["path"]]:
                revenue = row["tax_revenue"]
                emissions = (
                    0.1 * row["firms"]["farm"]["output"] + 0.8 * row["firms"]["workshop"]["output"]
                )
                self.assertAlmostEqual(revenue, tax * emissions)
                self.assertAlmostEqual(revenue, sum(row["taxes"].values()))
                self.assertAlmostEqual(revenue, sum(row["rebates"].values()))
                self.assertEqual(row["government_balance"], 0)
                self.assertAlmostEqual(row["rebates"]["workers"] / 3, row["rebates"]["owners"])
                for h, weights, pop in (
                    ("workers", (0.75, 0.25), 3),
                    ("owners", (0.375, 0.625), 1),
                ):
                    c = row["allocations"][h]
                    level = (c["grain"] / pop) ** weights[0] * (c["tools"] / pop) ** weights[1]
                    self.assertAlmostEqual(row["welfare"][h], math.log(level))

    def test_capital_carbon_productivity_and_final_demand_growth(self):
        for case in ("baseline", "policy"):
            path = self.z[case]["path"]
            self.assertEqual(len(path), 51)
            k, m = 0.5, 0
            for t, row in enumerate(path):
                self.assertEqual(row["t"], t)
                self.assertAlmostEqual(k, row["capital"])
                self.assertAlmostEqual(m, row["carbon"])
                scale = 1.01**t / (1 + 0.0001 * m**2)
                self.assertAlmostEqual(row["productivity_factor"], scale)
                self.assertAlmostEqual(row["damage"], 1 - 1 / (1 + 0.0001 * m**2))
                investment = 0.2 * row["prices"]["capital"] * k / row["prices"]["tools"]
                self.assertEqual(row["investments"]["workers"], 0)
                self.assertAlmostEqual(investment, row["investments"]["owners"])
                farm, workshop = row["firms"]["farm"], row["firms"]["workshop"]
                self.assertAlmostEqual(
                    farm["output"], 4 * scale * math.sqrt(2 * farm["inputs"]["tools"])
                )
                self.assertAlmostEqual(
                    workshop["output"], 4 * scale * (k * workshop["inputs"]["grain"]) ** 0.25
                )
                quantity = (
                    farm["output"]
                    - workshop["inputs"]["grain"]
                    + 2 * (workshop["output"] - farm["inputs"]["tools"])
                )
                self.assertAlmostEqual(row["real_gdp"], quantity)
                k = 0.9 * k + investment
                m = 0.9 * m + row["total_emissions"]
            summary = self.z[case]["summary"]
            self.assertAlmostEqual(summary["terminal_capital"], k)
            self.assertAlmostEqual(summary["terminal_carbon"], m)
            self.assertAlmostEqual(
                summary["cumulative_emissions"], sum(row["total_emissions"] for row in path)
            )
            self.assertAlmostEqual(
                summary["annualized_growth"],
                (path[-1]["real_gdp"] / path[0]["real_gdp"]) ** (1 / 50) - 1,
            )
            for h in self.m.population:
                value = sum(0.95**t * row["welfare"][h] for t, row in enumerate(path))
                self.assertAlmostEqual(value, summary["discounted_welfare"][h])

    def test_switching_off_damages_reverses_growth_effect(self):
        spec = example()
        spec["transition"]["damage_coefficient"] = 0
        no_damage = climate.solve(climate.parse(spec))["candidate"]
        self.assertEqual(no_damage["comparison"]["static"], self.z["comparison"]["static"])
        delta = self.z["comparison"]["transition"]
        self.assertGreater(delta["delta_annualized_growth"], 0)
        self.assertLess(delta["delta_cumulative_emissions"], 0)
        self.assertLess(delta["delta_terminal_capital"], 0)
        self.assertLess(no_damage["comparison"]["transition"]["delta_annualized_growth"], 0)
        for h, gain in delta["delta_discounted_welfare"].items():
            self.assertAlmostEqual(
                math.expm1(gain / sum(0.95**t for t in range(51))),
                delta["consumption_equivalent"][h],
            )

    def test_editable_network_order_population_and_investment_good(self):
        s = short()
        for key in ("factors", "goods", "households", "firms", "markets"):
            s["base"][key].reverse()
        s["population"] = {"workers": 2, "owners": 2}
        s["base"]["numeraire"] = "tools"
        s["transition"].update(
            capital_factor="labor", investment_good="grain", initial_carbon=5, discount=1
        )
        row = climate.solve(climate.parse(s))["candidate"]["policy"]["path"][0]
        self.assertEqual(row["rebates"]["workers"], row["rebates"]["owners"])
        self.assertEqual(row["capital"], 2)
        self.assertEqual(row["prices"]["tools"], 1)
        self.assertEqual(row["investments"]["owners"], 0)
        self.assertGreater(row["investments"]["workers"], 0)
        self.assertGreater(row["damage"], 0)
        del s["transition"]
        static = climate.solve(climate.parse(s))["candidate"]
        self.assertEqual(set(static["policy"]), {"static"})
        self.assertEqual(set(static["comparison"]), {"static"})

    def test_disabling_reinvestment_and_growth_recovers_network_each_date(self):
        spec = short()
        spec["transition"].update(
            reinvestment_rate=0, depreciation=0, damage_coefficient=0, productivity_growth=0
        )
        pair = climate.solve(climate.parse(spec))["candidate"]
        for case in ("baseline", "policy"):
            for row in pair[case]["path"]:
                self.assertEqual({k: row[k] for k in pair[case]["static"]}, pair[case]["static"])
                self.assertEqual(row["next_capital"], 0.5)
                self.assertEqual(row["investment"], 0)
                self.assertEqual(row["damage"], 0)
            self.assertEqual(pair[case]["summary"]["annualized_growth"], 0)

    def test_audit_checks_each_scalar_without_new_equilibrium(self):
        m = climate.parse(short())
        pair = climate.solve(m)["candidate"]
        with ExitStack() as stack:
            for name in ("_regime", "_feedback", "_prices", "_spot", "_compare"):
                stack.enter_context(patch.object(climate, name, side_effect=AssertionError))
            for name in ("_system", "solve"):
                stack.enter_context(patch.object(network, name, side_effect=AssertionError))
            self.assertTrue(climate.verify(m, pair)["valid"])
            for case, paths in (
                ("policy", [("static",), ("path", 1), ("summary",)]),
                ("comparison", [("static",), ("transition",)]),
            ):
                for prefix in paths:
                    section = pair[case]
                    for k in prefix:
                        section = section[k]
                    for tail in leaves(section):
                        path = (*prefix, *tail)
                        changed = deepcopy(pair)
                        obj = changed[case]
                        for k in path[:-1]:
                            obj = obj[k]
                        k = path[-1]
                        obj[k] += 1 if k == "t" else 0.01
                        with self.subTest(case=case, path=path):
                            self.assertFalse(climate.verify(m, changed)["valid"])

    def test_mutations_to_dates_balanced_dividends_and_very_small_taxes(self):
        m = climate.parse(short())
        pair = climate.solve(m)["candidate"]
        row = pair["policy"]["path"][1]
        row["rebates"]["workers"] -= 0.1
        row["rebates"]["owners"] += 0.1
        report = climate.verify(m, pair)
        self.assertIn("policy.path[1].rebate.workers", report["violations"])
        self.assertNotIn("policy.path[1].rebates", report["violations"])
        self.assertEqual(report["worst_at"]["rebate.workers"], "policy.path[1]")
        row["government_balance"] = 1e-30
        pair["baseline"]["path"][0]["next_carbon"] += 1
        report = climate.verify(m, pair)
        self.assertIn("policy.path[1].government_balance", report["violations"])
        self.assertIn("baseline.path[0].carbon_law", report["violations"])
        self.assertIn("baseline.path[1].carbon", report["violations"])
        tiny = climate.parse({**short(), "carbon_tax": "1e-17"})
        with localcontext(prec=6):
            z = climate.solve(tiny)["candidate"]
        self.assertGreater(z["policy"]["static"]["tax_revenue"], 0)
        z["policy"]["static"]["tax_revenue"] = 0
        self.assertFalse(climate.verify(tiny, z)["valid"])

    def test_invalid_inputs_and_unresolved_price(self):
        for group, key, value in [
            (None, "kind", "x"),
            (None, "carbon_tax", -1),
            (None, "carbon_tax", 10),
            ("population", "owners", 0),
            ("emissions_intensity", "tools", -1),
            ("transition", "periods", True),
            ("transition", "periods", 1),
            ("transition", "discount", 0),
            ("transition", "damage_coefficient", -1),
            ("transition", "initial_carbon", -1),
            ("transition", "retention", "11/10"),
            ("transition", "productivity_growth", -1),
            ("transition", "reinvestment_rate", 1),
            ("transition", "depreciation", 1),
            ("transition", "capital_factor", "unused"),
            ("transition", "investment_good", "labor"),
            ("base", "numeraire", "capital"),
            ("base", "unknown", 1),
        ]:
            spec = short()
            row = spec[group] if group else spec
            row[key] = value
            path = f"model.{group}.{key}" if group else f"model.{key}"
            with self.subTest(key=key, value=value), self.assertRaises(SpecError) as caught:
                climate.parse(spec)
            self.assertEqual(caught.exception.path, path)
        spec = short()
        spec["base"]["firms"][0]["inputs"] = {"labor": "1/2"}
        spec["base"]["firms"][1]["inputs"] = {"capital": "1/2"}
        spec["emissions_intensity"] = {"grain": 0, "tools": 100}
        with self.assertRaises(SpecError) as caught:
            climate.solve(climate.parse(spec))
        self.assertEqual(caught.exception.code, "no_interior_price")
