"""Checks for primitive-level modeling, automatic differentiation and rejection paths."""

import json
import math
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from econspec import algebra, call_tool, replay, system
from econspec.jsonio import decode_json, encode_json
from econspec.model import SpecError

ROOT = Path(__file__).resolve().parents[1]


def example(stem="economic_system"):
    return decode_json((ROOT / f"examples/{stem}.json").read_bytes())


def one(objective, x=1):
    return {
        "kind": "economy.system",
        "variables": [{"id": "x", "initial": x, "domain": "real"}],
        "agents": [{"id": "a", "objective": objective, "controls": ["x"]}],
        "equations": [],
    }


def run(model):
    return call_tool("solve_equilibrium", {"model": model})


class HouseholdsAndFirms(unittest.TestCase):
    def test_binding_cap_and_symbolic_conditions(self):
        source = example()
        problem = call_tool("compile_model", {"model": source})
        self.assertEqual(
            problem["diagnostics"],
            {
                "unknowns": 8,
                "closure_equations": 8,
                "structural_rank": 8,
                "check_only": 1,
                "square": True,
            },
        )
        conditions = {row["id"]: row for row in problem["equations"]}
        self.assertFalse(conditions["system.goods"]["used_for_closure"])
        self.assertIn("mu_firm_cap", conditions["stationarity.firm.h"]["variables"])
        self.assertIn("⟂", conditions["firm.cap"]["expression"])
        self.assertIn("owns", conditions["household.budget"]["source"])
        self.assertEqual(
            conditions["stationarity.household.l"]["field"], "model.agents[0].objective"
        )
        solved = run(source)
        self.assertEqual(solved["status"], "candidate")
        self.assertTrue(solved["converged"])
        self.assertFalse(solved["solver"]["optimality_proved"])
        self.assertEqual(solved["solver"]["attempts"][0]["condition"], "firm.cap")
        self.assertTrue(solved["checks"]["valid"])
        for k, v in {"p": 1, "c": 1, "w": 2 / 3, "h": 1 / 4, "l": 1 / 4, "pi": 5 / 6}.items():
            self.assertAlmostEqual(solved["candidate"]["values"][k], v, places=10)
        self.assertAlmostEqual(solved["candidate"]["multipliers"]["mu_firm_cap"], 4 / 3)

    def test_sweep_recovers_household_labor_formula_including_switch(self):
        source = example()
        for psi in [0.25, 0.5, 1, 1.25]:
            for cap in [0.12, 0.25, 0.5, 0.65, 1]:
                with self.subTest(psi=psi, cap=cap):
                    source["parameters"]["psi"]["value"] = psi
                    source["parameters"]["cap"]["value"] = cap
                    solution = run(source)
                    self.assertTrue(solution["checks"]["valid"], solution)
                    h = min(1 / (1 + 2 * psi), cap)
                    wage = 2 * math.sqrt(h) * psi / (1 - h)
                    self.assertAlmostEqual(solution["candidate"]["values"]["h"], h)
                    self.assertAlmostEqual(solution["candidate"]["values"]["w"], wage)
                    self.assertAlmostEqual(
                        solution["candidate"]["multipliers"]["mu_firm_cap"], 1 / math.sqrt(h) - wage
                    )

    def test_check_only_stops_a_false_solution(self):
        m = example()
        m["equations"][2]["expression"] = "c = A * sqrt(h) + 0.2"
        solution = run(m)
        self.assertEqual(solution["status"], "not_converged")
        self.assertIsNone(solution["candidate"])
        step = solution["solver"]["attempts"][-1]
        self.assertLess(step["residual"], system.SOLVE_TOL)
        self.assertEqual(step["condition"], "system.goods")
        self.assertGreater(step["verification_residual"], 0.1)

    def test_verify_does_not_call_solver_or_use_generated_derivatives(self):
        m = example()
        candidate = run(m)["candidate"]
        with (
            patch.object(system, "solve", side_effect=AssertionError),
            patch.object(algebra.Expression, "derivative", return_value=algebra.ZERO),
        ):
            self.assertTrue(
                call_tool("verify_system", {"model": m, "candidate": candidate})["valid"]
            )
            candidate["multipliers"]["mu_firm_cap"] = -1
            check = call_tool("verify_system", {"model": m, "candidate": candidate})
            self.assertFalse(check["valid"])
            self.assertLess(check["residuals"]["dual.firm.cap"], 0)
            self.assertGreater(abs(check["residuals"]["stationarity.firm.h"]), 0.1)
            candidate["values"]["c"] = 0
            self.assertIn(
                "positive.c",
                call_tool("verify_system", {"model": m, "candidate": candidate})["residuals"],
            )
        del candidate["values"]["p"]
        with self.assertRaises(SpecError):
            call_tool("verify_system", {"model": m, "candidate": candidate})

    def test_strategic_quantity_choices_and_weak_bounds(self):
        m = example("cournot")
        for cap, x, y, price, shadow in [(3, 3, 3, 8, 3), (6, 5, 2, 7, 0)]:
            m["parameters"]["cap"]["value"] = cap
            r = run(m)
            self.assertEqual(len(r["solver"]["attempts"]), 8)
            self.assertEqual(r["candidate"]["values"], {"x": x, "y": y, "P": price})
            self.assertEqual(r["candidate"]["multipliers"]["mu_A_capacity"], shadow)
        m["parameters"]["mcB"]["value"] = 20
        r = run(m)
        self.assertEqual(r["candidate"]["values"], {"x": 6, "y": 0, "P": 8})
        self.assertEqual(r["candidate"]["multipliers"]["mu_B_nonnegative"], 12)

    def test_multiple_stationary_points_are_not_equilibria_by_default(self):
        m = one("x**3/3 - x", 2)
        m["starts"] = [{"x": -3}, {"x": -1}]
        result = run(m)
        self.assertEqual(result["status"], "multiple_candidates")
        self.assertEqual(result["solver"]["distinct_candidates"], 2)
        self.assertIsNone(result["candidate"])
        self.assertFalse(result["checks"]["valid"])
        self.assertEqual(
            [round(r["candidate"]["values"]["x"]) for r in result["candidates"]], [1, -1]
        )
        self.assertTrue(all(r["checks"]["valid"] for r in result["candidates"]))

    def test_accepts_only_first_order_status_at_a_minimum(self):
        result = run(one("x**2", 0))
        self.assertTrue(result["checks"]["valid"])
        self.assertFalse(result["checks"]["optimality_proved"])
        self.assertEqual(result["status"], "candidate")

    def test_unbounded_log_cannot_pass_just_because_a_gradient_is_small(self):
        m = one("log(x)", 1e12)
        self.assertEqual(run(m)["status"], "not_converged")
        m["variables"][0].update(domain="positive", initial=1)
        m["variables"] += [{"id": k, "initial": 0, "domain": "real"} for k in ("y", "z")]
        m["agents"][0].update(
            controls=["x", "y", "z"],
            constraints=[
                {"id": "resource", "expression": "x+y+1.000000000000001*z=1"},
                {"id": "hedge", "expression": "y+z=0"},
            ],
        )
        candidate = {
            "values": {"x": 1, "y": 0, "z": 0},
            "multipliers": {"mu_a_resource": 1, "mu_a_hedge": -1},
        }
        checks = system.verify(system.parse(m), candidate)
        self.assertLess(abs(checks["residuals"]["stationarity.a.z"]), 1e-12)
        self.assertEqual(checks["residuals"]["tangent.a"], 1)
        self.assertFalse(checks["valid"])
        self.assertEqual(run(m)["status"], "not_converged")

    def test_bad_start_is_diagnosed_without_excluding_a_valid_start(self):
        m = one("log(x)-x", -1)
        m["starts"] = [{"x": 0.7}]
        output = run(m)
        self.assertEqual(output["solver"]["attempts"][0]["outcome"], "domain_error")
        self.assertAlmostEqual(output["candidate"]["values"]["x"], 1)
        c = {"values": {"x": -1}, "multipliers": {}}
        self.assertEqual(system.verify(system.parse(m), c)["reason"], "undefined_or_nonfinite")


