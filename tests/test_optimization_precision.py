"""Check that small residuals correspond to a feasible supporting face."""

import json
import unittest
from fractions import Fraction
from unittest.mock import patch

from econspec import SpecError, call_tool, replay
from econspec import optimization as opt


def linear(*slopes):
    names = "xyzw"[: len(slopes)]
    return {
        "kind": opt.KIND,
        "variables": [{"id": k, "start": 0} for k in names],
        "objective": {k: {"linear": a} for k, a in zip(names, slopes)},
        "constraints": [],
    }


def equation(name, rhs, **coefficients):
    return {"id": name, "coefficients": coefficients, "sense": "=", "rhs": rhs}


class LinearPrecisionTests(unittest.TestCase):
    def check_solution(self, model):
        problem = opt.parse(model)
        self.assertEqual(opt.parse(problem.to_dict()), problem)
        result = opt.solve(problem)
        self.assertTrue(result["converged"], result)
        self.assertEqual(result["status"], "optimal")
        with patch.object(opt, "solve", side_effect=AssertionError("No optimizer in verification")):
            self.assertEqual(opt.verify(problem, result["candidate"]), result["checks"])
        record = call_tool("export_experiment", {"model": model})
        self.assertEqual(replay(json.loads(json.dumps(record)))["status"], "reproduced")
        return result

    def test_unbounded_ray_not_hidden_by_nearly_parallel_objective(self):
        for a in ("1.00000000001", "1.0000000000000000000001"):
            # x = a*t, y = -t earns (a-1)*t without limit.
            model = linear(1, 1)
            model["constraints"] = [equation("eq", 0, x=1, y=a)]
            p = opt.parse(model)
            self.assertEqual(opt.parse(opt.compile_problem(p)["model"]), p)
            self.assertFalse(opt.solve(p)["converged"])
            check = opt.verify(p, {"values": {"x": 0, "y": 0}, "multipliers": {"eq": 1}})
            self.assertLess(check["max_residual"], opt.TOLERANCE)
            self.assertFalse(check["valid"])
            self.assertEqual(check["reason"], "inconsistent_linear_kkt")

    def test_inconsistent_rows_and_distant_feasible_points(self):
        model = linear(0)
        model["constraints"] = [
            equation("a", 1, x=1),
            equation("b", "1.000000000001", x=1),
        ]
        self.assertFalse(opt.solve(opt.parse(model))["converged"])
        near = {"values": {"x": 1}, "multipliers": {"a": 0, "b": 0}}
        self.assertFalse(opt.verify(opt.parse(model), near)["feasible"])
        model = linear(1, 1)
        a = "1.000000000001"
        model["constraints"] = [equation("a", 1, x=1, y=1), equation("b", a, x=1, y=a)]
        check = opt.verify(
            opt.parse(model),
            {"values": {"x": 1, "y": 0}, "multipliers": {"a": 1, "b": 0}},
        )
        self.assertFalse(check["valid"])
        result = self.check_solution(model)
        self.assertEqual(result["candidate"]["values"], {"x": 0, "y": 1})

    def test_almost_coincident_inequalities_must_have_a_common_point(self):
        for quadratic in (0, -1):
            model = linear(-2 * quadratic)
            model["objective"]["x"]["quadratic"] = quadratic
            model["variables"][0].update(start=1, upper=1)
            floor = {**equation("floor", "1.00000000000000001", x=1), "sense": ">="}
            model["constraints"] = [floor]
            result = opt.solve(opt.parse(model))
            self.assertFalse(result["converged"])
            self.assertFalse(result["checks"]["feasible"])
            self.assertEqual(result["checks"]["reason"], "no_nearby_feasible_point")
            floor["rhs"] = "0.99999999999999999"
            self.check_solution(model)

    def test_redundant_equalities_and_nonunique_multipliers(self):
        model = linear(1, 1, 0)
        model["variables"][2]["start"] = 7
        model["constraints"] = [
            equation("total", 4, x=1, y=1),
            equation("twice", 8, x=2, y=2),
        ]
        result = self.check_solution(model)
        self.assertEqual(result["candidate"]["values"]["z"], 7)
        self.assertEqual(result["checks"]["objective"], 4)
        candidate = {
            "values": {"x": 1, "y": 3, "z": 6},
            "multipliers": {"total": "1/2", "twice": "1/4"},
        }
        self.assertTrue(opt.verify(opt.parse(model), candidate)["valid"])

    def test_tiny_slope_and_tiny_binding_row(self):
        for cap, x in [(10, 1), ("2e-9", "1e-9")]:
            model = linear("1e-9")
            model["variables"][0]["upper"] = cap
            candidate = {"values": {"x": x}, "multipliers": {"upper.x": "1e-9"}}
            check = opt.verify(opt.parse(model), candidate)
            self.assertTrue(check["feasible"])
            self.assertLess(abs(check["complementarity"]["upper.x"]), opt.TOLERANCE)
            self.assertFalse(check["valid"])
            self.assertEqual(check["binding"], [])
            self.assertIn("upper.x", check["binding_violations"])
            result = self.check_solution(model)
            self.assertEqual(result["candidate"]["values"]["x"], float(cap))
            self.assertEqual(result["candidate"]["multipliers"]["upper.x"], 1e-9)

    def test_exact_bounds_and_rounded_candidates(self):
        model = linear(1)
        model["variables"][0].update(lower="1.00000000000000001", upper=1)
        with self.assertRaises(SpecError) as ctx:
            opt.parse(model)
        self.assertEqual(ctx.exception.code, "invalid_bounds")
        model["variables"][0].update(lower="1/3", upper="1/3")
        for slope in (0, 1, "1e9"):
            model["objective"]["x"]["linear"] = slope
            result = self.check_solution(model)
            x = result["candidate"]["values"]["x"]
            self.assertAlmostEqual(float(Fraction(x)), 1 / 3)
        self.assertEqual(x, "1/3")

    def test_weakly_active_rows_remain_inequalities(self):
        model = linear(0)
        model["variables"][0].update(lower="1/3", upper="0.333333333333334")
        candidate = {"values": {"x": 1 / 3}, "multipliers": {"lower.x": 0, "upper.x": 0}}
        self.assertTrue(opt.verify(opt.parse(model), candidate)["valid"])
        self.check_solution(model)

    def test_positive_multipliers_need_a_common_face(self):
        model = linear(0)
        model["objective"]["x"] = {"log": 1}
        model["variables"][0].update(start=1, upper=1)
        model["constraints"] = [{**equation("cap", "1.00000000001", x=1), "sense": "<="}]
        candidate = {"values": {"x": 1}, "multipliers": {"cap": 0.5, "upper.x": 0.5}}
        check = opt.verify(opt.parse(model), candidate)
        self.assertTrue(check["feasible"])
        self.assertFalse(check["valid"])
        self.assertEqual(check["reason"], "inconsistent_active_rows")
        self.check_solution(model)

    def test_nonzero_multiplier_requires_its_own_binding_row(self):
        model = linear(0)
        model["variables"][0].update(start=1, upper=5)
        model["objective"]["x"] = {"log": "1e-9"}
        p = opt.parse(model)
        bad = {"values": {"x": 1}, "multipliers": {"upper.x": "1e-9"}}
        check = opt.verify(p, bad)
        self.assertTrue(check["feasible"])
        self.assertFalse(check["valid"])
        result = self.check_solution(model)
        self.assertAlmostEqual(result["candidate"]["multipliers"]["upper.x"], 2e-10, delta=1e-18)

    def test_mixed_objective_does_not_hide_unbounded_linear_subproblem(self):
        model = linear(1, 1, 0)
        model["objective"]["z"] = {"quadratic": -1}
        model["constraints"] = [equation("eq", 0, x=1, y="1.00000000000000000001")]
        result = opt.solve(opt.parse(model))
        self.assertEqual(result["status"], "not_converged")
        self.assertEqual(result["checks"]["relative_tangent_error"], 1)

    def test_offsetting_linears_cannot_hide_positive_log_derivative(self):
        model = linear(1, 1)
        model["variables"][0]["start"] = 1
        model["objective"]["x"]["log"] = 1
        model["constraints"] = [equation("eq", 0, x=1, y=1)]
        point = {"values": {"x": 1e12, "y": -1e12}, "multipliers": {"eq": 1}}
        check = opt.verify(opt.parse(model), point)
        self.assertFalse(check["valid"])
        self.assertEqual(check["relative_tangent_error"], 1)
        # A cap really does make the same objective attain a maximum.
        model["variables"][0]["upper"] = 10
        result = self.check_solution(model)
        self.assertEqual(result["candidate"]["values"], {"x": 10, "y": -10})

    def test_genuine_interior_solution_along_the_budget_line(self):
        model = linear(1, 1)
        for i, k in enumerate("xy"):
            model["variables"][i]["start"] = 1
            model["objective"][k]["log"] = i + 1
        model["constraints"] = [equation("budget", 3, x=1, y=1)]
        result = self.check_solution(model)
        self.assertAlmostEqual(result["candidate"]["values"]["x"], 1)
        self.assertAlmostEqual(result["candidate"]["values"]["y"], 2)

    def test_unbounded_log_ray_with_nearly_dependent_constraints(self):
        # y = t, z = -t gives x = 1 + (a-1)t. Even when float(a) rounds to 1,
        # log(x) grows without bound. Row and objective scales must not matter.
        for a, scale, weight in (
            ("1.000000000000001", 1, 1),
            ("1.0000000000000000000000001", 10**8, "1e-9"),
            ("1.0000000000000000000000001", "1e-8", 10**8),
        ):
            with self.subTest(a=a, scale=scale, weight=weight):
                model = linear(0, 0, 0)
                model["variables"][0]["start"] = 1
                model["objective"]["x"] = {"log": weight}
                model["constraints"] = [
                    equation("budget", 1, x=1, y=1, z=a),
                    equation("balance", 0, y=scale, z=scale),
                ]
                p = opt.parse(model)
                point = {
                    "values": {"x": 1, "y": 0, "z": 0},
                    "multipliers": {
                        "budget": weight,
                        "balance": -Fraction(weight) / Fraction(scale),
                    },
                }
                check = opt.verify(p, point)
                self.assertTrue(check["feasible"])
                self.assertFalse(check["valid"])
                self.assertEqual(check["relative_tangent_error"], 1)
                dx, dy, dz = (Fraction(check["ascent_direction"][k]) for k in "xyz")
                self.assertGreater(dx, 0)
                self.assertEqual(dx + dy + Fraction(a) * dz, 0)
                self.assertEqual(dy + dz, 0)
                self.assertEqual(opt.solve(p)["status"], "not_converged")

    def test_one_sided_ascent_and_genuine_constrained_optimum(self):
        model = linear(0, 0, 0)
        model["variables"][0]["start"] = 1
        model["objective"]["x"] = {"sqrt": 2}
        model["constraints"] = [
            {**equation("budget", 1, x=1, y=1, z="1.000000000000001"), "sense": "<="},
            {**equation("balance", 0, y=1, z=1), "sense": ">="},
        ]
        for bound in ("upper", "lower"):
            with self.subTest(bound=bound):
                model["variables"][2] = {"id": "z", "start": 0, bound: 0}
                # With all rows treated as equations this face is a singleton.
                # z <= 0 allows ascent by reducing z, whereas z >= 0 caps x at 1.
                point = {
                    "values": {"x": 1, "y": 0, "z": 0},
                    "multipliers": {"budget": 1, "balance": 1, f"{bound}.z": "1e-15"},
                }
                p = opt.parse(model)
                check = opt.verify(p, point)
                if bound == "upper":
                    self.assertFalse(check["valid"])
                    self.assertEqual(check["relative_tangent_error"], 1)
                    self.assertFalse(opt.solve(p)["converged"])
                else:
                    self.assertTrue(check["valid"])
                    self.assertEqual(self.check_solution(model)["candidate"]["values"]["x"], 1)

    def test_weakly_binding_limit_can_prevent_ascent(self):
        # The multiplier on z >= 1 can round to zero. A nearby, looser floor
        # cannot bind simultaneously and should not displace the tighter one.
        model = linear(0, 0, 0)
        model["variables"][0]["start"] = 1
        model["variables"][2].update(start=1, lower=1)
        model["objective"]["x"] = {"log": 1}
        a = "1.0000000000000000000000001"
        model["constraints"] = [
            equation("budget", str(1 + Fraction(a)), x=1, y=1, z=a),
            equation("balance", 1, y=1, z=1),
            {**equation("loose", "0.999999999", z=1), "sense": ">="},
        ]
        self.assertEqual(self.check_solution(model)["candidate"]["values"]["z"], 1)

    def test_ascent_can_require_combining_two_free_directions(self):
        model = linear(0, 0, 0, 0)
        for v in model["variables"][:2]:
            v["start"] = 1
            model["objective"][v["id"]] = {"log": 1}
        model["constraints"] = [
            equation("first", 1, x=1, z="1/2", w="1/2"),
            equation("second", 1, y=1, z="-1/2", w="-0.500000000000001"),
        ]
        # Moving z or w alone nearly offsets the two utilities. Moving z = -t,
        # w = t holds x at 1 and increases y without limit.
        record = call_tool("export_experiment", {"model": model})
        result = record["result"]["solution"]
        self.assertEqual(result["status"], "not_converged")
        self.assertEqual(result["checks"]["relative_tangent_error"], 1)
        self.assertEqual(replay(json.loads(json.dumps(record)))["status"], "reproduced")
        # A genuinely redundant direction leaves x + y = 2, so x = y = 1 is optimal.
        model["constraints"][1]["coefficients"]["w"] = "-1/2"
        self.check_solution(model)
