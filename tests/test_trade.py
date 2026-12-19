"""Cross-border compute, nonrival licences and primitive market accounts."""

import json
import math
import unittest
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, replay, trade

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "compute_trade.json"


def example():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def scenario(**common):
    raw = example()
    for country in raw["countries"]:
        country.update(common)
    return raw


def equilibrium(spec):
    return trade.solve(trade.parse(spec))["candidate"]["countries"]


class TradeTests(unittest.TestCase):
    def test_cross_platform_rounding_applies_to_audit_not_allocations(self):
        raw = example()
        record = call_tool("export_experiment", {"model": raw})
        data = record["result"]["solution"]
        for regime, report in data["reference_checks"].items():
            with self.subTest(regime=regime):
                # A few ulps in exp/log can change a zero residual to 2e-16.
                residuals = report["residuals"]
                residuals["labor_demand.North"] += 2.22e-16
                report["residual"] += 2.22e-16
                self.assertEqual(replay(record)["status"], "reproduced")
                invalid = deepcopy(record)
                audit = invalid["result"]["solution"]["reference_checks"][regime]
                audit["residuals"]["labor_demand.North"] += 1e-8
                with self.assertRaises(SpecError):
                    replay(invalid)
        # A nonzero import duty in a tariff-free benchmark is still a change.
        data["duty_free"]["countries"]["North"]["tariff_revenue"] = 2.22e-16
        with self.assertRaises(SpecError) as err:
            replay(record)
        self.assertTrue(err.exception.path.endswith("duty_free.countries.North.tariff_revenue"))

    def test_compilation_sources_and_record(self):
        raw = example()
        raw["countries"][0]["source"] = "Teaching notes, scenario A"
        raw["countries"][1]["tariff"] = "7/100"
        args = {"model": raw}
        clean = call_tool("validate_model", args)["model"]
        self.assertEqual(clean["countries"][1]["tariff"], 0.07)
        self.assertEqual(clean, trade.parse(clean).to_dict())
        problem = call_tool("compile_model", args)
        self.assertEqual(problem["model_origin"], "original_extension")
        d = problem["diagnostics"]
        self.assertEqual(d["unknowns"], d["active_equations"])
        self.assertEqual(d["structural_rank"], d["unknowns"])
        rows = {r["id"]: r for r in problem["equations"]}
        self.assertEqual(len(rows), len(problem["equations"]))
        self.assertEqual(rows["license.North"]["source"], raw["countries"][0]["source"])
        self.assertEqual(rows["license.South"]["source"], raw["source"])
        self.assertFalse(rows["labor_market.North"]["used_for_closure"])
        self.assertTrue(rows["trade_balance.North"]["used_for_closure"])
        self.assertFalse(rows["trade_balance.South"]["used_for_closure"])
        self.assertEqual(rows["normalization"]["variables"], ["wage.South"])
        refs = {key for row in rows.values() for key in row["variables"]}
        self.assertEqual(refs, set(problem["variables"]))

        record = call_tool("export_experiment", args)
        self.assertEqual(replay(json.loads(json.dumps(record)))["status"], "reproduced")
        solution = record["result"]["solution"]
        self.assertEqual(solution, call_tool("solve_equilibrium", args))
        self.assertEqual(
            solution["checks"],
            call_tool("verify_trade", {**args, "candidate": solution["candidate"]}),
        )
        record["result"]["solution"]["open"]["countries"]["South"]["royalty_inflow"] = 0
        with self.assertRaises(SpecError) as err:
            replay(record)
        self.assertTrue(err.exception.path.endswith("open.countries.South.royalty_inflow"))

    def test_physical_and_financial_flows(self):
        raw = example()
        rows = equilibrium(raw)
        north, south = rows["North"], rows["South"]
        self.assertEqual(north["license_branch"], "capped")
        self.assertEqual(north["access"], 0.32)
        self.assertGreater(north["access_shadow"], 0)
        self.assertEqual(south["license_branch"], "interior")
        self.assertAlmostEqual(south["access"], (0.35 * 1.4 - 0.27) / (1.35 * 0.27 * 1.4))
        self.assertEqual(south["access_shadow"], 0)
        self.assertGreater(north["import_value"], north["export_value"])
        self.assertGreater(north["royalty_inflow"], north["royalty_outflow"])
        for n, country in enumerate(raw["countries"]):
            z = rows[country["id"]]
            partner = raw["countries"][1 - n]
            other = rows[partner["id"]]
            self.assertAlmostEqual(z["compute_labor"] + z["service_labor"], country["labor"])
            self.assertAlmostEqual(
                z["compute_output"],
                z["domestic_compute"] + other["imported_compute"] + z["shipping_loss"],
            )
            self.assertAlmostEqual(z["export_value"], other["import_value"])
            self.assertAlmostEqual(z["royalty_paid"], z["royalty_outflow"] + z["royalty_retained"])
            self.assertAlmostEqual(z["royalty_inflow"], other["royalty_outflow"])
            self.assertAlmostEqual(z["rebate"], country["tariff"] * z["import_value"])
            self.assertAlmostEqual(
                z["import_value"] - z["export_value"], z["royalty_inflow"] - z["royalty_outflow"]
            )
            self.assertAlmostEqual(
                z["income"],
                z["wage"] * country["labor"]
                + z["rebate"]
                + z["royalty_retained"]
                + z["royalty_inflow"],
            )
            self.assertAlmostEqual(z["consumption"] * z["service_price"], z["income"])
            self.assertAlmostEqual(
                z["data_available"], country["data"] + z["access"] * partner["data"]
            )
            self.assertAlmostEqual(
                z["privacy"], country["outbound_privacy"] * other["data_read"] ** 2 / 2
            )
            self.assertAlmostEqual(z["W"], math.log(z["per_capita"]) - z["privacy"])

    def test_comparators_are_new_equilibria(self):
        m = trade.parse(example())
        result = trade.solve(m)
        self.assertTrue(result["checks"]["valid"])
        for name, override in (
            ("open", {"inbound_access": 1}),
            ("restricted", {"inbound_access": 0}),
            ("duty_free", {"tariff": 0}),
        ):
            reference = trade.parse(scenario(**override))
            row = result[name]
            self.assertEqual(row, trade.solve(reference)["candidate"])
            self.assertEqual(trade.verify(reference, row), result["reference_checks"][name])
            self.assertFalse(trade.verify(m, row)["valid"])
            same = trade.solve(reference)["comparison"]["vs_" + name]["North"]
            self.assertEqual(same["delta_W"], 0)
            self.assertIsNone(same["welfare_gain"])
        south = result["comparison"]["vs_open"]["South"]
        self.assertTrue(south["welfare_gain"])
        self.assertLess(south["delta_per_capita"], 0)
        self.assertLess(south["delta_privacy"], 0)
        self.assertFalse(result["comparison"]["vs_open"]["North"]["welfare_gain"])
        for z in result["restricted"]["countries"].values():
            self.assertEqual(z["license_branch"], "closed")
            self.assertEqual(z["data_read"], 0)
            self.assertEqual(z["royalty_inflow"], 0)
            self.assertGreater(z["imported_compute"], 0)
        for z in result["duty_free"]["countries"].values():
            self.assertEqual(z["tariff_revenue"], 0)
            self.assertGreater(z["shipping_loss"], 0)

    def test_symmetric_closed_form_and_cobb_limit(self):
        for sigma in (1, math.nextafter(1, 2), 3.0, 9):
            raw = scenario(
                labor=2,
                compute_productivity=1,
                service_productivity=1,
                compute_share="1/3",
                home_weight=0.6,
                substitution=sigma,
                data=1,
                data_elasticity=0,
                royalty=0,
                tariff=0,
                iceberg=1,
            )
            for row in equilibrium(raw).values():
                for key in (
                    "wage",
                    "service_price",
                    "compute_price",
                    "import_price",
                    "compute_index",
                    "per_capita",
                ):
                    self.assertAlmostEqual(row[key], 1)
                self.assertAlmostEqual(row["income"], 2)
                self.assertAlmostEqual(row["service_labor"], 4 / 3)
                self.assertAlmostEqual(row["compute_labor"], 2 / 3)
                self.assertAlmostEqual(row["domestic_compute"], 0.4)
                self.assertAlmostEqual(row["imported_compute"], 0.4 * 2 / 3)
                self.assertAlmostEqual(row["W"], 0)
                self.assertEqual(row["license_branch"], "unused")
                self.assertEqual(row["shipping_loss"], 0)

    def test_asymmetric_cobb_against_exact_household_system(self):
        # With both elasticities equal to one, import expenditure shares are constants.
        raw = scenario(substitution=1, inbound_access=0.125)
        rows = equilibrium(raw)
        f, h, m, labor = [], [], [], []
        for country, foreign in zip(raw["countries"], reversed(raw["countries"])):
            self.assertEqual(rows[country["id"]]["license_branch"], "capped")
            q = {k: Fraction(str(v)) for k, v in country.items() if k != "id"}
            rate = Fraction(str(foreign["royalty"])) / 8
            h.append(Fraction(str(foreign["origin_ownership"])) * rate)
            m.append((1 - rate) * q["compute_share"] * (1 - q["home_weight"]) / (1 + q["tariff"]))
            f.append(1 - rate + h[-1] - q["tariff"] * m[-1])
            labor.append(q["labor"])
        ratio = (m[1] + h[1]) / (m[0] + h[0])
        south_income = labor[1] / (f[1] - h[0] * ratio)
        north_income = ratio * south_income
        wage = (f[0] * north_income - h[1] * south_income) / labor[0]
        self.assertAlmostEqual(rows["North"]["wage"], float(wage), places=12)
        self.assertAlmostEqual(rows["North"]["income"], float(north_income), places=12)
        self.assertAlmostEqual(rows["South"]["income"], float(south_income), places=12)
        near = equilibrium(scenario(substitution=1 + 1e-12, inbound_access=0.125))
        for k in rows:
            for field in ("per_capita", "compute_index", "wage", "imported_compute"):
                self.assertAlmostEqual(near[k][field], rows[k][field], places=10)

    def test_relative_wage_by_independent_labor_market_bisection(self):
        # Solve the two household budgets at trial wages and clear only North labor.
        # This oracle does not use the engine's current-account reduction.
        raw = scenario(inbound_access=0.125)
        countries = raw["countries"]

        def excess(w):
            prices = (
                w / countries[0]["compute_productivity"],
                1 / countries[1]["compute_productivity"],
            )
            local, imported, f, h = [], [], [], []
            for n, i in enumerate(countries):
                j = countries[1 - n]
                rate = j["royalty"] / 8
                h.append(rate * j["origin_ownership"])
                power = 1 - i["substitution"]
                x = i["home_weight"] * prices[n] ** power
                y = (1 - i["home_weight"]) * (
                    i["iceberg"] * (1 + i["tariff"]) * prices[1 - n]
                ) ** power
                imported.append((1 - rate) * i["compute_share"] * y / ((x + y) * (1 + i["tariff"])))
                local.append(
                    (1 - rate) * (1 - i["compute_share"] + i["compute_share"] * x / (x + y))
                )
                f.append(1 - (rate - h[-1]) - i["tariff"] * imported[-1])
            det = f[0] * f[1] - h[0] * h[1]
            pay0, pay1 = w * countries[0]["labor"], countries[1]["labor"]
            e0 = (f[1] * pay0 + h[1] * pay1) / det
            e1 = (f[0] * pay1 + h[0] * pay0) / det
            return local[0] * e0 + imported[1] * e1 - pay0

        low, high = 0.01, 100
        self.assertGreater(excess(low), 0)
        self.assertLess(excess(high), 0)
        for _ in range(65):
            mid = (low + high) / 2
            if excess(mid) > 0:
                low = mid
            else:
                high = mid
        self.assertAlmostEqual(equilibrium(raw)["North"]["wage"], (low + high) / 2, places=12)

    def test_licence_corners_and_shadow(self):
        for delta, fee, cap, expected, branch in (
            (0.5, 0, 0, 0, "closed"),
            (0, 0, 0.5, 0, "unused"),
            (0.5, 0.5, 1, 0, "unused"),
            (0.5, 0.6, 0.8, 0, "unused"),
            (0.5, 0, 0.8, 0.8, "capped"),
            (0.5, 0.2, 1, 1, "capped"),
            (0.5, 0.25, 1, 2 / 3, "interior"),
        ):
            raw = scenario(data_elasticity=delta, data=1, royalty=fee, inbound_access=cap)
            row = equilibrium(raw)["North"]
            self.assertEqual(row["license_branch"], branch)
            self.assertAlmostEqual(row["access"], expected)
            right = delta / (1 + cap) - fee / (1 - fee * cap)
            self.assertAlmostEqual(row["access_shadow"], max(0, right))
        row = equilibrium(
            scenario(data_elasticity=0.5, data=1, royalty=math.nextafter(0.5, 0), inbound_access=1)
        )["North"]
        self.assertEqual(row["license_branch"], "interior")
        self.assertGreater(row["access"], 0)
        self.assertLess(row["access"], 1e-14)
        x = 0.32
        objective = lambda u: math.log(1 - 0.14 * u) + 0.4 * math.log(1.4 + u)
        derivative = (objective(x + 1e-6) - objective(x - 1e-6)) / (2e-6)
        self.assertAlmostEqual(
            derivative, equilibrium(example())["North"]["access_shadow"], places=9
        )

    def test_ownership_and_free_licensing(self):
        local = equilibrium(scenario(origin_ownership=0))
        origin = equilibrium(scenario(origin_ownership=1))
        self.assertNotAlmostEqual(local["North"]["wage"], origin["North"]["wage"])
        for name, row in local.items():
            self.assertEqual(row["access"], origin[name]["access"])
            self.assertEqual(row["royalty_outflow"], 0)
            self.assertEqual(row["royalty_retained"], row["royalty_paid"])
            self.assertAlmostEqual(row["export_value"], row["import_value"])
            self.assertEqual(origin[name]["royalty_retained"], 0)
            self.assertEqual(origin[name]["royalty_outflow"], origin[name]["royalty_paid"])
        free = trade.solve(trade.parse(scenario(royalty=0)))
        for name, row in free["candidate"]["countries"].items():
            closed = free["restricted"]["countries"][name]
            self.assertEqual(row["royalty_paid"], 0)
            self.assertEqual(row["wage"], closed["wage"])
            self.assertGreater(row["per_capita"], closed["per_capita"])
            self.assertAlmostEqual(free["open"]["countries"][name]["data_available"], 2.4)

    def test_privacy_is_an_external_cost_to_the_origin(self):
        raw = example()
        base = equilibrium(raw)
        raw["countries"][1]["outbound_privacy"] = 0
        result = trade.solve(trade.parse(raw))
        south = result["candidate"]["countries"]["South"]
        self.assertEqual(result["candidate"]["countries"]["North"], base["North"])
        for field in ("per_capita", "wage", "access", "royalty_inflow"):
            self.assertEqual(south[field], base["South"][field])
        self.assertAlmostEqual(south["W"] - base["South"]["W"], base["South"]["privacy"])
        self.assertFalse(result["comparison"]["vs_open"]["South"]["welfare_gain"])

    def test_numeraire_and_country_order(self):
        raw = example()
        original = equilibrium(raw)
        raw["countries"].reverse()
        reverse = equilibrium(raw)
        raw["numeraire"] = "North"
        normalized = equilibrium(raw)
        self.assertEqual(normalized["North"]["wage"], 1)
        scale = original["North"]["wage"]
        for name, before in original.items():
            for k in (
                "per_capita",
                "W",
                "compute_bundle",
                "data_read",
                "imported_compute",
                "exported_compute",
                "shipping_loss",
                "service_labor",
            ):
                self.assertAlmostEqual(before[k], reverse[name][k])
                self.assertAlmostEqual(before[k], normalized[name][k])
            for k in (
                "income",
                "wage",
                "service_price",
                "export_value",
                "tariff_revenue",
                "royalty_paid",
            ):
                self.assertAlmostEqual(before[k], normalized[name][k] * scale)

    def test_all_fields_independently_checked(self):
        m = trade.parse(example())
        candidate = trade.solve(m)["candidate"]
        with (
            patch.object(trade, "_allocation", side_effect=AssertionError),
            patch.object(trade, "_license", side_effect=AssertionError),
        ):
            self.assertTrue(trade.verify(m, candidate)["valid"])
            for name, row in candidate["countries"].items():
                for k, v in row.items():
                    with self.subTest(country=name, field=k):
                        edited = deepcopy(candidate)
                        edited["residual"] = 0
                        edited["countries"][name][k] = (
                            "unused" if k == "license_branch" else v * 1.02 if v else 0.01
                        )
                        self.assertFalse(trade.verify(m, edited)["valid"])

    def test_tiny_and_zero_accounts(self):
        for scale in (0, 1e-22):
            m = trade.parse(scenario(royalty=scale, tariff=scale))
            candidate = trade.solve(m)["candidate"]
            for k in (
                "royalty_paid",
                "royalty_retained",
                "royalty_outflow",
                "royalty_inflow",
                "tariff_revenue",
                "rebate",
            ):
                edited = deepcopy(candidate)
                row = edited["countries"]["North"]
                self.assertEqual(row[k] > 0, scale > 0)
                row[k] = 0 if scale else 1e-22
                self.assertFalse(trade.verify(m, edited)["valid"])

    def test_almost_perfect_substitutes_still_require_the_correct_mix(self):
        m = trade.parse(
            scenario(
                labor=1,
                compute_productivity=1,
                service_productivity=1,
                compute_share=0.5,
                home_weight=0.5,
                substitution=1e12,
                data=1,
                data_elasticity=0,
                tariff=0,
                iceberg=1,
                royalty=0,
            )
        )
        candidate = trade.solve(m)["candidate"]
        for row in candidate["countries"].values():
            row["domestic_compute"] = 0.375
            for field in (
                "imported_compute",
                "exported_compute",
                "import_value",
                "export_value",
                "external_payments",
                "external_receipts",
            ):
                row[field] = 0.125
        checks = trade.verify(m, candidate)
        self.assertLess(checks["residuals"]["sourcing.North"], checks["tolerance"])
        self.assertGreater(checks["residuals"]["sourcing_ratio.North"], 0.9)
        self.assertFalse(checks["valid"])

        # A one-ulp change in the invoice can support a different mix at
        # those quoted prices. Actual wages and trade costs still rule it out.
        price = math.nextafter(1, 2)
        imports = 0.5 / (1 + math.exp(1e12 * math.log(price)))
        for row in candidate["countries"].values():
            row["import_price"] = price
            row["domestic_compute"] = 0.5 - imports
            for field in (
                "imported_compute",
                "exported_compute",
                "import_value",
                "export_value",
                "external_payments",
                "external_receipts",
            ):
                row[field] = imports
        checks = trade.verify(m, candidate)
        self.assertLess(checks["residuals"]["sourcing_ratio.North"], checks["tolerance"])
        self.assertGreater(checks["residuals"]["sourcing_cost.North"], 1e-4)
        self.assertFalse(checks["valid"])

    def test_invalid_inputs_and_unrepresentable_flows(self):
        for key, value in (
            ("labor", False),
            ("home_weight", 0),
            ("home_weight", 1),
            ("compute_share", 0),
            ("compute_productivity", 0),
            ("service_productivity", -1),
            ("data", "NaN"),
            ("data_elasticity", "1.00000000000000001"),
            ("royalty", 1),
            ("tariff", -0.01),
            ("iceberg", ".999999999999999999"),
            ("substitution", 0.9),
            ("origin_ownership", -1),
            ("outbound_privacy", -1),
            ("inbound_access", 2),
            ("source", " "),
            ("unknown", 0),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(SpecError):
                trade.parse(scenario(**{key: value}))
        raw = example()
        for change in (
            {"countries": []},
            {"countries": raw["countries"] * 2},
            {"numeraire": "East"},
            {"countries": [raw["countries"][0]] * 2},
            {"source": None},
        ):
            with self.assertRaises(SpecError):
                trade.parse({**raw, **change})
        with self.assertRaises(SpecError) as err:
            trade.solve(trade.parse(scenario(tariff=1e200, substitution=7)))
        self.assertEqual(err.exception.code, "numeric_range")
        m = trade.parse(raw)
        for invalid in (None, {}, {"countries": {}}, {"countries": {"North": {}, "South": {}}}):
            with self.assertRaises(SpecError):
                trade.verify(m, invalid)
        row = trade.solve(m)["candidate"]
        row["countries"]["North"]["wage"] = True
        with self.assertRaises(SpecError):
            trade.verify(m, row)


if __name__ == "__main__":
    unittest.main()
