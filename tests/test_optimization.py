"""KKT compilation, numerical branches and independent candidate checks."""

import json
import math
import unittest
from copy import deepcopy

from econspec import optimization as opt
from econspec.jsonio import decode_json
from econspec.model import SpecError
from econspec.resources import bundled_dir


def example(name):
    return decode_json((bundled_dir("examples") / f"optimization_{name}.json").read_bytes())


def single(objective, **bounds):
    return {
        "kind": opt.KIND,
        "variables": [{"id": "x", "start": 1, **bounds}],
        "objective": {"x": objective},
        "constraints": [],
    }


class OptimizationTests(unittest.TestCase):
    def checked(self, raw):
        problem = opt.parse(raw)
        self.assertEqual(problem, opt.parse(problem.to_dict()))
        result = opt.solve(problem)
        self.assertTrue(result["converged"], result)
        self.assertTrue(result["checks"]["valid"])
        self.assertTrue(result["checks"]["feasible"])
        self.assertLessEqual(result["checks"]["max_residual"], opt.TOLERANCE)
        self.assertEqual(result["status"], result["checks"]["status"])
        self.assertEqual(result["checks"], opt.verify(problem, result["candidate"]))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        return result

    def test_compile_sources_derivatives_and_signs(self):
        m = example("consumer")
        m["constraints"][0]["sense"] = "="
        compiled = opt.compile_problem(opt.parse(m))
        budget = compiled["constraints"]["budget"]
        self.assertEqual(budget["source"], m["constraints"][0]["source"])
        self.assertEqual(budget["original"]["sense"], "=")
        self.assertEqual(budget["slack"]["constant"], 10)
        self.assertEqual(budget["slack"]["coefficients"]["food"], -2)
        self.assertEqual(budget["sign"], "free")
        self.assertIsNone(budget["complementarity"])
        self.assertEqual(compiled["constraints"]["lower.food"]["path"], "model.variables[0].lower")
        row = compiled["stationarity"]["food"]
        self.assertEqual(row["derivative"]["1/x"], 0.6)
        self.assertEqual(row["multiplier_coefficients"], {"budget": -2, "lower.food": 1})
        firm = opt.compile_problem(opt.parse(example("firm")))
        self.assertEqual(firm["stationarity"]["labor"]["derivative"]["1/sqrt(x)"], 1)
        self.assertEqual(firm["constraints"]["capacity"]["path"], "model.constraints[0]")
        self.assertTrue(firm["constraints"]["capacity"]["complementarity"])

    def test_log_consumer_prices_shares_and_starts(self):
        for price, share, income, start in [
            (2, 0.6, 10, 1),
            (100, 0.001, 10, 10),
            (0.1, 0.4, 0.1, 5),
        ]:
            with self.subTest(price=price, share=share):
                m = example("consumer")
                m["variables"][0]["start"] = start
                m["objective"] = {"food": {"log": share}, "cloth": {"log": 1 - share}}
                m["constraints"][0]["rhs"] = income
                m["constraints"][0]["coefficients"]["food"] = price
                result = self.checked(m)
                self.assertEqual(result["start"]["food"], start)
                candidate = result["candidate"]
                self.assertAlmostEqual(candidate["values"]["food"], share * income / price)
                self.assertAlmostEqual(candidate["values"]["cloth"], (1 - share) * income)
                self.assertAlmostEqual(candidate["multipliers"]["budget"], 1 / income)

    def test_capacity_switch_and_shadow_price(self):
        for cap in (2, 1, 0.5, 0.25, 0.0001):
            with self.subTest(cap=cap):
                m = example("firm")
                m["constraints"][0]["rhs"] = cap
                result = self.checked(m)
                x = min(1, cap)
                self.assertAlmostEqual(result["candidate"]["values"]["labor"], x)
                mu = result["candidate"]["multipliers"]["capacity"]
                self.assertAlmostEqual(mu, 1 / math.sqrt(x) - 1)
                self.assertAlmostEqual(result["checks"]["objective"], 2 * math.sqrt(x) - x)
                self.assertAlmostEqual(result["checks"]["complementarity"]["capacity"], 0)
                self.assertEqual("capacity" in result["checks"]["binding"], cap <= 1)

    def test_equality_and_corner_with_weakly_concave_linear_objective(self):
        m = {
            "kind": opt.KIND,
            "variables": [{"id": k, "start": 1, "lower": 0} for k in ("x", "y")],
            "objective": {"x": {"linear": -1}, "y": {"linear": -3}},
            "constraints": [
                {"id": "quota", "coefficients": {"x": 1, "y": 1}, "sense": "=", "rhs": 4}
            ],
        }
        result = self.checked(m)
        self.assertEqual(result["candidate"]["values"], {"x": 4, "y": 0})
        self.assertEqual(result["candidate"]["multipliers"]["quota"], -1)
        self.assertEqual(result["candidate"]["multipliers"]["lower.y"], 2)

    def test_bounds_and_geq(self):
        m = single({"linear": 6, "quadratic": -1}, lower=0, upper=2)
        result = self.checked(m)
        self.assertEqual(result["candidate"]["values"]["x"], 2)
        self.assertEqual(result["candidate"]["multipliers"]["upper.x"], 2)
        m["variables"][0].pop("upper")
        m["constraints"] = [{"id": "quota", "coefficients": {"x": 1}, "sense": ">=", "rhs": 4}]
        result = self.checked(m)
        self.assertEqual(result["candidate"]["values"]["x"], 4)
        self.assertEqual(result["candidate"]["multipliers"]["quota"], 2)

    def test_nonconcave_stationary_minimum_is_only_a_candidate(self):
        result = self.checked(single({"quadratic": 1}, lower=-1, upper=1))
        self.assertEqual(result["status"], "candidate")
        self.assertFalse(result["checks"]["concavity_sufficient"])
        self.assertEqual(result["candidate"]["values"]["x"], 0)

    def test_equalities_alone_do_not_certify_an_inequality_branch(self):
        problem = opt.parse(example("firm"))
        candidate = opt.solve(problem)["candidate"]
        candidate["values"]["labor"] = 1
        candidate["multipliers"]["capacity"] = 0
        check = opt.verify(problem, candidate)
        self.assertEqual(check["stationarity"]["labor"], 0)
        self.assertFalse(check["valid"])
        self.assertFalse(check["feasible"])
        self.assertEqual(check["primal_violations"]["capacity"], 0.75)

        # Direction of the dual incentive is wrong, even with zero stationarity.
        problem = opt.parse(single({"linear": -1}, lower=0, upper=1))
        candidate = {"values": {"x": 1}, "multipliers": {"lower.x": 0, "upper.x": -1}}
        check = opt.verify(problem, candidate)
        self.assertTrue(check["feasible"])
        self.assertEqual(check["stationarity"]["x"], 0)
        self.assertFalse(check["valid"])
        self.assertEqual(check["dual_violations"]["upper.x"], 1)
        candidate = {"values": {"x": 0.5}, "multipliers": {"lower.x": 1, "upper.x": 0}}
        check = opt.verify(problem, candidate)
        self.assertFalse(check["valid"])
        self.assertEqual(check["complementarity"]["lower.x"], 0.5)

    def test_domains_and_missing_multipliers(self):
        for basis in ("sqrt", "log"):
            m = opt.parse(single({basis: 1}, lower=0))
            check = opt.verify(m, {"values": {"x": 0}, "multipliers": {"lower.x": 0}})
            self.assertEqual(check["feasible"], basis == "sqrt")
            self.assertFalse(check["differentiable"])
            self.assertFalse(check["valid"])
            self.assertIsNone(check["max_residual"])
        with self.assertRaises(SpecError) as ctx:
            opt.verify(m, {"values": {"x": 1}, "multipliers": {}})
        self.assertEqual(ctx.exception.path, "candidate.multipliers.lower.x")

    def test_no_false_certificate_for_infeasible_or_unbounded_problems(self):
        impossible = single({"quadratic": -1}, upper=0)
        impossible["constraints"] = [
            {"id": "floor", "sense": ">=", "coefficients": {"x": 1}, "rhs": 1}
        ]
        for m in (impossible, single({"linear": 1}), single({"log": 1})):
            result = opt.solve(opt.parse(m))
            self.assertEqual(result["status"], "not_converged")
            self.assertFalse(result["converged"])
            self.assertFalse(result["checks"]["valid"])
            self.assertGreater(result["solver"]["active_sets_tried"], 0)
        check = opt.verify(
            opt.parse(single({"log": 1})), {"values": {"x": 1e20}, "multipliers": {}}
        )
        self.assertLess(check["stationarity"]["x"], opt.TOLERANCE)
        self.assertEqual(check["relative_stationarity"]["x"], 1)
        self.assertFalse(check["valid"])

    def test_precise_errors_and_no_code_evaluation(self):
        source = example("firm")
        for path, value in [
            (("kind",), "unknown"),
            (("variables", 0, "start"), 0),
            (("variables", 0, "upper"), -1),
            (("variables", 0, "lower"), True),
            (("objective", "labor", "linear"), "1+2"),
            (("objective", "labor", "quadratic"), float("nan")),
            (("objective", "labor", "other"), 1),
            (("constraints", 0, "coefficients", "other"), 1),
            (("constraints", 0, "sense"), ">"),
            (("constraints", 0, "rhs"), "1e100"),
            (("source",), []),
        ]:
            m = deepcopy(source)
            obj = m
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(SpecError) as ctx:
                opt.parse(m)
            self.assertEqual(
                ctx.exception.path,
                "model" + "".join(f"[{k}]" if isinstance(k, int) else f".{k}" for k in path),
            )
        for key in ("variables", "constraints"):
            m = deepcopy(source)
            m[key].append(m[key][0])
            with self.assertRaises(SpecError) as ctx:
                opt.parse(m)
            self.assertEqual(ctx.exception.path, f"model.{key}[1].id")
