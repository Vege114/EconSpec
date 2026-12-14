import json
import math
import unittest
from dataclasses import replace

from econspec.data_compute import Parameters
from econspec.knowledge import solve_knowledge
from econspec.model import SpecError


def welfare(p, A, omega, labor, data, k):
    """Direct evaluation of the appendix objective without first-order conditions."""
    K = (1 - labor) / p.chi_c
    da = A**p.theta * data**omega * labor ** (1 - omega)
    effective = (A + da) * data
    dn = p.N**p.theta * effective**p.eta2 * (k * K) ** (1 - p.eta2)
    per_firm = effective**p.eta1 * ((1 - k) * K / (p.N + dn)) ** (1 - p.eta1)
    consumption = (p.N + dn) ** (p.gamma / (p.gamma - 1)) * per_firm
    return math.log(consumption) - 0.5 * p.phi * data**2


class KnowledgeTests(unittest.TestCase):
    def test_foc_interior_and_finite_differences(self):
        for p, A, w in (
            (Parameters(), 1, 0.5),
            (Parameters(N=1.7, theta=0.25, eta2=0.4, chi_c=0.5), 1.3, 0.65),
            (Parameters(eta1=0.45, eta2=0.7, gamma=3.5, phi=0.3), 0.4, 0.3),
        ):
            x = solve_knowledge(p, A=A, omega=w)
            self.assertLess(x["residual"], 1e-11)
            self.assertLessEqual(x["global_gap"], 1e-9)
            self.assertAlmostEqual(x["L_a"] + p.chi_c * x["K_c"], 1)
            self.assertAlmostEqual(x["K_c1"] + x["K_c2"], x["K_c"])
            self.assertAlmostEqual(x["delta_A"], A**p.theta * x["d"] ** w * x["L_a"] ** (1 - w))
            args = [x["L_a"], x["d"], x["kappa"]]
            self.assertAlmostEqual(welfare(p, A, w, *args), x["W"])
            for i in range(3):
                h = 1e-5 * args[i]
                plus, minus = args.copy(), args.copy()
                plus[i] += h
                minus[i] -= h
                up = welfare(p, A, w, *plus)
                down = welfare(p, A, w, *minus)
                self.assertLess(max(up, down), x["W"])
                self.assertAlmostEqual((up - down) / (2 * h), 0, delta=1e-7)

    def test_baseline_beats_independent_grid_including_corners(self):
        p = Parameters()
        x = solve_knowledge(p, A=1, omega="1/2")
        best = max(
            welfare(p, 1, 0.5, i / 20, j / 4, k / 20)
            for i in range(20)
            for j in range(1, 33)
            for k in range(20)
        )
        self.assertGreater(x["W"], best)
        self.assertLess(x["W"] - best, 0.01)
        self.assertAlmostEqual(x["W"], 3.107846689, places=8)
        self.assertAlmostEqual(x["d"], 4.165436772, places=8)
        self.assertEqual(x, solve_knowledge(replace(p, chi_s=1.3), A=1, omega=0.5))
        json.dumps(x, allow_nan=False)

    def test_multiple_stationary_points(self):
        # A single bisection on log(ΔN/N) can stop at the low-innovation local maximum.
        p = Parameters(eta1=0.0004, eta2=0.57, chi_c=1.4, gamma=1.65, theta=0.11, phi=0.00125)
        A, w = 0.00008, 0.055
        x = solve_knowledge(p, A=A, omega=w)
        local = welfare(p, A, w, 0.0003014791986, 0.6283357659, 0.0000573240160)
        self.assertGreater(x["W"] - local, 0.016)
        self.assertAlmostEqual(x["W"], -0.3241722934, places=8)
        self.assertAlmostEqual(x["delta_N"], 0.3409708323, places=8)
        self.assertLessEqual(x["global_gap"], 1e-9)

    def test_printed_root_satisfies_a25_but_is_not_an_optimum(self):
        p = Parameters()
        w = 0.5
        x = solve_knowledge(p, A=1, omega=w, variant="printed")
        l_a, d, k, dn = (x[j] for j in ("L_a", "d", "kappa", "delta_N"))
        gr = p.Gamma * dn / (p.N + dn)
        self.assertAlmostEqual(
            gr * w * p.eta2 / l_a + (1 - w) * p.eta1 / l_a,
            ((1 - p.eta2) * dn + 1 - p.eta1) / (1 - l_a),
        )
        self.assertAlmostEqual(gr * (1 + w) * p.eta2 / l_a + w * p.eta1 / d, p.phi * d)
        self.assertAlmostEqual(gr * (1 - p.eta2) / k, (1 - p.eta1) / (1 - k))
        self.assertLess(x["printed_residual"], 1e-11)
        self.assertGreater(x["foc_residual"], 0.99)
        self.assertAlmostEqual(x["d"], 7933.342255, places=5)
        self.assertAlmostEqual(x["W"], welfare(p, 1, w, l_a, d, k))
        self.assertGreater(welfare(p, 1, w, l_a, d * 0.99, k), x["W"])
        self.assertAlmostEqual(x["global_gap"] + x["W"], 3.107846689, places=7)

    def test_invalid_inputs_and_missing_root(self):
        for overrides in (
            {"A": 0},
            {"A": True},
            {"omega": 0},
            {"omega": 1},
            {"omega": float("inf")},
            {"variant": "chart"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(SpecError):
                solve_knowledge(Parameters(), **({"A": 1, "omega": 0.5} | overrides))
        with self.assertRaises(SpecError) as exc:
            solve_knowledge(Parameters(phi=0), A=1, omega=0.5)
        self.assertEqual(exc.exception.code, "unbounded_welfare")
        with self.assertRaises(SpecError) as exc:
            solve_knowledge(Parameters(), A=1, omega=0.8, variant="printed")
        self.assertEqual(exc.exception.code, "no_bracket")
