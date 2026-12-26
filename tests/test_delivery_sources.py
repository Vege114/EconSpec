"""Economic evidence must survive the arithmetic, not just occur in the input."""

import unittest
from decimal import Decimal

from econspec import SpecError, call_tool
from econspec.delivery import build_delivery, verify_delivery
from econspec.delivery_values import resolve_values
from tests.test_delivery import sample
from tests.test_delivery_values import PRICE, X, Y, op, record


class SourceDependencies(unittest.TestCase):
    def assert_rejected(self, expr, code="missing_source", records=None):
        with self.assertRaises(SpecError) as caught:
            resolve_values(records or {"base": record(2)}, {"base_y": expr})
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(caught.exception.path, "sources.base_y")

    def test_constant_disguised_as_a_derived_field(self):
        for expr in (
            op("add", 1.30934, op("mul", 0, X)),
            op("mul", X, op("sub", 3, 3)),
            op("sub", X, X),
            op("sub", PRICE, "base.solution.series.0.price"),
            op("div", 0, X),
            op("div", X, X),
            op("div", op("mul", 2, X), X),
            op("mul", op("div", 1, X), X),
            op("pow", X, 0),
            op("pow", 1, X),
            op("sub", op("pow", X, 2), op("mul", X, X)),
            op("mul", op("pow", X, -1), X),
            op("add", X, op("mul", Decimal(-1), X)),
            op("sub", op("mul", X, PRICE), op("mul", PRICE, X)),
            op("sub", op("log", op("add", X, 2)), op("log", op("add", 2, X))),
            op("sub", op("min", X, 5), op("min", 5, X)),
            op("max", op("min", X, 5), 5),
            op("sub", op("exp", op("log", X)), X),
            op("add", op("gt", X, 1), op("le", X, 1)),
            op("ge", X, X),
            op("lt", op("add", 2, X), X),
        ):
            with self.subTest(expr=expr):
                self.assert_rejected(expr)

    def test_real_zero_and_equal_results_remain_sources(self):
        values = resolve_values(
            {"base": record(0), "alt": record(0)},
            {
                "base_tax": op("mul", 0.2, X),
                "alt_gain": op("sub", Y, X),
                "alt_improved": op("gt", Y, X),
                "alt_equivalent": op("ge", Y, X),
                "base_cap": op("min", X, -1),
                "base_floor": op("max", X, 1),
            },
        )
        self.assertEqual(list(values.values()), [0, 0, 0, 1, -1, 1])
        self.assertTrue(all(type(v) is float for v in values.values()))
        self.assertEqual(
            resolve_values({"base": record(2), "alt": record(2)}, {"ratio": op("div", Y, X)}),
            {"ratio": 1},
        )

    def test_cancelled_inputs_do_not_excuse_wrong_scenarios_or_spare_records(self):
        records = {"base": record(3), "alt": record(4)}
        for expr in (
            op("add", Y, op("mul", 0, X)),
            op("sub", op("add", X, Y), X),
            op("sub", op("mul", 2, op("add", X, Y)), op("mul", 2, X)),
            op("div", op("mul", X, Y), X),
            op("gt", op("add", X, Y), X),
            op("min", op("max", Y, X), Y, 15),
        ):
            with self.subTest(expr=expr):
                self.assert_rejected(expr, "wrong_scenario", records)
        with self.assertRaises(SpecError) as caught:
            resolve_values(records, {"total": op("add", X, op("sub", Y, Y))})
        self.assertEqual(caught.exception.code, "unused_record")
        self.assertEqual(caught.exception.path, "record.alt")

    def test_no_short_circuiting_invalid_branches_or_confusing_diagnostics_with_solutions(self):
        for bad, code in (
            ("base.solution.checks.tolerance", "invalid_source"),
            ("base.solution.start.x", "invalid_source"),
            ("base.solution.unknown.x", "unknown_result"),
            (op("div", X, 0), "invalid_expression"),
            (op("gt", X), "invalid_expression"),
        ):
            with self.subTest(bad=bad), self.assertRaises(SpecError) as caught:
                resolve_values({"base": record(2)}, {"x": op("mul", 0, bad)})
            self.assertEqual(caught.exception.code, code)

    def test_unchanged_receipt_with_forged_sources_fails_replay_and_build(self):
        plan = sample("plan")
        delivery = build_delivery(**plan)
        spoof = op(
            "add", delivery["values"]["base_payroll"], op("mul", 0, plan["sources"]["base_labor"])
        )
        plan["sources"]["base_payroll"] = delivery["sources"]["base_payroll"] = spoof
        for call in (
            lambda: verify_delivery(delivery, expected=sample("receipt")),
            lambda: build_delivery(**plan),
        ):
            with self.assertRaises(SpecError) as caught:
                call()
            self.assertEqual(caught.exception.code, "missing_source")
            self.assertEqual(caught.exception.path, "sources.base_payroll")


class AlternativeScenarios(unittest.TestCase):
    def test_four_regimes_and_indicators_survive_tool_transport_and_replay(self):
        models = sample("plan")["models"]
        regimes, sources = {}, {}
        for name, cost in (("base", 1), ("alt", 2)):
            old, new = name + "_old", name + "_new"
            regimes[old], regimes[new] = models["alt"], models["base"]
            path = ".solution.candidate.values.labor"
            gain = op("sub", op("sub", new + path, old + path), cost)
            sources[name + "_gain"] = gain
            for test in ("gt", "ge", "lt", "le"):
                sources[name + "_" + test] = op(test, gain, 0)
        output = call_tool("build_delivery", {"models": regimes, "sources": sources})
        replay = call_tool("verify_delivery", {"delivery": output})
        self.assertEqual(set(replay["records"]), set(regimes))
        self.assertEqual(
            replay["values"],
            {
                "base_gain": 1,
                "base_gt": 1,
                "base_ge": 1,
                "base_lt": 0,
                "base_le": 0,
                "alt_gain": 0,
                "alt_gt": 0,
                "alt_ge": 1,
                "alt_lt": 0,
                "alt_le": 1,
            },
        )
        self.assertTrue(all(type(x) is float for x in replay["values"].values()))

    def test_exact_record_takes_priority_and_group_suffix_is_required(self):
        for name in ("base_", "baseline", "alt_new", "base_old"):
            records = {name: record(4)}
            if name == "base_old":
                records["base"] = record(4)
            with self.subTest(name=name), self.assertRaises(SpecError) as caught:
                resolve_values(records, {"base_x": name + ".solution.candidate.values.x"})
            self.assertEqual(caught.exception.code, "wrong_scenario")