class ExpressionTests(unittest.TestCase):
    def test_derivatives_versus_independent_symmetric_differences(self):
        parameters = {"s": 0.45}
        env = {**parameters, "x": 1.8, "y": 0.94}
        for expression in (
            "x**s * y**(1-s)",
            "(x**s + y**s)**(1/s)",
            "exp(-x/y) + sqrt(x) - log(y)",
            "x*y/(1+x**2)",
        ):
            f = algebra.parse(expression, {"x", "y"}, parameters, "objective")
            _, grad = f.evaluate(env, {"x", "y"})
            for k in ("x", "y"):
                with self.subTest(expression=expression, variable=k):
                    exact = f.derivative(k, parameters).evaluate(env)[0]
                    pressure = [f.evaluate({**env, k: env[k] + h})[0] for h in (1e-5, -1e-5)]
                    self.assertAlmostEqual(exact, grad[k], places=12)
                    self.assertAlmostEqual(exact, (pressure[0] - pressure[1]) / 2e-5, places=8)

    def test_literal_and_parameter_powers_at_zero(self):
        m = one("x**z - x**2", 0)
        m["parameters"] = {"z": {"domain": "unit_interval", "value": 0}}
        self.assertEqual(run(m)["checks"]["objectives"]["a"], 1)

    def test_reject_unsupported_or_ambiguous_input(self):
        for expression in [
            "__import__('sys')",
            "os.system(x)",
            "log.__class__",
            "x[0]",
            "(lambda q:q)(x)",
            "x for x in range(2)",
            "x**x",
            "1e400",
            "1e-400",
            "x**65",
            "x**(1/0)",
            "0xA + x",
            "False + x",
            "x // 1",
            "2 # text",
            "sum(x)",
            "log(x,2)",
            "N + x",
            "- " * 25 + "x",
            "x + " * 120 + "x",
        ]:
            with self.subTest(expr=expression), self.assertRaises(SpecError):
                system.parse(one(expression))

    def test_invalid_domains_closure_and_ownership(self):
        for update, code in [
            (lambda m: m["agents"][1].update(controls=["c"]), "shared_control"),
            (lambda m: m["agents"][0].update(controls=["z"]), "unknown_control"),
            (lambda m: m["variables"][0].update(initial=0), "domain_violation"),
            (lambda m: m.update(numeraire="l"), "unknown_numeraire"),
            (lambda m: m["parameters"]["A"].update(value=-1), "domain_violation"),
            (lambda m: m["variables"][0].update(id="mu_reserved"), "invalid_symbol"),
            (
                lambda m: m["parameters"].update(z={"value": 1, "domain": "real"}),
                "unused_parameter",
            ),
            (lambda m: m["equations"][2].update(check_only=False), "closure_count"),
            (lambda m: m["equations"][2].update(check_only="yes"), "invalid_flag"),
            (lambda m: m["equations"][0].update(expression="pi <= p"), "invalid_equation"),
            (lambda m: m.update(starts=[{"h": -1}]), "domain_violation"),
            (lambda m: m.update(starts=[{}]), "empty_start"),
            (
                lambda m: m["agents"][0]["constraints"][0].update(expression="p = w"),
                "missing_control",
            ),
        ]:
            with self.subTest(code=code), self.assertRaises(SpecError) as ctx:
                m = example()
                update(m)
                system.parse(m)
            self.assertEqual(ctx.exception.code, code)

    def test_work_limits(self):
        m = one("-x*x")
        m["agents"][0]["constraints"] = [
            {"id": f"b{i}", "expression": f"x <= {i}"} for i in range(7)
        ]
        with self.assertRaises(SpecError) as e:
            system.parse(m)
        self.assertEqual(e.exception.code, "too_many_inequalities")
        m["agents"][0]["constraints"].pop()
        m["starts"] = [{"x": 2}, {"x": 3}]
        with self.assertRaises(SpecError) as e:
            system.parse(m)
        self.assertEqual(e.exception.code, "work_limit")
        with (
            patch.object(system, "_Budget", return_value=system._Budget(1)),
            self.assertRaises(SpecError),
        ):
            run(example())

    def test_cli_and_portable_record(self):
        path = ROOT / "examples/economic_system.json"
        output = subprocess.check_output(
            [sys.executable, "-m", "econspec", "export", path], cwd=ROOT
        )
        record = decode_json(output)
        self.assertEqual(replay(record)["status"], "reproduced")
        self.assertEqual(record["arguments"]["model"]["parameters"]["psi"]["value"], "0.5")
        record["result"]["solution"]["candidate"]["values"]["w"] = 0
        with self.assertRaises(SpecError):
            replay(record)
        for name in ("cournot", "production_network", "factor_trade", "compute_trade", "varieties"):
            with self.subTest(name=name):
                record = call_tool("export_experiment", {"model": example(name)})
                self.assertEqual(replay(json.loads(encode_json(record)))["status"], "reproduced")


