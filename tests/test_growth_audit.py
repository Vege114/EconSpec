"""Independent issuance enumeration, lifetime budgets and ill-conditioned tails."""

import json
import math
import unittest
from copy import deepcopy
from itertools import product
from pathlib import Path
from unittest.mock import patch

from econspec import knowledge_growth as model
from econspec.controls import growth_audit as control


def example(**parameters):
    path = Path(__file__).resolve().parents[1] / "examples" / "knowledge_growth.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["parameters"].update(parameters)
    return raw


def pause():
    return example(productivity=0.15, alpha=0.2, beta=0.95, depreciation=0.05, sigma=1.5)


def permanent(rate, **parameters):
    raw = example(**parameters)
    raw["policy"].update(timing="permanent", rate=rate)
    return model.parse(raw)


class GrowthControls(unittest.TestCase):
    def cross_check(self, spec, cases):
        result = model.solve(model.parse(spec))
        checks = {}
        for case in cases:
            with self.subTest(case=case):
                # The controls take only primitive inputs, not the engine's solution.
                with patch.object(model, "solve", side_effect=AssertionError):
                    r = control.audit(spec, case)
                expected = result[case]
                self.assertLess(r["present_value_gap"], 1e-11)
                self.assertLess(r["demand_error"], 1e-11)
                self.assertEqual(r["tail_start"], expected["tail"]["start"])
                self.assertAlmostEqual(
                    r["growth_factor"], expected["tail"]["growth_factor"], places=12
                )
                for key in ("W", "long_run_growth", "equivalent_consumption"):
                    self.assertTrue(
                        math.isclose(r[key], expected[key], rel_tol=1e-11, abs_tol=1e-13), key
                    )
                for x, y in zip(r["path"], expected["path"], strict=True):
                    self.assertEqual(x["branch"], y["branch"])
                    self.assertEqual(x["t"], y["t"])
                    for key in (
                        "asset_price",
                        "knowledge",
                        "innovation_compute",
                        "consumption",
                        "rate",
                    ):
                        self.assertTrue(
                            math.isclose(x[key], y[key], abs_tol=1e-12, rel_tol=1e-10), (key, x, y)
                        )
                checks[case] = r
        return checks

    def test_calendar_enumeration_and_permanent_growth(self):
        checks = self.cross_check(example(), control.SCENARIOS)
        base, proposed = checks["baseline"], checks["candidate"]
        self.assertEqual(proposed["calendars"], 128)
        self.assertTrue(all(row["branch"] == "active" for row in proposed["path"]))
        self.assertAlmostEqual(proposed["W"], -41.96475448992532)
        self.assertAlmostEqual(base["long_run_growth"], 0.01705457080729)
        self.assertEqual(base["long_run_growth"], proposed["long_run_growth"])
        self.assertEqual(
            checks["permanent"]["long_run_growth"], checks["announced"]["long_run_growth"]
        )
        self.assertAlmostEqual(checks["permanent"]["long_run_growth"], 0.04153732530332)
        self.assertGreater(proposed["initial_demand"], base["initial_demand"])
        level = proposed["path"][7]["knowledge"] / base["path"][7]["knowledge"]
        self.assertGreater(level, 1)
        self.assertAlmostEqual(
            level, proposed["path"][-1]["knowledge"] / base["path"][-1]["knowledge"]
        )
        # An extra unit of R&D earns the entire marginal product A for
        # society and only alpha*A for its owner. Hold later inputs fixed.
        for name in ("baseline", "corrective"):
            social_value = checks[name]["path"][0]["asset_price"] / example()["parameters"]["alpha"]
            if name == "corrective":
                self.assertAlmostEqual(social_value, 1)
            else:
                self.assertGreater(social_value, 1)

    def test_initial_issuance_followed_by_a_pause_then_reentry(self):
        spec = pause()
        spec["policy"].update(delay=4, duration=2)
        row = self.cross_check(spec, ["candidate"])["candidate"]
        self.assertEqual(row["calendars"], 64)
        self.assertEqual([z["t"] for z in row["path"] if z["branch"] == "idle"], [2, 3])
        self.assertAlmostEqual(row["W"], -150.90940338884)

    def test_three_dates_of_no_issuance_have_positive_dividend_values(self):
        checks = self.cross_check(pause(), control.SCENARIOS)
        proposed = checks["candidate"]
        self.assertEqual(proposed["calendars"], 128)
        for t, z in enumerate(proposed["path"]):
            if t < 3:
                self.assertEqual(z["branch"], "idle")
                self.assertAlmostEqual(z["knowledge"], 0.95**t)
                self.assertEqual(z["innovation_compute"], 0)
                self.assertGreater(z["asset_price"], 0)
                self.assertLess(z["asset_price"], 1)
            else:
                self.assertEqual(z["branch"], "active")
                self.assertAlmostEqual(z["asset_price"], 0.75 if t < 7 else 1)
        self.assertTrue(all(x["branch"] == "active" for x in checks["baseline"]["path"]))
        self.assertLess(checks["permanent"]["long_run_growth"], 0)
        self.assertGreater(
            checks["permanent"]["long_run_growth"], checks["baseline"]["long_run_growth"]
        )

    def test_lifetime_rebalancing_including_idle_markets(self):
        for spec in (example(), pause()):
            raw = spec["parameters"]
            beta, sigma, omega = raw["beta"], raw["sigma"], 1 - raw["depreciation"]
            rent = raw["alpha"] * raw["productivity"]
            path = control.audit(spec)["path"]
            # Trade assets for four dates, keep wages and taxes fixed, then
            # return to exactly the original portfolio. Include the idle dates.
            for signs in product((-1, 1), repeat=4):
                dk = [0, *[0.001 * a * path[t]["knowledge"] for t, a in enumerate(signs, 1)], 0]
                gains = []
                values = []
                date_price = 1
                for t, z in enumerate(path[:5]):
                    p = z["asset_price"]
                    c = z["consumption"]
                    dc = (rent + omega * p) * dk[t] - p * dk[t + 1]
                    self.assertGreater(c + dc, 0)
                    self.assertGreater(z["knowledge"] + dk[t], 0)
                    values.append(date_price * dc)
                    gains.append(
                        beta**t * ((c + dc) ** (1 - sigma) - c ** (1 - sigma)) / (1 - sigma)
                    )
                    date_price *= p / (rent + omega * path[t + 1]["asset_price"])
                self.assertAlmostEqual(math.fsum(values), 0, places=14)
                self.assertLess(math.fsum(gains), 0)

    def test_general_technology_and_log_utility_controls(self):
        for parameters in (
            {"sigma": 1, "beta": 0.9},
            {"sigma": "1.00000001", "beta": 0.9},
            {"sigma": "0.99999999", "beta": 0.9},
            {"sigma": 1, "alpha": 0.25, "productivity": 1, "depreciation": 1},
            {"innovation_efficiency": 1.25, "productivity": 0.4},
            {"alpha": 0.1, "productivity": 0.08, "beta": 0.8, "depreciation": 0.05},
        ):
            with self.subTest(parameters=parameters):
                self.cross_check(example(**parameters), ["candidate"])
        long_prefix = example()
        long_prefix["policy"]["duration"] = control.MAX_PREFIX
        with self.assertRaises(ValueError):
            control.audit(long_prefix)

    def test_nearby_feasible_tails_cannot_exchange_consumption_or_welfare(self):
        for alpha, sigma, rate, other_rate, field in (
            ("1/2", 1, "0.74999999999", "0.749999999999", "consumption"),
            ("1/4", 2, "0.50000000001", "0.5000000001", "welfare"),
        ):
            with self.subTest(field=field):
                p = {
                    "alpha": alpha,
                    "beta": "1/2",
                    "sigma": sigma,
                    "productivity": 1,
                    "depreciation": 1,
                }
                m = permanent(rate, **p)
                neighbor = permanent(other_rate, **p)
                x = model.solve(m)["candidate"]
                y = model.solve(neighbor)["candidate"]
                self.assertTrue(model.verify(m, x)["valid"])
                self.assertTrue(model.verify(neighbor, y)["valid"])
                if field == "consumption":
                    self.assertAlmostEqual(
                        x["path"][0]["consumption"] / y["path"][0]["consumption"], 10
                    )
                else:
                    self.assertAlmostEqual(x["W"] / y["W"], 10)
                self.assertFalse(model.verify(m, y)["valid"])
                self.assertFalse(model.verify(neighbor, x)["valid"])

    def test_cancellation_in_idle_resale_and_exact_stationarity(self):
        m = permanent(
            0, beta="0.99999999999", alpha="1/2", sigma=1, productivity="1e-12", depreciation=0
        )
        actual = model.solve(m)["candidate"]
        self.assertEqual(actual["tail"]["branch"], "idle")
        self.assertAlmostEqual(actual["tail"]["asset_price"], 0.0499999999995, places=14)
        forged = deepcopy(actual)
        forged["tail"]["asset_price"] = 0.5
        for row in forged["path"]:
            row.update(asset_price=0.5, gross_return=1 + 1e-12)
        self.assertFalse(model.verify(m, forged)["valid"])

        # The exact product beta*R is one despite the recurring decimal 1/3.
        m = permanent(0, beta="1/3", alpha="1/2", sigma=1, productivity=6, depreciation=1)
        z = model.solve(m)["candidate"]
        self.assertEqual(z["long_run_growth"], 0)
        self.assertTrue(all(r["knowledge"] == 1 and r["consumption"] == 5 for r in z["path"]))
        self.assertAlmostEqual(z["W"], 1.5 * math.log(5))
