"""Independent recursions, determinacy and tampering checks for monetary responses."""

import unittest
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError
from econspec import new_keynesian as nk
from econspec.jsonio import decode_json, encode_json


def example():
    return decode_json(
        (Path(__file__).resolve().parents[1] / "examples/new_keynesian.json").read_bytes()
    )


def backward_irf(m, reset):
    """Long zero-terminal approximation with no proportional-response ansatz."""
    beta, sigma, chi, px, pp, rho, u, q = map(
        float, (m.beta, m.sigma, m.chi, m.phi_x, m.phi_pi, m.persistence, m.shock, reset)
    )
    kappa = (sigma + chi) * q * (1 / (1 - q) - beta)
    x_next = pi_next = 0.0
    path = []
    for t in reversed(range(m.periods + 180)):
        shock = u * rho**t
        x = (sigma * x_next + (1 - pp * beta) * pi_next - shock) / (sigma + px + pp * kappa)
        pi = beta * pi_next + kappa * x
        i = sigma * (x_next - x) + pi_next
        path.append({"nominal_rate": i, "real_rate": i - pi_next, "output_gap": x, "inflation": pi})
        x_next, pi_next = x, pi
    return list(reversed(path))[: m.periods]


class MonetaryResponses(unittest.TestCase):
    def setUp(self):
        self.m = nk.parse(example())

    def test_impact_and_source_mapping(self):
        compiled = nk.compile_problem(self.m)
        self.assertEqual(nk.parse(compiled["model"]), self.m)
        self.assertEqual(
            {r["id"] for r in compiled["equations"] if r["source"]},
            {"calvo", "is", "phillips", "rule", "shock", "real_rate", "unique"},
        )
        result = nk.solve(self.m)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["diagnostics"], compiled["diagnostics"])
        for name, k, responses in (
            ("baseline", "103/600", ("-903/419050", "-103/209525", "2503/1676200", "2709/1676200")),
            ("policy", "101/100", ("-301/307350", "-202/153675", "499/1229400", "301/409800")),
        ):
            self.assertEqual(result["diagnostics"][name]["kappa"], k)
            impact = result["candidate"][name]["path"][0]
            for key, value in zip(
                ("output_gap", "inflation", "nominal_rate", "real_rate"), responses, strict=True
            ):
                self.assertEqual(impact[key], value)
        delta = result["candidate"]["comparison"][0]
        self.assertGreater(F(delta["delta_output_gap"]), 0)
        self.assertLess(F(delta["delta_inflation"]), 0)
        self.assertLess(F(delta["delta_nominal_rate"]), 0)
        self.assertTrue(result["checks"]["valid"])

    def test_all_quarters_against_a_long_backward_recursion(self):
        for economy in (
            self.m,
            replace(self.m, sigma="5/2", chi="3/4", persistence="2/3", shock="-1/200"),
            replace(self.m, periods=1, persistence="7/8", reset_probability="3/20"),
        ):
            result = nk.solve(economy)
            for name, q in (
                ("baseline", economy.baseline_reset_probability),
                ("policy", economy.reset_probability),
            ):
                path = result["candidate"][name]["path"]
                for row, ref in zip(path, backward_irf(economy, q), strict=True):
                    for key, value in ref.items():
                        with self.subTest(name=name, quarter=row["t"], metric=key):
                            self.assertAlmostEqual(float(F(row[key])), value, places=14)

    def test_one_period_display_does_not_assume_zero_future_inflation(self):
        short = nk.solve(replace(self.m, periods=1))["candidate"]
        long = nk.solve(replace(self.m, periods=nk.MAX_PERIODS))["candidate"]
        for key in ("baseline", "policy"):
            self.assertEqual(short[key]["path"], long[key]["path"][:1])
            self.assertNotEqual(
                short[key]["path"][0]["nominal_rate"], short[key]["path"][0]["real_rate"]
            )
        # The rule innovation can raise the real rate even if the nominal rate falls.
        c = nk.solve(replace(self.m, persistence="1/2"))["candidate"]["policy"]["path"][0]
        self.assertEqual(c["nominal_rate"], "-1/2100")
        self.assertEqual(c["real_rate"], "1/2100")

    def test_zero_and_transitory_innovations(self):
        zero = nk.solve(replace(self.m, shock=0))["candidate"]
        iid = nk.solve(replace(self.m, persistence=0))["candidate"]
        for name in ("baseline", "policy"):
            path = iid[name]["path"]
            self.assertEqual(path[0]["nominal_rate"], path[0]["real_rate"])
            self.assertEqual(path[1:], zero[name]["path"][1:])
            for row in zero[name]["path"]:
                self.assertTrue(all(v == "0" for k, v in row.items() if k != "t"))
        same = nk.solve(replace(self.m, reset_probability="1/4"))["candidate"]
        self.assertEqual(same["baseline"], same["policy"])
        self.assertTrue(all(v == "0" for d in same["comparison"] for k, v in d.items() if k != "t"))

    def test_passive_rule_and_unit_root_do_not_select_an_equilibrium(self):
        candidate = nk.solve(self.m)["candidate"]
        for phi, status in (("4/5", "indeterminate"), (1, "unit_root")):
            m = replace(self.m, phi_pi=phi, phi_x=0)
            with patch.object(nk, "_solve_linear", side_effect=AssertionError):
                r = nk.solve(m)
                self.assertFalse(nk.verify(m, candidate)["valid"])
            self.assertEqual(r["status"], status)
            self.assertIsNone(r["candidate"])
            self.assertFalse(r["converged"])
            self.assertFalse(r["checks"]["valid"])
            self.assertEqual(r["partial"], {})
            for d in r["diagnostics"].values():
                self.assertEqual(d["status"], status)
                self.assertLess(F(d["determinant"]), 1)
                self.assertEqual(F(d["det_I_minus_M"]) == 0, phi == 1)

    def test_margin_sign_and_two_distinct_determinacy_regimes(self):
        # Inflation feedback below unity can suffice if the gap responds strongly.
        mixed = nk.solve(replace(self.m, phi_pi="99/100", phi_x="3/10"))
        self.assertEqual(mixed["status"], "indeterminate")
        self.assertEqual(mixed["diagnostics"]["baseline"]["status"], "determinate")
        self.assertEqual(mixed["diagnostics"]["policy"]["status"], "indeterminate")
        self.assertEqual(set(mixed["partial"]), {"baseline"})
        self.assertTrue(mixed["partial"]["baseline"]["checks"]["valid"])
        self.assertIsNone(mixed["candidate"])
        self.assertTrue(nk.solve(replace(self.m, phi_pi="99/100", phi_x=2))["checks"]["valid"])
        for n, status in ((1, "determinate"), (-1, "indeterminate")):
            phi = 1 + F(n, 10**17)
            self.assertEqual(float(phi), 1.0)
            diagnostics = nk.solve(replace(self.m, phi_pi=phi, phi_x=0))["diagnostics"]
            self.assertEqual(diagnostics["policy"]["status"], status)

    def test_independent_checker_detects_tampering_without_solver(self):
        m = self.m
        candidate = decode_json(encode_json(nk.solve(m)["candidate"]).encode())
        with (
            patch.object(nk, "_response", side_effect=AssertionError),
            patch.object(nk, "_slope", side_effect=AssertionError),
            patch.object(nk, "_diagnose", side_effect=AssertionError),
            patch.object(nk, "_solve_linear", side_effect=AssertionError),
        ):
            self.assertTrue(nk.verify(m, candidate)["valid"])
            for name in ("baseline", "policy"):
                for key in ("nominal_rate", "inflation", "output_gap", "real_rate", "shock"):
                    with self.subTest(name=name, key=key):
                        bad = deepcopy(candidate)
                        row = bad[name]["path"][-1]
                        row[key] = str(F(row[key]) + F(1, 10**80))
                        checks = nk.verify(m, bad)
                        self.assertFalse(checks["valid"])
                        self.assertFalse(checks[name]["valid"])
            bad = deepcopy(candidate)
            bad["comparison"][0]["delta_inflation"] = 0
            self.assertFalse(nk.verify(m, bad)["valid"])
            bad = deepcopy(candidate)
            bad["policy"]["reset_probability"] = "1/3"
            self.assertFalse(nk.verify(m, bad)["valid"])

    def test_input_domains_and_path_shape(self):
        for key, value in (
            ("beta", 1),
            ("beta", 0),
            ("persistence", -1),
            ("persistence", 1),
            ("sigma", 0),
            ("chi", -1),
            ("phi_pi", -1),
            ("phi_x", -1),
            ("baseline_reset_probability", 0),
            ("reset_probability", 1),
            ("shock", True),
        ):
            with self.subTest(key=key), self.assertRaises(SpecError) as error:
                spec = example()
                spec["parameters"][key] = value
                nk.parse(spec)
            self.assertEqual(error.exception.path, "model.parameters." + key)
        for t in (True, 0, nk.MAX_PERIODS + 1):
            with self.assertRaises(SpecError):
                replace(self.m, periods=t)
        bad = nk.solve(self.m)["candidate"]
        bad["baseline"]["path"][0]["t"] = False
        with self.assertRaises(SpecError) as error:
            nk.verify(self.m, bad)
        self.assertEqual(error.exception.path, "candidate.baseline.path[0].t")
        bad["baseline"]["path"].pop()
        with self.assertRaises(SpecError) as error:
            nk.verify(self.m, bad)
        self.assertEqual(error.exception.code, "invalid_length")
