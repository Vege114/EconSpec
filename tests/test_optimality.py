"""Best-response diagnostics are conditional on privately feasible choices."""

import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, replay, system
from econspec.jsonio import decode_json
from tests.test_system import example, one, run

ROOT = Path(__file__).resolve().parents[1]


class AgentOptimality(unittest.TestCase):
    def test_cournot_is_conditionally_concave_at_both_caps(self):
        for cap in (3, 6):
            m = example("cournot")
            m["parameters"]["cap"]["value"] = cap
            sol = run(m)
            audit = sol["checks"]["optimality"]
            self.assertEqual(audit["status"], "sufficient_if_exact")
            x, y = audit["agents"]
            self.assertEqual(x["fixed"]["y"], y["controls"]["y"])
            self.assertEqual(y["fixed"]["x"], x["controls"]["x"])
            for agent in (x, y):
                self.assertEqual(agent["objective_curvature"], "concave")
                self.assertEqual(agent["curvature_check"]["hessian"], [["-2"]])
                self.assertTrue(all(c["convex_set_certified"] for c in agent["constraints"]))
                self.assertEqual(agent["nonzero_private_residuals"], {})
                self.assertIsNone(agent["deviation"])
            capacity = x["constraints"][1]
            self.assertEqual(capacity["slack"], 0 if cap == 3 else 1)
            self.assertEqual(capacity["multiplier"], 3 if cap == 3 else 0)
            self.assertFalse(sol["checks"]["optimality_proved"])
            self.assertFalse(sol["solver"]["uniqueness_proved"])

    def test_profitable_choice_is_feasible_and_not_an_equilibrium_test(self):
        result = run(one("x**2", 0))
        a = result["checks"]["optimality"]["agents"][0]
        self.assertEqual(a["status"], "profitable_deviation")
        self.assertEqual(a["deviation"]["controls"], {"x": 1})
        self.assertEqual(a["deviation"]["gain"], 1)
        self.assertTrue(result["checks"]["valid"])
        m = one("x**2", 0)
        m["variables"].append({"id": "y", "domain": "real", "initial": 0})
        m["agents"][0].update(
            controls=["x", "y"],
            constraints=[
                {"id": "balance", "expression": "x+y=0"},
                {"id": "upper", "expression": "x<=0.3"},
            ],
        )
        d = run(m)["candidates"][0]["checks"]["optimality"]["agents"][0]["deviation"]
        self.assertGreater(d["gain"], 0)
        self.assertAlmostEqual(sum(d["controls"].values()), 0)
        self.assertLessEqual(d["controls"]["x"], 0.3)

    def test_market_equations_are_not_private_constraints(self):
        m = one("x**2", 0)
        m["variables"].append({"id": "p", "domain": "positive", "initial": 1})
        m["equations"] = [{"id": "price", "expression": "p=1+x"}]
        a = run(m)["checks"]["optimality"]["agents"][0]
        self.assertEqual(a["fixed"], {"p": 1})
        self.assertEqual(a["deviation"]["controls"], {"x": 1})
        self.assertEqual(a["deviation"]["slacks"], {})

    def test_each_agent_at_each_point_is_audited_independently(self):
        m = one("-(x**2-1)**2", 0)
        m["variables"].append({"id": "y", "domain": "real", "initial": 0})
        m["agents"].append({"id": "b", "controls": ["y"], "objective": "-(y-x)**2"})
        m["starts"] = [{"x": 1, "y": 1}, {"x": -1, "y": -1}]
        r = run(m)
        self.assertEqual(r["status"], "multiple_candidates")
        self.assertEqual(len(r["candidates"]), 3)
        for row in r["candidates"]:
            audit = row["checks"]["optimality"]
            x, y = audit["agents"]
            expected = "profitable_deviation" if x["controls"]["x"] == 0 else "unresolved"
            self.assertEqual(audit["status"], expected)
            self.assertEqual(x["status"], expected)
            self.assertEqual(y["status"], "sufficient_if_exact")
            self.assertEqual(y["fixed"], x["controls"])
            with patch.object(system, "solve", side_effect=AssertionError):
                res = call_tool("verify_system", {"model": m, "candidate": row["candidate"]})
            self.assertEqual(res["optimality"], audit)

    def test_at_a_tie_finite_probes_do_not_establish_sufficiency(self):
        m = one("-(x**2-1)**2", 0)
        m["starts"] = [{"x": 1}, {"x": -1}]
        r = run(m)
        self.assertEqual(r["status"], "multiple_candidates")
        self.assertEqual(
            [row["checks"]["optimality"]["status"] for row in r["candidates"]],
            ["profitable_deviation", "unresolved", "unresolved"],
        )
        self.assertIsNone(r["candidate"])
        blocked = one("x**2", 0)
        blocked["agents"][0]["constraints"] = [{"id": "pin", "expression": "x=0"}]
        r = run(blocked)["checks"]["optimality"]["agents"][0]
        self.assertEqual(r["status"], "unresolved")
        self.assertIsNone(r["deviation"])

    def test_cross_terms_and_compositions(self):
        a = run(example())["checks"]["optimality"]
        self.assertEqual([x["objective_curvature"] for x in a["agents"]], ["concave", "concave"])
        for f, expected in (
            ("-(x-y)**2-x**2", "sufficient_if_exact"),
            ("x*y", "profitable_deviation"),
            ("-x**2 + 2*x*y - 0.99*y**2", "profitable_deviation"),
        ):
            m = one(f, 0)
            m["variables"].append({"id": "y", "domain": "real", "initial": 0})
            m["agents"][0]["controls"].append("y")
            self.assertEqual(run(m)["checks"]["optimality"]["status"], expected)
        m = one("-(x-1)**2", 1)
        m["agents"][0]["constraints"] = [{"id": "nonconvex", "expression": "x**2 >= 0.1"}]
        self.assertEqual(run(m)["checks"]["optimality"]["status"], "unresolved")

    def test_nonlinear_slacks_are_oriented_for_maximization(self):
        for expression in ("x**2 <= 1", "1 >= x**2", "1-x**2 >= 0"):
            with self.subTest(expression=expression):
                m = one("2*x")
                m["agents"][0]["constraints"] = [{"id": "ball", "expression": expression}]
                report = system.verify(
                    system.parse(m), {"values": {"x": 1}, "multipliers": {"mu_a_ball": 1}}
                )
                a = report["optimality"]["agents"][0]
                self.assertEqual(a["status"], "sufficient_if_exact")
                row = a["constraints"][0]
                self.assertTrue(row["convex_set_certified"])
                self.assertEqual(row["slack_curvature"], "concave")
                self.assertEqual(row["curvature_check"]["hessian"], [["-2"]])

    def test_nonlinear_sets_may_have_a_profitable_disconnected_component(self):
        for expression in ("x**2 >= 1", "x**2 = 1"):
            with self.subTest(expression=expression):
                m = one("-(x+2)**2")
                m["agents"][0]["constraints"] = [{"id": "edge", "expression": expression}]
                price = 3 if ">=" in expression else -3
                r = system.verify(
                    system.parse(m), {"values": {"x": 1}, "multipliers": {"mu_a_edge": price}}
                )
                a = r["optimality"]["agents"][0]
                self.assertFalse(a["constraints"][0]["convex_set_certified"])
                self.assertEqual(a["deviation"]["controls"], {"x": -1})
                self.assertEqual(a["deviation"]["gain"], 8)
                self.assertEqual(a["deviation"]["slacks"], {"a.edge": 0})

    def test_deviation_requires_actual_feasibility_not_a_small_residual(self):
        for expression in (
            "1e-14*x = 0",
            "1e-14*x**2 = 0",
            "1e16+x = 1e16",
            "1e16+x**2 <= 1e16",
            "x**2 <= 0",
        ):
            with self.subTest(expression=expression):
                m = one("x**2", 0)
                m["agents"][0]["constraints"] = [{"id": "pin", "expression": expression}]
                report = system.verify(
                    system.parse(m), {"values": {"x": 0}, "multipliers": {"mu_a_pin": 0}}
                )
                a = report["optimality"]["agents"][0]
                self.assertEqual(a["status"], "unresolved")
                self.assertIsNone(a["deviation"])
                self.assertGreater(a["trials"], 0)

    def test_nonzero_first_order_errors_never_imply_sufficiency(self):
        for objective, x, constraint, multiplier, key in (
            ("-(x-1)**2", 1 + 1e-10, None, None, "stationarity.a.x"),
            ("-x**2", 0, "x>=1e-12", 0, "a.bound"),
            ("1e-10*x", 0, "x<=1e-12", 1e-10, "complementarity.a.bound"),
            ("-1e-10*x", 0, "x<=0", -1e-10, "dual.a.bound"),
        ):
            with self.subTest(key=key):
                m = one(objective, x)
                prices = {}
                if constraint:
                    m["agents"][0]["constraints"] = [{"id": "bound", "expression": constraint}]
                    prices = {"mu_a_bound": multiplier}
                r = system.verify(system.parse(m), {"values": {"x": x}, "multipliers": prices})
                self.assertTrue(r["valid"])
                a = r["optimality"]["agents"][0]
                self.assertIn(key, a["nonzero_private_residuals"])
                self.assertNotEqual(a["status"], "sufficient_if_exact")
        # The affine objective is unbounded even though its slope is tiny.
        r = run(one("1e-12*x", 0))
        a = r["checks"]["optimality"]["agents"][0]
        self.assertEqual(a["status"], "profitable_deviation")
        self.assertEqual(a["deviation"]["gain"], 1e-12)

    def test_cancellation_in_gradients_and_constraints(self):
        # The middle term disappears from binary64, leaving apparent flatness.
        r = run(one("1e100*x + x - 1e100*x", 0))
        self.assertEqual(r["checks"]["residual"], 0)
        a = r["checks"]["optimality"]["agents"][0]
        self.assertFalse(a["quadratic_stationarity_zero"])
        self.assertEqual(a["status"], "unresolved")
        m = one("-(x-1)**2")
        m["agents"][0]["constraints"] = [{"id": "pin", "expression": "1e16+x=1e16"}]
        r = system.verify(system.parse(m), {"values": {"x": 1}, "multipliers": {"mu_a_pin": 0}})
        self.assertEqual(r["residual"], 0)
        a = r["optimality"]["agents"][0]
        self.assertTrue(a["quadratic_stationarity_zero"])
        self.assertEqual(a["status"], "unresolved")
        self.assertIn("private_feasibility_or_complementarity.a.pin", a["unresolved_checks"])

    def test_domains_are_global_not_inferred_at_the_candidate(self):
        for objective, domain, expected in (
            ("-x**3 + 3*x", "real", "profitable_deviation"),
            ("-x**3 + 3*x", "positive", "sufficient_if_exact"),
            ("-x**(-1) - x", "positive", "sufficient_if_exact"),
            ("-x**(-1) - x", "real", "profitable_deviation"),
            ("-x**(-0.5) - 0.5*x", "real", "sufficient_if_exact"),
            ("-x**1.5 + 1.5*x", "real", "sufficient_if_exact"),
            ("x**0.5 - 0.5*x", "real", "sufficient_if_exact"),
            ("(1/x)**0 - (x-1)**2", "real", "unresolved"),
            ("log(x**2) - x**2", "real", "unresolved"),
            ("x**0 - (x-1)**2", "real", "sufficient_if_exact"),
        ):
            with self.subTest(objective=objective, domain=domain):
                m = one(objective, 1)
                m["variables"][0]["domain"] = domain
                r = system.verify(system.parse(m), {"values": {"x": 1}, "multipliers": {}})
                a = r["optimality"]["agents"][0]
                self.assertEqual(a["status"], expected)
                self.assertEqual(a["positive_controls"], ["x"] if domain == "positive" else [])

    def test_exponents_and_fixed_coefficients_follow_expression_evaluation(self):
        # 3-(1e16+1-1e16) gives 3 in binary64. Rational reassociation gives 2.
        for objective in ("-x**(3-(1e16+1-1e16))", "-(1e16+1-1e16-0.5)*x**2"):
            with self.subTest(objective=objective):
                r = run(one(objective, 0))
                a = r["checks"]["optimality"]["agents"][0]
                self.assertNotEqual(a["objective_curvature"], "concave")
                self.assertEqual(a["status"], "profitable_deviation")

    def test_legacy_record_stays_readable(self):
        old = decode_json((ROOT / "docs/evidence/v1.3/cournot.json").read_bytes())
        self.assertEqual(replay(old)["status"], "reproduced")

    def test_record_attests_evidence(self):
        for m in (example("cournot"), one("x**2", 0)):
            r = call_tool("export_experiment", {"model": m})
            self.assertEqual(replay(r)["status"], "reproduced")
            new = deepcopy(r)
            new["result"]["solution"]["checks"]["optimality"]["agents"][0]["status"] = "proved"
            with self.assertRaises(SpecError):
                replay(new)
            del r["result"]["solution"]["checks"]["optimality"]
            with self.assertRaises(SpecError):
                replay(r)

    def test_invalid_kkt_is_not_given_an_optimum(self):
        m = one("-(x-1)**2")
        r = system.verify(system.parse(m), {"values": {"x": 3}, "multipliers": {}})
        self.assertFalse(r["valid"])
        self.assertNotIn("optimality", r)
