"""Offline numeric provenance, including exact prices and invalid references."""

import math
import unittest
from decimal import Decimal

from econspec.delivery_values import resolve_values
from econspec.model import SpecError


def record(x):
    return {
        "tool": "run_model",
        "result": {
            "solution": {
                "candidate": {"values": {"x": x}, "multipliers": {"lower.x": 0}},
                "series": [{"price": "3/8"}, {"price": "5/8"}],
            },
            "compiled": {"input": 50},
        },
    }


def op(name, *args):
    return {"op": name, "args": list(args)}


X = "base.solution.candidate.values.x"
Y = "alt.solution.candidate.values.x"
PRICE = "base.solution.series[0].price"


class DeliveryValues(unittest.TestCase):
    def test_scenario_outputs_and_derivations(self):
        values = resolve_values(
            {"base": record(2), "alt": record(Decimal("3.5"))},
            {
                "base_x": X,
                "alt_x": Y,
                "alt_delta": op("sub", Y, X),
                "base_margin": op("mul", PRICE, Decimal(".5"), X),
                "base_multiplier": "base.solution.candidate.multipliers.lower.x",
                "total": op("add", "base.solution.series.1.price", X, Y),
                "utility": op("log", op("exp", X)),
                "ratio": op("div", op("pow", X, 2), X),
                "bound": op("min", 10, op("max", 0, op("abs", op("sub", X, Y)))),
            },
        )
        self.assertEqual(
            values,
            {
                "base_x": 2,
                "alt_x": 3.5,
                "alt_delta": 1.5,
                "base_margin": 0.375,
                "base_multiplier": 0,
                "total": 6.125,
                "utility": 2,
                "ratio": 2,
                "bound": 1.5,
            },
        )

    def test_joint_solution_and_exact_prices(self):
        prices = {"prices": {"wage": "1337/990", "good": "1"}}
        joint = {"joint": {"tool": "solve_equilibrium", "result": prices}}
        sources = {"base_wage": "joint.prices.wage", "alt_good": "joint.prices.good"}
        self.assertEqual(resolve_values(joint, sources), {"base_wage": 1337 / 990, "alt_good": 1})

    def test_require_relevant_sources(self):
        records = {"base": record(2), "alt": record(3)}
        for code, sources in (
            ("missing_source", {"a": op("add", 2, 5)}),
            ("missing_source", {"a": X, "b": 3}),
            ("wrong_scenario", {"base_x": Y, "alt_x": X}),
            ("unused_record", {"base_x": X}),
            ("unknown_record", {"base_x": "other.solution.x"}),
            ("invalid_source", {"x": "base.compiled.input"}),
        ):
            with self.subTest(code=code, sources=sources), self.assertRaises(SpecError) as err:
                resolve_values(records, sources)
            self.assertEqual(err.exception.code, code)

    def test_only_joint_can_stand_in_for_both_scenarios(self):
        for name in ("base", "alt", "other"):
            source = f"{name}.solution.candidate.values.x"
            with self.subTest(name=name), self.assertRaises(SpecError) as err:
                resolve_values({name: record(2)}, {"base_x": source, "alt_x": source})
            self.assertEqual(err.exception.code, "wrong_scenario")

    def test_numeric_scalars_only(self):
        for value in (
            True,
            False,
            [],
            {},
            None,
            "x",
            "0/0",
            "1/0",
            "nan",
            math.inf,
            math.nan,
            10**512,
            Decimal("1e-9999"),
            Decimal("sNaN"),
        ):
            with self.subTest(value=value), self.assertRaises(SpecError) as err:
                resolve_values({"base": record(value)}, {"base_x": X})
            self.assertEqual(err.exception.path, "sources.base_x")

    def test_invalid_expressions_are_localized(self):
        cycle = op("abs")
        cycle["args"].append(cycle)
        broad = op("add", *[op("add", *[X] * 16)] * 16)
        for expr in (
            cycle,
            broad,
            "base",
            "base..solution",
            "base.solution.series[-1].price",
            "base.solution.series.2.price",
            "base.solution.series[0]price",
            "base.solution.candidate",
            "base.solution.__class__",
            "base." + "a" * 512,
            op("exec", X),
            op("abs", X, X),
            op("div", X, 0),
            op("add", X, True),
            op("exp", 1e5),
            op("pow", -2, 0.5),
            op("mul", X, 1e308),
            op("log", op("sub", X, X)),
            op("add", X, op("div", 1e-300, 1e300)),
            {"op": "abs", "args": [X], "extra": 0},
        ):
            with self.subTest(expr=expr), self.assertRaises(SpecError) as err:
                resolve_values({"base": record(2)}, {"x": expr})
            self.assertTrue(err.exception.path.startswith("sources.x"))

    def test_malformed_containers(self):
        for records, sources in (
            ({}, {"x": X}),
            ({"base": None}, {"x": X}),
            ({"base": record(2)}, {}),
            ({"base": record(2)}, {"x": {"op": [], "args": []}}),
            ({"base": record(2)}, {"x": {"op": "sub", "args": {}}}),
            ({"base": record(2)}, {str(i): X for i in range(257)}),
        ):
            with self.subTest(records=records), self.assertRaises(SpecError):
                resolve_values(records, sources)