class ArchivedCandidates(unittest.TestCase):
    def test_sdk_numeric_export_survives_lossless_cli_decoder(self):
        model = json.loads((ROOT / "examples/economic_system.json").read_text())
        result = call_tool("export_experiment", {"model": model})
        saved = decode_json(encode_json(result).encode())
        self.assertEqual(replay(saved)["status"], "reproduced")
        saved["result"]["compiled"]["model"]["parameters"]["psi"]["value"] += 1
        with self.assertRaises(SpecError) as ctx:
            replay(saved)
        self.assertTrue(ctx.exception.path.endswith("psi.value"))

    def test_audit_uses_stored_levels_in_both_envelopes_and_all_branches(self):
        for tool in ("solve_equilibrium", "run_model"):
            for multiple in (False, True):
                model = one("-(1e8*(x**2-1))**2" if multiple else "-(1e8*(x-1))**2")
                if multiple:
                    model["starts"] = [{"x": -1}]
                args = {"model": model}
                record = {"tool": tool, "arguments": args, "result": call_tool(tool, args)}
                for index in range(2 if multiple else 1):
                    with self.subTest(tool=tool, multiple=multiple, index=index):
                        saved = decode_json(encode_json(record).encode())
                        self.assertEqual(replay(saved)["status"], "reproduced")
                        row = saved["result"]
                        path = "record.result"
                        if tool == "run_model":
                            row = row["solution"]
                            path += ".solution"
                        if multiple:
                            row = row["candidates"][index]
                            path += f".candidates[{index}]"
                        point = row["candidate"]
                        point["values"]["x"] = (-1 if index else 1) * 1.00000000000002
                        self.assertFalse(system.verify(system.parse(model), point)["valid"])
                        with self.assertRaises(SpecError) as caught:
                            replay(saved)
                        self.assertEqual(caught.exception.code, "replay_mismatch")
                        self.assertEqual(caught.exception.path, path + ".candidate")

    def test_user_equation_names_do_not_select_fiscal_comparison_rules(self):
        for name in ("budget", "rate", "gamma", "government_balance", "capacity", "budget_slack"):
            with self.subTest(name=name):
                model = example()
                model["agents"][0]["constraints"][0]["id"] = name
                saved = call_tool("export_experiment", {"model": model})
                errors = saved["result"]["solution"]["checks"]["residuals"]
                errors["household." + name] += 2.2e-16
                self.assertEqual(replay(saved)["status"], "reproduced")
                errors["household." + name] += 2e-13
                with self.assertRaises(SpecError) as caught:
                    replay(saved)
                self.assertTrue(caught.exception.path.endswith(".residuals.household." + name))

    def test_no_candidates_is_reproducible_and_parameters_are_exact(self):
        model = one("log(x)", -1)
        record = call_tool("export_experiment", {"model": model})
        self.assertEqual(record["result"]["solution"]["candidates"], [])
        self.assertEqual(replay(record)["status"], "reproduced")
        record = call_tool("export_experiment", {"model": example()})
        record["result"]["compiled"]["parameters"]["psi"] += 2e-16
        with self.assertRaises(SpecError):
            replay(record)
