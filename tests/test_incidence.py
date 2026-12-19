"""Independent accounting, heterogeneous supply and observed equilibrium multiplicity."""

import math
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, incidence, policy
from econspec import data_compute as dc
from econspec.jsonio import decode_json, encode_json


def example():
    path = Path(__file__).resolve().parents[1] / "examples" / "households.json"
    return decode_json(path.read_bytes())


def group(name, n, labor, profit, tax, phi):
    return {
        "id": name,
        "population": n,
        "labor_share": labor,
        "profit_share": profit,
        "tax_share": tax,
        "phi": phi,
    }


class IncidenceTests(unittest.TestCase):
    def test_compilation_and_round_trip(self):
        model = incidence.parse(example())
        compiled = incidence.compile_problem(model)
        self.assertEqual(incidence.parse(compiled["model"]), model)
        self.assertIn("base.parameters.phi", compiled["assumptions"]["privacy"])
        self.assertIn("data_market", compiled["zero_residuals"])
        self.assertNotIn("phi*d", compiled["zero_residuals"]["labor_17_policy"])
        self.assertIn("p_d/c_i = phi_i*d_i", compiled["equations"]["household.A"]["system"])
        self.assertEqual(compiled["equations"]["household.B"]["source"], "model.households[1]")
        other = replace(model, base=replace(model.base, phi=10))
        self.assertEqual(incidence.solve(model), incidence.solve(other))
        record = {"compiled": compiled, "solution": incidence.solve(model)}
        raw = decode_json(encode_json(record, pretty=True).encode())
        restored = incidence.parse(raw["compiled"]["model"])
        self.assertEqual(incidence.solve(restored), record["solution"])
        self.assertTrue(incidence.verify(restored, raw["solution"]["candidate"])["valid"])

    def test_homogeneous_groups_recover_representative_policy(self):
        for p, rate in (
            (dc.Parameters(), 0),
            (dc.Parameters(), "1/4"),
            (dc.Parameters(N=2, phi=0.3, eta1=0.2, eta2=0.8), 0.65),
            (dc.Parameters(phi=1, theta=0, gamma=4, chi_s=0.5), 0.9),
        ):
            expected = policy.solve(p, rate)
            for shares in (["1"], ["1/3", "2/3"], ["1/16"] * 16):
                with self.subTest(rate=rate, shares=shares):
                    raw = {
                        "kind": incidence.KIND,
                        "base": p.to_dict(),
                        "rate": rate,
                        "households": [
                            group(str(i), n, n, n, n, p.phi) for i, n in enumerate(shares)
                        ],
                    }
                    result = incidence.solve(incidence.parse(raw))
                    self.assertTrue(result["converged"], result["solver"])
                    z = result["candidate"]
                    for k in policy.CANDIDATE_FIELDS:
                        self.assertAlmostEqual(z[k], expected[k], delta=1e-11, msg=k)
                    for row in z["households"].values():
                        for k in ("c", "d", "W", "privacy", "tax"):
                            self.assertAlmostEqual(row[k], expected[k], places=11)
                    if not rate:
                        self.assertEqual(result["comparison"]["delta_W"], 0.0)
                        self.assertEqual(result["comparison"]["losers"], [])

    def test_household_optimization_accounts_and_welfare(self):
        model = incidence.parse(example())
        result = incidence.solve(model)
        base, current = result["baseline"]["candidate"], result["candidate"]
        for case in (result, result["baseline"]):
            self.assertTrue(case["checks"]["valid"])
            self.assertLessEqual(case["checks"]["residual"], dc.TOL)
            self.assertEqual(case["solver"]["uniqueness"], "not_proved")
            z = case["candidate"]
            rows = z["households"]
            for h in model.households:
                row = rows[h.id]
                n = float(h.population)
                self.assertGreater(row["d"], 0)
                self.assertGreater(row["c"], 0)
                self.assertAlmostEqual(row["d"] * h.phi * row["c"], z["p_d"])
                self.assertAlmostEqual(n * row["tax"], h.tax_share * z["tax"])
                self.assertAlmostEqual(n * row["profit"], h.profit_share * z["household_profit"])
                self.assertAlmostEqual(n * row["labor_income"], h.labor_share * z["w"])
                self.assertAlmostEqual(
                    row["c"] + row["tax"],
                    row["profit"] + row["labor_income"] + row["data_income"],
                )
                self.assertAlmostEqual(row["W"], math.log(row["c"]) - h.phi * row["d"] ** 2 / 2)
            for key in ("d", "c", "W", "tax"):
                total = sum(h.population * rows[h.id][key] for h in model.households)
                self.assertAlmostEqual(total, z[key])
            self.assertLess(z["mean_log_c"], z["log_c"])
            self.assertEqual(z["tax"], z["subsidy"])
        effects = result["comparison"]
        self.assertEqual(effects["gainers"], ["B"])
        self.assertEqual(effects["losers"], ["A"])
        self.assertAlmostEqual(effects["delta_W"], 0.0104102252992, places=11)
        self.assertAlmostEqual(effects["households"]["A"]["delta_W"], -0.027174805011, places=11)
        self.assertAlmostEqual(effects["households"]["B"]["delta_W"], 0.035466912173, places=11)
        self.assertAlmostEqual(
            sum(row["weighted_delta_W"] for row in effects["households"].values()),
            effects["delta_W"],
        )
        for h in model.households:
            for k in ("c", "d", "W"):
                self.assertEqual(
                    effects["households"][h.id]["delta_" + k],
                    current["households"][h.id][k] - base["households"][h.id][k],
                )
        # Redistributing the same tax obligation changes prices and total supply.
        raw = example()
        raw["households"][0]["tax_share"] = 0.4
        raw["households"][1]["tax_share"] = 0.6
        alternative = incidence.solve(incidence.parse(raw))
        self.assertEqual(alternative["baseline"]["candidate"], base)
        self.assertNotAlmostEqual(alternative["candidate"]["d"], current["d"])
        self.assertNotAlmostEqual(alternative["candidate"]["p_d"], current["p_d"])

    def test_reordering_and_splitting_a_group(self):
        raw = example()
        expected = incidence.solve(incidence.parse(raw))
        raw["households"].reverse()
        self.assertEqual(incidence.solve(incidence.parse(raw))["candidate"], expected["candidate"])
        raw["households"][1:] = [
            group(name, "1/5", "7/40", "1/8", "17/40", 0.2) for name in ("A1", "A2")
        ]
        result = incidence.solve(incidence.parse(raw))
        self.assertEqual(result["comparison"]["losers"], ["A1", "A2"])
        for before, after in ((expected, result), (expected["baseline"], result["baseline"])):
            for key in incidence.AGGREGATES:
                self.assertAlmostEqual(before["candidate"][key], after["candidate"][key], places=12)
            for name in ("A1", "A2"):
                self.assertEqual(
                    after["candidate"]["households"][name], before["candidate"]["households"]["A"]
                )

    def test_verifier_uses_no_solver_and_detects_all_field_changes(self):
        model = incidence.parse(example())
        candidate = incidence.solve(model)["candidate"]
        with (
            patch.object(incidence, "_allocation", side_effect=AssertionError("No market search")),
            patch.object(policy, "solve", side_effect=AssertionError("No policy solve")),
            patch.object(dc, "logit_root", side_effect=AssertionError("No entry root")),
        ):
            self.assertTrue(incidence.verify(model, candidate)["valid"])
            for k in incidence.AGGREGATES:
                with self.subTest(aggregate=k):
                    changed = {**candidate, k: (candidate[k] * 1.01 or 1e-20)}
                    self.assertFalse(incidence.verify(model, changed)["valid"])
            for name, row in candidate["households"].items():
                for k in incidence.HOUSEHOLD_FIELDS:
                    with self.subTest(group=name, field=k):
                        changed = deepcopy(candidate)
                        changed["households"][name][k] = row[k] * 1.01
                        self.assertFalse(incidence.verify(model, changed)["valid"])
            # Preserve the aggregate tax deliberately while misassigning both liabilities.
            changed = deepcopy(candidate)
            changed["households"]["A"]["tax"] += 0.03
            changed["households"]["B"]["tax"] -= 0.02
            checks = incidence.verify(model, changed)
            self.assertFalse(checks["valid"])
            self.assertAlmostEqual(checks["residuals"]["tax_incidence"], 0.0)
            self.assertGreater(abs(checks["residuals"]["households.A.tax"]), dc.TOL)

    def test_multiple_roots_are_disclosed_and_never_selected(self):
        raw = example()
        raw["households"] = [group("A", 0.1, 0, 0, 0.9, 0.05), group("B", 0.9, 1, 1, 0.1, 0.1)]
        model = incidence.parse(raw)
        result = incidence.solve(model)
        self.assertEqual(result["status"], "multiple_equilibria")
        self.assertFalse(result["converged"])
        self.assertIsNone(result["candidate"])
        self.assertIsNone(result["comparison"])
        self.assertEqual(result["solver"]["roots_found"], 2)
        self.assertTrue(result["baseline"]["checks"]["valid"])
        for eq, expected in zip(result["equilibria"], (0.39778255, 0.61559845), strict=True):
            self.assertAlmostEqual(eq["candidate"]["L_s"], expected, places=7)
            self.assertTrue(incidence.verify(model, eq["candidate"])["valid"])
            self.assertGreater(eq["candidate"]["households"]["A"]["c"], 0)

    def test_numerical_gaps_and_absent_roots_do_not_yield_comparisons(self):
        model = incidence.parse(example())
        extreme = replace(model, base=replace(model.base, eta2=0.001, chi_c=40))
        for m in (extreme, replace(model, rate=0.95)):
            result = incidence.solve(m)
            self.assertEqual(result["status"], "not_converged")
            self.assertIsNone(result["comparison"])
        evaluate = incidence._allocation
        missing = incidence._price_limit(model) / 2

        def fail(m, s, **kw):
            if m.rate and s == missing:
                raise SpecError("numeric_range", "model", "Unresolved sample.")
            return evaluate(m, s, **kw)

        with patch.object(incidence, "_allocation", side_effect=fail):
            result = incidence.solve(model)
            self.assertEqual(result["solver"]["failed_samples"], 1)
            self.assertEqual(result["solver"]["roots_found"], 1)
            self.assertFalse(result["converged"])
            self.assertIsNone(result["comparison"])

    def test_model_contract(self):
        for key, bad in [
            ("population", 0),
            ("phi", 0),
            ("phi", 1e-10),
            ("profit_share", -1),
            ("tax_share", True),
            ("id", "invalid.id"),
        ]:
            raw = example()
            raw["households"][0][key] = bad
            with self.subTest(key=key), self.assertRaises(SpecError) as ctx:
                incidence.parse(raw)
            self.assertEqual(ctx.exception.path, "model.households[0]." + key)
        raw = example()
        raw["households"][1]["id"] = "A"
        with self.assertRaises(SpecError) as ctx:
            incidence.parse(raw)
        self.assertEqual(ctx.exception.code, "duplicate_id")
        self.assertEqual(ctx.exception.path, "model.households[1].id")
        for k in incidence.SHARES:
            raw = example()
            raw["households"][0][k] = "1/10"
            with self.subTest(column=k), self.assertRaises(SpecError) as ctx:
                incidence.parse(raw)
            self.assertEqual(ctx.exception.code, "share_sum")
        for bad in [[], example()["households"] * 9]:
            with self.assertRaises(SpecError):
                incidence.parse({**example(), "households": bad})
        for rate in (-1, True, 1, "1/0"):
            with self.assertRaises(SpecError):
                incidence.parse({**example(), "rate": rate})
