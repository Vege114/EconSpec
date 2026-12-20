"""Task assignment, ownership and exact independent auditing in the AI economy."""

import json
import unittest
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, automation


def example():
    path = Path(__file__).resolve().parents[1] / "examples" / "automation.json"
    return json.loads(path.read_text(encoding="utf-8"))


def leaves(row):
    for k, value in row.items():
        if isinstance(value, dict):
            for path in leaves(value):
                yield (k, *path)
        else:
            yield (k,)


class AutomationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = automation.parse(example())
        cls.compiled = automation.compile_problem(cls.model)
        cls.run_result = automation.solve(cls.model)

    def test_exact_records_equations_and_individual_references(self):
        r = self.run_result
        spec = self.compiled["model"]
        self.assertEqual(automation.parse(spec), self.model)
        self.assertEqual(r["status"], "verified")
        self.assertTrue(r["converged"])
        rows = self.compiled["equations"]
        self.assertEqual({row["id"] for row in rows}, set(r["checks"]["residuals"]))
        self.assertEqual(len(rows), len(r["checks"]["residuals"]))
        self.assertTrue(all(row["source"] and row["expression"] for row in rows))
        self.assertEqual(set(automation.CANDIDATE_SCHEMA["required"]), set(r["candidate"]))
        self.assertEqual(set(r["reference_checks"]), {"capacity_only", "rights_only", "baseline"})
        for name, obj in {"candidate": spec, **self.compiled["references"]}.items():
            with self.subTest(name=name):
                audit = automation.verify(automation.parse(obj), r[name])
                self.assertTrue(audit["valid"] and audit["exact"])
                self.assertEqual(audit["violations"], [])
                self.assertEqual(set(audit["residuals"].values()), {"0"})
                self.assertEqual(
                    audit, r["checks"] if name == "candidate" else r["reference_checks"][name]
                )
                self.assertEqual(set(r[name]), set(automation.CANDIDATE_SCHEMA["required"]))
        json.dumps(
            [self.compiled, r, automation.MODEL_SCHEMA, automation.CANDIDATE_SCHEMA],
            allow_nan=False,
        )

    def test_manual_corner_solution_and_income_flow(self):
        # At K=10 and a quarter of royalties for workers the first task uses only
        # labor. The second uses only AI. Labor clearing gives H1 and the wage.
        z = self.run_result["capacity_only"]
        self.assertEqual(
            z["tasks"]["data_intensive"],
            {
                "human": "11/2",
                "ai": "0",
                "human_cost": "5/2",
                "ai_cost": "51/16",
                "output": "231/8",
                "profit": "121/8",
                "mode": "human",
            },
        )
        self.assertEqual(
            z["tasks"]["compute_intensive"],
            {
                "human": "0",
                "ai": "5",
                "human_cost": "5/2",
                "ai_cost": "2",
                "output": "45/2",
                "profit": "25/2",
                "mode": "ai",
            },
        )
        for k, exact in {
            "compute": "10",
            "operations_labor": "5/2",
            "direct_labor": "11/2",
            "licenses": "5/4",
            "wage": "5/2",
            "permit_price": "1/16",
            "license_price": "5/2",
            "compute_price": "11/16",
            "automation_share": "10/21",
            "output": "411/8",
            "profit": "221/8",
            "wage_bill": "20",
            "capacity_rent": "5/8",
            "license_fees": "25/8",
            "labor_share": "160/411",
        }.items():
            self.assertEqual(z[k], exact, k)
        self.assertEqual(
            z["workers"],
            {
                "wages": "20",
                "dividends": "221/40",
                "licenses": "25/32",
                "rent": "5/32",
                "consumption": "2117/80",
                "utility": "8343/320",
            },
        )
        self.assertEqual(
            z["investors"],
            {
                "wages": "0",
                "dividends": "221/10",
                "licenses": "75/32",
                "rent": "15/32",
                "consumption": "1993/80",
                "utility": "1993/80",
            },
        )

    def test_policy_matrix_asset_ownership_and_one_at_a_time_deltas(self):
        r = self.run_result
        self.assertEqual(r["baseline"]["automation_share"], "48/313")
        self.assertEqual(r["rights_only"]["automation_share"], "4/19")
        self.assertEqual(r["candidate"]["automation_share"], "648/1319")
        self.assertEqual(r["candidate"]["wage"], "511/244")
        self.assertEqual(r["candidate"]["labor_share"], "997472/3102663")
        for task in r["candidate"]["tasks"].values():
            self.assertEqual(task["mode"], "mixed")
            self.assertEqual(task["human_cost"], task["ai_cost"])
        for comparison, new, old in [
            ("vs_baseline", "candidate", "baseline"),
            ("capacity_only_vs_baseline", "capacity_only", "baseline"),
            ("rights_only_vs_baseline", "rights_only", "baseline"),
            ("vs_capacity_only", "candidate", "capacity_only"),
            ("vs_rights_only", "candidate", "rights_only"),
        ]:
            for delta, value in r["comparison"][comparison].items():
                key = delta.removeprefix("delta_")
                self.assertEqual(Fraction(value), Fraction(r[new][key]) - Fraction(r[old][key]))
        # Reassign all dividends and rents without changing the marginal incentive
        # to license data. This redistributes consumption, leaving prices unchanged.
        spec = example()
        spec["parameters"].update(worker_rent_share=1, worker_profit_share=1)
        x = automation.solve(automation.parse(spec))["candidate"]
        self.assertEqual(x["tasks"], r["candidate"]["tasks"])
        self.assertEqual(x["investors"]["consumption"], x["investors"]["licenses"])
        self.assertEqual(x["workers"]["rent"], x["capacity_rent"])
        self.assertEqual(x["workers"]["dividends"], x["profit"])

    def test_expansion_can_raise_or_lower_the_labor_share(self):
        r = self.run_result
        before = Fraction(r["baseline"]["labor_share"])
        middle = Fraction(r["capacity_only"]["labor_share"])
        self.assertLess(middle, before)
        spec = example()
        spec["policy"] = {"capacity": 14, "worker_data_share": "1/4"}
        after = automation.solve(automation.parse(spec))["candidate"]
        self.assertEqual(after["compute"], "112/11")
        self.assertEqual(after["permit_price"], "0")
        self.assertEqual(after["capacity_rent"], "0")
        self.assertEqual(after["unused_capacity"], "42/11")
        self.assertEqual(after["labor_share"], "154/389")
        self.assertGreater(Fraction(after["labor_share"]), middle)
        self.assertGreater(
            Fraction(after["automation_share"]), Fraction(r["capacity_only"]["automation_share"])
        )
        spec["policy"]["capacity"] = "112/11"
        at_boundary = automation.solve(automation.parse(spec))["candidate"]
        self.assertEqual(at_boundary, {**after, "unused_capacity": "0"})

    def test_no_compute_or_no_royalties_recovers_manual_economy(self):
        for cap, share in ((0, "3/4"), (10, 0), (0, 0)):
            spec = example()
            spec["policy"] = {"capacity": cap, "worker_data_share": share}
            r = automation.solve(automation.parse(spec))
            z = r["candidate"]
            self.assertTrue(r["selection"]["candidate"]["price_indeterminacy_at_zero_supply"])
            self.assertEqual(z["wage"], "7/2")
            self.assertEqual(z["labor_share"], "112/177")
            for k in (
                "compute",
                "operations_labor",
                "automation_share",
                "licenses",
                "license_fees",
                "capacity_rent",
            ):
                self.assertEqual(z[k], "0", k)
            self.assertEqual(z["tasks"]["data_intensive"]["human"], "9/2")
            self.assertEqual(z["tasks"]["compute_intensive"]["human"], "7/2")

    def test_slack_labor_inactive_tasks_and_cost_ties(self):
        spec = example()
        spec["parameters"]["labor"] = 20
        row = automation.solve(automation.parse(spec))["candidate"]
        self.assertEqual(row["unused_labor"], "5")
        self.assertEqual(row["wage"], "0")
        spec = example()
        spec["tasks"].append({**spec["tasks"][0], "id": "inactive", "intercept": "1/10"})
        row = automation.solve(automation.parse(spec))["candidate"]
        self.assertEqual(row["tasks"]["inactive"]["mode"], "inactive")
        self.assertEqual(row["tasks"]["inactive"]["profit"], "0")
        spec = example()
        spec["tasks"][1] = {**spec["tasks"][0], "id": "replica"}
        m = automation.parse(spec)
        result = automation.solve(m)
        self.assertEqual(result["selection"]["candidate"]["distinct_basic_points"], 2)
        alt = deepcopy(result["candidate"])
        t = alt["tasks"]
        t["replica"], t["data_intensive"] = t["data_intensive"], t["replica"]
        self.assertNotEqual(alt, result["candidate"])
        self.assertTrue(automation.verify(m, alt)["valid"])

    def test_binding_compute_can_change_rent_without_changing_usage(self):
        spec = example()
        spec["tasks"] = spec["tasks"][:1]
        spec["parameters"]["labor"] = 3
        spec["policy"]["capacity"] = spec["baseline"]["capacity"] = 1
        r = automation.solve(automation.parse(spec))
        new, old = r["candidate"], r["baseline"]
        for key in ("wage", "automation_share", "labor_share", "output", "compute", "licenses"):
            self.assertEqual(new[key], old[key], key)
        self.assertGreater(Fraction(new["capacity_rent"]), Fraction(old["capacity_rent"]))
        self.assertLess(Fraction(new["license_fees"]), Fraction(old["license_fees"]))

    def test_each_published_field_is_checked_without_solving(self):
        with (
            patch.object(automation, "_basic_points", side_effect=AssertionError),
            patch.object(automation, "_allocation", side_effect=AssertionError),
            patch.object(automation, "_solve_linear", side_effect=AssertionError),
        ):
            candidate = self.run_result["candidate"]
            self.assertTrue(automation.verify(self.model, candidate)["valid"])
            for path in leaves(candidate):
                with self.subTest(path=path):
                    changed = deepcopy(candidate)
                    row = changed
                    for key in path[:-1]:
                        row = row[key]
                    key = path[-1]
                    if key == "mode":
                        row[key] = "inactive"
                    else:
                        row[key] = str(Fraction(row[key]) + Fraction(1, 10**35))
                    self.assertFalse(automation.verify(self.model, changed)["valid"])
            self.assertFalse(
                automation.verify(self.model, self.run_result["capacity_only"])["valid"]
            )

    def test_balanced_forgery_and_mispriced_technology_fail_their_own_checks(self):
        z = deepcopy(self.run_result["candidate"])
        for group, amount in (("workers", 1), ("investors", -1)):
            for key in ("dividends", "consumption", "utility"):
                z[group][key] = str(Fraction(z[group][key]) + amount)
        audit = automation.verify(self.model, z)
        self.assertEqual(set(audit["violations"]), {"workers.dividends", "investors.dividends"})
        z = deepcopy(self.run_result["capacity_only"])
        task = z["tasks"]["data_intensive"]
        task.update(human="9/2", ai="1", mode="mixed", profit="231/8")
        task["profit"] = str(
            Fraction(task["output"]) - Fraction("9/2") * Fraction("5/2") - Fraction("51/16")
        )
        ref = automation.parse(self.compiled["references"]["capacity_only"])
        audit = automation.verify(ref, z)
        self.assertEqual(audit["residuals"]["tasks.data_intensive.profit"], "0")
        self.assertIn("tasks.data_intensive.optimum", audit["violations"])
        self.assertIn("tasks.data_intensive.ai_choice", audit["violations"])

    def test_spec_and_candidate_validation(self):
        for path, key, value in [
            ("parameters", "labor", 0),
            ("parameters", "compute_labor", -1),
            ("parameters", "privacy_cost", 0),
            ("parameters", "worker_rent_share", "1.01"),
            ("parameters", "worker_profit_share", True),
            ("policy", "capacity", -1),
            ("baseline", "worker_data_share", "-1/3"),
            ("baseline", "unknown", 1),
            ("tasks[0]", "ai_licenses", 0),
            ("tasks[0]", "source", ""),
            ("tasks[0]", "intercept", "NaN"),
            ("tasks[0]", "id", "a.b"),
        ]:
            spec = example()
            row = spec["tasks"][0] if path == "tasks[0]" else spec[path]
            row[key] = value
            with self.subTest(path=path, key=key), self.assertRaises(SpecError) as caught:
                automation.parse(spec)
            self.assertEqual(caught.exception.path, f"model.{path}.{key}")
        for tasks in ([], example()["tasks"] * 2, [example()["tasks"][0]] * 2):
            with self.assertRaises(SpecError):
                automation.parse({**example(), "tasks": tasks})
        for change in ({"labor_share": True}, {"profit": "NaN"}, {"investors": {}}, {"extra": 0}):
            with self.assertRaises(SpecError):
                automation.verify(self.model, {**self.run_result["candidate"], **change})
