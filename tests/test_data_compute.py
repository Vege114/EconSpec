"""Primitives, numerical cross-validation and equilibrium conditions."""

import itertools
import json
import math
import unittest
from dataclasses import replace
from decimal import Decimal

from econspec.data_compute import (
    KIND,
    METRICS,
    REGIMES,
    Parameters,
    compile_spec,
    experiment,
    parse_spec,
    scan,
    solve,
    verify,
)
from econspec.decimal_audit import reference
from econspec.jsonio import decode_json
from econspec.model import SpecError
from econspec.resources import bundled_dir


class DataComputeTests(unittest.TestCase):
    def test_spec_parser_and_ranges(self):
        model = {"kind": KIND, "parameters": {"chi_c": "1/5", "theta": Decimal(".85")}}
        self.assertEqual(parse_spec(model), Parameters())
        example = decode_json((bundled_dir("examples") / "data_compute.json").read_bytes())
        self.assertEqual(parse_spec(example), Parameters())
        for key, value in (
            ("eta1", 0),
            ("eta2", 1),
            ("phi", -1),
            ("gamma", 1),
            ("theta", -0.01),
            ("chi_s", 0),
            ("chi_c", True),
            ("N", 0),
            ("N", math.inf),
            ("phi", float("nan")),
            ("eta1", "1/0"),
            ("phi", Decimal("1e-99999")),
            ("typo", 1),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(SpecError):
                parse_spec({"kind": KIND, "parameters": {key: value}})
        with self.assertRaises(SpecError):
            solve(Parameters(), "other")
        with self.assertRaises(SpecError):
            solve(Parameters(gamma=1.00001), "planner")

    def test_model_defaults_and_budget(self):
        p = Parameters()
        compiled = compile_spec(p)
        self.assertAlmostEqual(compiled["Gamma"], 79 / 60)
        self.assertEqual(compiled["weights"]["market"], {"alpha": 0.4, "beta": 0.6})
        z = experiment(p)
        self.assertTrue(all(z["checks"][r]["valid"] for r in REGIMES))
        m, s = z["market"], z["planner"]
        self.assertAlmostEqual(m["w"] + p.N * m["pi"] + m["p_d"] * m["d"], m["c"])
        self.assertAlmostEqual(m["p_Kc"], p.chi_c * m["w"])
        self.assertAlmostEqual(s["K_c"], 2.5664490349979245)
        self.assertAlmostEqual(s["kappa"] - m["kappa"], 0.17978706470639)
        self.assertAlmostEqual(s["W"] - m["W"], 0.095790231616188)
        self.assertAlmostEqual(z["consumption_equivalent"], 0.10052818376069)
        # Restore the market privacy level in the compensating-variation calculation.
        self.assertAlmostEqual(
            math.log(m["c"] * (1 + z["consumption_equivalent"])) + m["privacy"], s["W"]
        )
        x = z["fixed_market_data"]
        self.assertAlmostEqual(x["kappa"], 0.45395527400923885)
        self.assertAlmostEqual(
            x["reallocation_gain"] + x["storage_adjustment_gain"], s["W"] - m["W"]
        )

    def test_independent_decimal_newton(self):
        for params in (
            {},
            {"phi": 0},
            {"eta1": 0.05},
            {"eta1": 0.95},
            {"eta2": 0.2},
            {"eta2": 0.9},
            {"N": 0.1},
            {"gamma": 6, "chi_s": 0.5, "chi_c": 0.1},
        ):
            p = Parameters(**params)
            for name in REGIMES:
                with self.subTest(params=params, regime=name):
                    high = reference(p.to_dict()["parameters"], name)
                    self.assertLessEqual(Decimal(high["gradient_norm"]), Decimal("1e-45"))
                    row = solve(p, name)
                    for k in METRICS:
                        self.assertAlmostEqual(float(high["values"][k]), row[k], delta=1e-12)

    def test_candidate_tampering_is_detected(self):
        p = Parameters()
        for name in REGIMES:
            z = solve(p, name)
            # Disregard the reported maximum and re-evaluate every quantity.
            self.assertTrue(verify(p, name, {**z, "residual": 100})["valid"])
            for key in z.keys() - {"residual"}:
                with self.subTest(regime=name, field=key):
                    check = verify(p, name, {**z, key: z[key] * 1.01, "residual": 0})
                    self.assertFalse(check["valid"])
        with self.assertRaises(SpecError):
            verify(p, "market", solve(p, "planner"))
        with self.assertRaises(SpecError):
            verify(p, "market", {**solve(p, "market"), "kappa": 0})

    def test_zero_privacy_and_symmetric_elasticities(self):
        for eta in (0.15, 0.5, 0.85):
            p = Parameters(eta1=eta, eta2=eta, phi=0)
            z = experiment(p)
            for r in REGIMES:
                self.assertAlmostEqual(z[r]["L_s"], eta)
            self.assertEqual(z["market"]["p_d"], 0.0)
            self.assertGreater(z["planner"]["kappa"], z["market"]["kappa"])
            self.assertAlmostEqual(z["fixed_market_data"]["W"], z["planner"]["W"])

    def test_zero_cost_order_and_the_positive_cost_reversal(self):
        for e1, e2 in itertools.product((0.2, 0.65, 0.9), repeat=2):
            for g in (1.8, 4.0):
                z = experiment(Parameters(eta1=e1, eta2=e2, phi=0, gamma=g, chi_c=0.3))
                m, p = z["market"], z["planner"]
                self.assertLess(m["kappa"], p["kappa"])
                if e1 == e2:
                    self.assertAlmostEqual(m["d"], p["d"])
                else:
                    self.assertGreater((m["d"] - p["d"]) * (e1 - e2), 0)
        self.assertLess(experiment(Parameters(eta1=0.7, phi=0))["planner_minus_market"]["d"], 0)
        self.assertGreater(
            experiment(Parameters(eta1=0.7, phi=0.01))["planner_minus_market"]["d"], 0
        )

    def test_ui_parameter_corners(self):
        domains = [
            (0.05, 0.95),
            (0.05, 0.95),
            (0.05, 1),
            (0.05, 1),
            (1.5, 6),
            (0.1, 5),
            (0, 1),
            (0, 1),
        ]
        for params in itertools.product(*domains):
            z = experiment(Parameters(*params))
            json.dumps(z, allow_nan=False)
            for r in REGIMES:
                self.assertLess(z[r]["residual"], 1e-11)
            self.assertLessEqual(z["market"]["W"], z["fixed_market_data"]["W"] + 1e-11)
            self.assertLessEqual(z["fixed_market_data"]["W"], z["planner"]["W"] + 1e-11)

    def test_independent_allocations_and_scan(self):
        p = Parameters(phi=0.01)
        result = scan(p, "eta1", [0.1, 0.8, 0.1])
        first, second, last = result["points"]
        self.assertEqual(first, last)
        self.assertLess(first["market"]["d"], first["planner"]["d"])
        self.assertGreater(second["market"]["d"], second["planner"]["d"])
        self.assertEqual(second["market"]["W"], solve(replace(p, eta1=0.8), "market")["W"])
        for key, values in (("gamma", [2, 1]), ("gamma", []), ("phi", [0] * 202), ("x", [1])):
            with self.assertRaises(SpecError):
                scan(p, key, values)
