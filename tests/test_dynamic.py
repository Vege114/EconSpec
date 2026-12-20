"""History-specific decisions, news timing and independent Euler checks."""

import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, dynamic, replay
from econspec.jsonio import decode_json

ROOT = Path(__file__).resolve().parents[1]


def read(stem):
    return decode_json((ROOT / "examples" / (stem + ".json")).read_bytes())


def solve(spec):
    return call_tool("solve_equilibrium", {"model": spec})


class HistoryTests(unittest.TestCase):
    def test_ramsey_levels_prices_and_terminal_utility(self):
        source = read("ramsey")
        reference = solve(source)
        for key, side in (("productivity", "candidate"), ("baseline_productivity", "baseline")):
            model = read("dynamic_ramsey")
            model["series"]["A"] = source[key]
            result = solve(model)
            self.assertTrue(result["checks"]["valid"])
            actual = result["candidate"]
            old = reference[side]
            for i, point in enumerate(actual["nodes"]):
                self.assertAlmostEqual(point["states"]["k"], old["capital"][i], places=9)
                self.assertAlmostEqual(point["values"]["next_k"], old["capital"][i + 1], places=9)
                for name, out in (
                    ("c", "consumption"),
                    ("y", "output"),
                    ("w", "wage"),
                    ("r", "rental"),
                    ("investment", "investment"),
                ):
                    self.assertAlmostEqual(point["values"][name], old[out][i], places=9)
            self.assertAlmostEqual(actual["utilities"]["family"], old["W"], places=9)

    def test_rbc_conditionals_labor_and_unexpected_impulse(self):
        m = read("rbc")
        compiled = call_tool("compile_model", {"model": m})
        rows = [e for e in compiled["equations"] if e["id"] == "stationarity.family.next_k"]
        self.assertEqual(len(rows), 15)
        self.assertIn("n1(", rows[0]["expression"])
        self.assertIn("terminal", rows[-1]["expression"])
        self.assertIn("model.agents[0].constraints[0].expression", rows[0]["inputs"])
        result = solve(m)
        self.assertTrue(result["checks"]["valid"])
        nodes = result["candidate"]["nodes"]
        for node in compiled["histories"]:
            i = node["id"]
            point = nodes[i]
            v = point["values"]
            self.assertAlmostEqual(v["w"] / v["c"] ** 2, 2.5 * v["hours"], places=9)
            self.assertAlmostEqual(v["c"] + v["investment"], v["y"], places=9)
            if node["children"]:
                lo, hi = node["children"]
                p = 0.8 if node["shock"] == 0 else 0.2
                expected = 0
                for j, weight in ((lo, p), (hi, 1 - p)):
                    self.assertEqual(nodes[j]["states"]["k"], v["next_k"])
                    nxt = nodes[j]["values"]
                    expected += weight * (0.92 + nxt["r"]) / nxt["c"] ** 2
            else:
                expected = 1 / v["next_k"] ** 2
            self.assertAlmostEqual(1 / v["c"] ** 2, 0.96 * expected, places=9)
        # At date 1 the productivity innovation changes decisions given the same inherited stock.
        self.assertGreater(nodes[2]["values"]["hours"], nodes[1]["values"]["hours"])
        self.assertGreater(nodes[2]["values"]["investment"], nodes[1]["values"]["investment"])
        self.assertGreater(nodes[2]["values"]["c"], nodes[1]["values"]["c"])

    def test_deterministic_reduction(self):
        spec = read("rbc")
        spec["process"] = {"initial": 0, "values": {"A": [1, 1]}, "transition": [[1, 0], [0, 1]]}
        spec["variables"].pop()
        del spec["parameters"]["chi"]
        h = spec["agents"][0]
        h["controls"].remove("hours")
        h["objective"] = h["objective"].split(" - chi")[0]
        h["constraints"][0]["expression"] = h["constraints"][0]["expression"].replace("*hours", "")
        spec["equations"][1]["expression"] = "hd=1"
        reference = read("ramsey")
        reference["productivity"] = reference["baseline_productivity"] = [1] * 4
        actual = solve(spec)["candidate"]["nodes"]
        expected = solve(reference)["candidate"]
        self.assertEqual(len(actual), 4)
        for i, node in enumerate(actual):
            self.assertAlmostEqual(node["values"]["c"], expected["consumption"][i], places=9)
            self.assertAlmostEqual(node["values"]["next_k"], expected["capital"][i + 1], places=9)

    def test_audit_never_runs_newton_or_uses_derived_euler(self):
        model = read("rbc")
        m = dynamic.parse(model)
        point = solve(model)["candidate"]
        with (
            patch.object(dynamic, "_evaluate", side_effect=AssertionError),
            patch.object(dynamic, "_step", side_effect=AssertionError),
        ):
            self.assertTrue(dynamic.verify(m, point)["valid"])
            for key, group in (
                ("k", "states"),
                ("w", "values"),
                ("next_k", "values"),
                ("mu_family_budget", "multipliers"),
            ):
                changed = deepcopy(point)
                changed["nodes"][2][group][key] += 1e-3
                self.assertFalse(dynamic.verify(m, changed)["valid"])
            point["utilities"]["family"] += 1
            self.assertFalse(dynamic.verify(m, point)["valid"])

    def test_invalid_timing_transition_and_tree_limits(self):
        for change in (
            lambda m: m["agents"][0].update(controls=["c", "k", "hours"]),
            lambda m: m["agents"][0].update(terminal="w*k"),
            lambda m: m.update(periods=12),
            lambda m: m["process"].update(transition=[[1, 1], [0, 1]]),
            lambda m: m["process"].update(transition=[[-1, 2], [0, 1]]),
            lambda m: m["process"].update(initial=True),
            lambda m: m.update(series={"A": [1, 1, 1, 1]}),
            lambda m: m["variables"][0].update(id="next_x"),
            lambda m: m["equations"].pop(0),
            lambda m: m["agents"][0].update(discount="chi"),
        ):
            spec = read("rbc")
            change(spec)
            with self.assertRaises(SpecError):
                dynamic.parse(spec)

    def test_record_and_wrong_goods_clearance(self):
        m = read("dynamic_ramsey")
        record = call_tool("export_experiment", {"model": m})
        self.assertEqual(replay(record)["status"], "reproduced")
        record["result"]["solution"]["candidate"]["nodes"][0]["values"]["c"] += 1
        with self.assertRaises(SpecError):
            replay(record)
        m["equations"][-1]["expression"] = "y=c+investment+0.02"
        r = solve(m)
        self.assertEqual(r["status"], "rejected")
        self.assertFalse(r["checks"]["valid"])

    def test_sdk_to_cli_and_tiny_history_corruption(self):
        import json

        from econspec.jsonio import encode_json

        spec = json.loads((ROOT / "examples/rbc.json").read_text())
        record = call_tool("export_experiment", {"model": spec})
        self.assertEqual(replay(decode_json(encode_json(record).encode()))["status"], "reproduced")
        # Even one ulp violates exact inheritance across branches.
        record["result"]["solution"]["candidate"]["nodes"][1]["states"]["k"] += 1e-14
        with self.assertRaises(SpecError) as error:
            replay(record)
        self.assertIn("candidate", error.exception.path)

    def test_origins_and_omitted_terminal(self):
        raw = read("dynamic_ramsey")
        z = dynamic.compile_problem(dynamic.parse(raw))
        self.assertEqual(z["diagnostics"]["unknowns"], z["diagnostics"]["closure_equations"])
        self.assertEqual(z["diagnostics"]["conditional_euler"], 11)
        self.assertEqual(z["diagnostics"]["terminal"], 1)
        self.assertEqual(z["diagnostics"]["check_only"], 12)
        euler = next(e for e in z["equations"] if e.get("timing") == "terminal")
        self.assertIn("model.agents[0].terminal", euler["inputs"])
        self.assertIn("model.agents[0].discount", euler["inputs"])
        self.assertIn("model.states.k", euler["inputs"])
        self.assertEqual(z["terminal_payoffs"][1]["field"], None)
        raw = read("rbc")
        z = dynamic.compile_problem(dynamic.parse(raw))
        e = next(e for e in z["equations"] if e.get("timing") == "conditional_expectation")
        self.assertIn("model.process.transition[0]", e["inputs"])

    def test_constraints_current_values_and_nonanticipation(self):
        # The choice is made before tomorrow's shock. No private forward
        # information is permitted, including when both child prices agree.
        raw = read("rbc")
        family = raw["agents"][0]
        family["constraints"].append({"id": "hour_limit", "expression": "hours <= 0.40"})
        system = dynamic.parse(raw)
        compiled = dynamic.compile_problem(system)
        self.assertEqual(compiled["diagnostics"]["complementarity"], 15)
        eq = next(e for e in compiled["equations"] if e["id"] == "family.hour_limit")
        self.assertEqual(eq["multiplier"], "mu_family_hour_limit")
        self.assertIn("⟂", eq["expression"])
        z = dynamic.solve(system)
        self.assertTrue(z["converged"], z["solver"])
        self.assertEqual(len(z["checks"]["binding"]), 11)
        self.assertTrue(all(n["values"]["hours"] <= 0.40 + 1e-10 for n in z["candidate"]["nodes"]))
        for n in z["checks"]["binding"]:
            self.assertGreaterEqual(n["multiplier"], -1e-10)
        x = deepcopy(z["candidate"])
        x["nodes"][0]["multipliers"]["mu_family_hour_limit"] = -0.1
        self.assertFalse(dynamic.verify(system, x)["valid"])
