"""Cross-policy comparisons share a neutral market, a shock and a physical cap."""

import json
import math
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, portfolio
from econspec import instruments as im
from econspec.jsonio import MAX_INPUT, decode_json, encode_json
from econspec.records import make_record


def example():
    path = Path(__file__).resolve().parents[1] / "examples" / "policy_portfolio.json"
    return json.loads(path.read_text(encoding="utf-8"))


def small(*policies, **kwargs):
    return {"base": example()["base"], "policies": list(policies), **kwargs}


class PortfolioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = example()
        cls.result = portfolio.run(cls.spec)

    def test_complete_product_and_common_references(self):
        result = self.result
        self.assertEqual(self.spec, example())
        self.assertEqual(result["scope"], "finite_grid")
        self.assertEqual(result["summary"]["attempted"], 60)
        self.assertEqual(result["summary"]["verified"], 60)
        self.assertEqual(result["summary"]["eligible"], 3)
        self.assertEqual(result["summary"]["over_budget"], 15)
        self.assertEqual(len(result["by_cell"]), 15)
        controls = {}
        for index, row in enumerate(result["points"]):
            self.assertEqual(row["index"], index)
            key = (row["shock"], row["capacity"])
            pair = (row["neutral"], row["planner"])
            self.assertEqual(pair, controls.setdefault(key, pair))
            self.assertTrue(row["checks"]["valid"])
            self.assertTrue(all(x["valid"] for x in row["reference_checks"].values()))
            self.assertEqual(
                row["vs_neutral"]["delta_W"], row["candidate"]["W"] - row["neutral"]["W"]
            )
        self.assertEqual(len(controls), 15)
        # Shocks are independent changes to the original model, never cumulative.
        self.assertEqual(result["shocks"][1]["parameters"]["chi_c"], 0.25)
        self.assertEqual(result["shocks"][2]["parameters"]["chi_c"], 0.2)

    def test_welfare_reversal_and_verified_counterexamples(self):
        result = self.result
        self.assertEqual(len(result["baseline_reversals"]), 15)
        point = result["points"][48]
        self.assertEqual((point["policy"], point["shock"], point["capacity"]), ("mix", "base", 0.9))
        self.assertAlmostEqual(point["vs_baseline"]["delta_W"], 0.031776092, places=8)
        self.assertAlmostEqual(point["vs_neutral"]["delta_W"], -0.064104977, places=8)
        self.assertIs(point["vs_baseline"]["joint"], True)
        self.assertIs(point["vs_neutral"]["joint"], False)
        for key, expected in (("witness", True), ("counterexample", False)):
            point = result["points"][result[key]]
            self.assertGreater(point["cash"]["gross"], 0)
            self.assertIs(point["vs_neutral"]["joint"], expected)
            model = im.parse(point["model"])
            self.assertTrue(im.verify(model, point["candidate"])["valid"])
            self.assertTrue(im.verify(model.neutral(), point["neutral"])["valid"])
            self.assertTrue(im.verify(model.baseline(), point["baseline"])["valid"])
            self.assertTrue(im.verify_planner(model, point["planner"])["valid"])

    def test_worst_case_selection_and_known_shock_selection_differ(self):
        result = self.result
        best = result["recommendation"]
        self.assertEqual(best["policy"], "data")
        self.assertAlmostEqual(best["score"], 0.005455608, places=8)
        self.assertEqual(len(best["indices"]), 15)
        self.assertLessEqual(best["max_gross"], result["budget"])
        self.assertEqual(result["by_cell"][0]["policy"], "innovation")
        self.assertEqual(result["by_cell"][3]["policy"], "data")
        for decision in [result, *result["by_capacity"]]:
            for row in decision["ranking"]:
                points = [result["points"][i] for i in row["indices"]]
                if "capacity" in decision:
                    self.assertTrue(all(p["capacity"] == decision["capacity"] for p in points))
                worst = min(points, key=lambda p: p["vs_neutral"]["delta_W"])
                self.assertEqual(row["score"], worst["vs_neutral"]["delta_W"])
                self.assertEqual(row["worst_index"], worst["index"])
                self.assertEqual(
                    row["status"] == "eligible", all(p["within_budget"] for p in points)
                )

    def test_distinguish_subsidies_net_funding_and_physical_resources(self):
        item = self.result["points"][48]
        cash, real = item["cash"], item["real"]
        self.assertAlmostEqual(cash["gross"], 0.54092864, places=7)
        self.assertAlmostEqual(cash["net"], -0.45985552, places=7)
        self.assertEqual(cash["net"], item["candidate"]["tax"])
        self.assertTrue(cash["checks"]["valid"])
        self.assertTrue(real["checks"]["valid"])
        self.assertAlmostEqual(cash["capacity_rent"], cash["public_rent"] + cash["household_rent"])
        self.assertAlmostEqual(real["total_labor"], 1.0)
        self.assertAlmostEqual(
            real["welfare"], math.log(real["consumption"]) - real["privacy_loss"]
        )
        self.assertFalse(item["within_budget"])
        r = portfolio.run({**self.spec, "budget_basis": "net"})
        self.assertEqual(r["summary"]["eligible"], 4)
        self.assertTrue(r["points"][48]["within_budget"])
        self.assertEqual(r["points"][48]["cash"], cash)
        self.assertEqual(r["points"][48]["real"], real)
        self.assertEqual(r["points"][48]["vs_neutral"], item["vs_neutral"])

    def test_permit_rent_transfer_does_not_consume_labor_or_lower_welfare_again(self):
        rates = {"innovation_compute": "1/4"}
        spec = small(
            {"id": "家庭", "subsidies": rates},
            {"id": "公共", "subsidies": rates, "public_rent_share": 1},
            capacities=["1/2"],
            budget=0,
        )
        gross = portfolio.run(spec)
        self.assertIsNone(gross["recommendation"])
        self.assertIsNone(gross["by_cell"][0]["index"])
        result = portfolio.run({**spec, "budget_basis": "net"})
        self.assertEqual(result["recommendation"]["policy"], "公共")
        private, public = result["points"]
        self.assertEqual(private["real"], public["real"])
        for point in (private, public):
            self.assertEqual(point["vs_baseline"]["delta_W"], 0)
            self.assertEqual(point["vs_baseline"]["delta_K_c2"], 0)
            self.assertAlmostEqual(
                point["vs_baseline"]["delta_capacity_rent"], point["cash"]["gross"]
            )
        self.assertAlmostEqual(public["vs_baseline"]["delta_tax"], 0)
        self.assertAlmostEqual(private["vs_baseline"]["delta_tax"], private["cash"]["gross"])

    def test_same_retained_share_separate_data_revenues(self):
        spec = small(
            {"id": "tax", "data_income_tax": "1/5"},
            {"id": "rights", "household_data_share": "4/5"},
        )
        result = portfolio.run(spec)
        self.assertIsNone(result["budget"])
        self.assertIsNone(result["witness"])
        self.assertIsNone(result["counterexample"])
        tax, rights = result["points"]
        self.assertIsNone(tax["within_budget"])
        self.assertIsNone(tax["budget_slack"])
        self.assertEqual(tax["real"], rights["real"])
        self.assertGreater(tax["cash"]["data_tax"], 0)
        self.assertEqual(tax["cash"]["public_data_revenue"], 0)
        self.assertEqual(rights["cash"]["data_tax"], 0)
        self.assertAlmostEqual(tax["cash"]["data_tax"], rights["cash"]["public_data_revenue"])

    def test_switches_are_verified_at_the_unconstrained_quantity(self):
        r = self.result
        self.assertEqual(r["summary"]["switches"], 8)
        self.assertEqual(r["unresolved_intervals"], [])
        for item in r["switches"]:
            low = r["points"][item["lower_index"]]
            high = r["points"][item["upper_index"]]
            self.assertEqual(high["index"] + 1, low["index"])
            self.assertTrue(low["candidate"]["capacity_binding"])
            self.assertFalse(high["candidate"]["capacity_binding"])
            self.assertEqual(high["candidate"]["K_c2"], item["capacity"])
            model = replace(im.parse(high["model"]), innovation_capacity=item["capacity"])
            check = im.verify(model, item["candidate"])
            self.assertTrue(check["valid"] and check["near_switch"])
            self.assertEqual(check["capacity_branch"], "threshold")
            self.assertEqual(item["candidate"]["permit_price"], 0)
        spec = small({"id": "none"}, capacities=[None, r["switches"][0]["capacity"], 0.5])
        self.assertEqual(len(portfolio.run(spec)["switches"]), 1)

    def test_failed_cap_blocks_switch_and_full_menu_recommendation(self):
        solve = im.solve

        def simulated(m):
            if m.innovation_capacity == 1:
                raise SpecError("numeric_range", "model", "Simulated numerical failure.")
            return solve(m)

        spec = small(self.spec["policies"][1], capacities=[None, 1, 0.5])
        with patch.object(im, "solve", side_effect=simulated):
            result = portfolio.run(spec)
        self.assertEqual(result["summary"]["unsolved"], 1)
        self.assertEqual(result["switches"], [])
        self.assertEqual(len(result["unresolved_intervals"]), 2)
        self.assertEqual(result["ranking"][0]["status"], "undetermined")
        self.assertIsNone(result["recommendation"])
        self.assertIsNotNone(result["by_capacity"][0]["recommendation"])
        self.assertIsNone(result["by_capacity"][1]["recommendation"])

    def test_failed_external_change_is_not_silently_omitted(self):
        spec = small(
            self.spec["policies"][1],
            shocks=[{"id": "extreme", "parameters": {"eta2": 0.001, "chi_c": 40}}],
        )
        result = portfolio.run(spec)
        self.assertEqual(result["points"][0]["status"], "verified")
        self.assertEqual(result["points"][1]["status"], "unsolved")
        self.assertIn("error", result["points"][1])
        self.assertIsNone(result["recommendation"])
        self.assertIsNone(result["ranking"][0]["score"])

    def test_reject_double_counted_rent_or_extra_welfare_deduction(self):
        point = self.result["points"][48]
        model = im.parse(point["model"])
        entry = dict(point["candidate"])
        entry["entry_cost"] += entry["capacity_rent"]
        with self.assertRaises(SpecError):
            portfolio._cash(model, entry)
        welfare = dict(point["candidate"])
        welfare["W"] -= welfare["tax"]
        with self.assertRaises(SpecError):
            portfolio._real(model.base, welfare)

    def test_full_grid_fits_pretty_record_and_roundtrips(self):
        spec = small(
            *({"id": f"P{i}", "subsidies": {"innovation_compute": (i + 1) / 16}} for i in range(8)),
            capacities=[None, 0.1],
            shocks=[{"id": f"S{i}", "parameters": {"phi": (i + 1) / 100}} for i in range(5)],
        )
        result = portfolio.run(spec)
        self.assertEqual(result["summary"]["verified"], portfolio.MAX_POINTS)
        self.assertEqual(len(result["switches"]), 48)
        data = encode_json(make_record("compare_portfolio", spec, result), pretty=True).encode()
        self.assertLess(len(data), MAX_INPUT)
        self.assertEqual(portfolio.run(decode_json(data)["arguments"]), result)
        spec["capacities"].append(0.05)
        with self.assertRaises(SpecError) as error:
            portfolio.run(spec)
        self.assertEqual(error.exception.code, "grid_size")

    def test_reject_invalid_policy_shock_budget_or_path(self):
        for change in (
            {"policies": []},
            {"policies": [{"id": "A"}, {"id": "A"}]},
            {"policies": [{"id": "A"}, {"id": "B", "data_income_tax": 0}]},
            {"policies": [{"id": "A", "innovation_capacity": 2}]},
            {"policies": [{"id": "A", "subsidies": {"data_purchase": 1}}]},
            {"policies": [{"id": "A", "household_data_share": 0}]},
            {"policies": [{"id": "=A"}]},
            {"shocks": [{"id": "base", "parameters": {"phi": 0.2}}]},
            {"shocks": [{"id": "A", "parameters": {}}]},
            {"shocks": [{"id": "A", "parameters": {"phi": 0.1}}]},
            {"shocks": [{"id": "A", "parameters": {"chi_c": -0.1}}]},
            {"capacities": []},
            {"capacities": [0]},
            {"capacities": [1, None]},
            {"capacities": [1, 2]},
            {"capacities": [0.5, "1/2"]},
            {"budget": -0.01},
            {"budget": True},
            {"budget_basis": "profit"},
        ):
            with self.subTest(change=change), self.assertRaises(SpecError):
                portfolio.run({**deepcopy(self.spec), **change})
