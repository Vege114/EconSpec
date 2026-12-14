"""Branch checks, mechanism experiments, and scenario dispatch."""

import json
import unittest

from econspec import SpecError, call_tool
from econspec.data_compute import METRICS, REGIMES, Parameters, solve
from econspec.extensions import EXTENSIONS, illustrations, run_extension
from econspec.externalities import solve_privacy, solve_uncontrolled
from econspec.synthesis import solve_synthesis


class AdditionalModelTests(unittest.TestCase):
    def test_synthetic_candidates_and_kkt(self):
        params = {"beta": 0.5, "zeta1": 0.5, "zeta2": 0.5}
        base = solve_synthesis(Parameters(), **params)
        self.assertFalse(base["storage"]["case_passed"])
        self.assertFalse(base["compute"]["case_passed"])
        self.assertTrue(base["both"]["case_passed"] and base["both"]["price_passed"])
        self.assertAlmostEqual(base["both"]["K_c"], 10 / 3)
        self.assertAlmostEqual(base["both"]["D_f"], 5 / 3)
        changed = solve_synthesis(Parameters(chi_s=0.5, chi_c=0.5), **params)
        both, compute = changed["both"], changed["compute"]
        self.assertTrue(both["case_passed"])
        self.assertFalse(both["price_passed"])
        self.assertGreater(both["p_fc"], both["p_fc_upper"])
        self.assertTrue(compute["case_passed"] and compute["price_passed"])
        self.assertAlmostEqual(compute["K_c"], 1.2050473263972468)
        self.assertAlmostEqual(compute["log_c"], 0.018975934569519)
        self.assertAlmostEqual(compute["log_c_using_Df_twice"], -0.16117523351755)
        for row in (compute, both):
            self.assertAlmostEqual(row["K_c"] * 0.5, row["D_f"])
            self.assertAlmostEqual(row["K_c"] + row["d"], 2)
            self.assertLess(row["residual"], 1e-11)
        with self.assertRaises(SpecError):
            solve_synthesis(Parameters(), beta=0, zeta1=0.5, zeta2=0.5)

    def test_privacy_gradient_and_uncontrolled_reductions(self):
        p = Parameters()
        for r in REGIMES:
            z = solve_privacy(p, r, exponent=0)
            for k in METRICS:
                self.assertAlmostEqual(z[k], solve(p, r)[k])
        external = solve_uncontrolled(p, D_hat=0, eta1_hat=0.5, eta2_hat=0.5, phi_hat=0.1)
        for k in METRICS:
            self.assertAlmostEqual(external[k], solve(p, "market")[k])
        z = solve_privacy(p, "planner", exponent=1)

        # Vary L_s in the primitive utility while holding κ constant.
        def utility(s):
            d, K, k = s / p.chi_s, (1 - s) / p.chi_c, z["kappa"]
            dn = p.N**p.theta * d**p.eta2 * (K * k) ** (1 - p.eta2)
            y = d**p.eta1 * (K * (1 - k) / (p.N + dn)) ** (1 - p.eta1)
            import math

            return (
                math.log(y * (p.N + dn) ** (p.gamma / (p.gamma - 1))) - p.phi * d**2 * (1 + K) / 2
            )

        s = z["L_s"]
        self.assertAlmostEqual(utility(s), z["W"])
        self.assertGreater(z["W"], max(utility(s - 1e-4), utility(s + 1e-4)))
        self.assertGreater(s, solve_privacy(p, "market", exponent=1)["L_s"])

    def test_free_data_changes_welfare_not_budget_cost(self):
        p = Parameters()
        outcomes = [
            solve_uncontrolled(p, D_hat=1, eta1_hat=0.3, eta2_hat=0.3, phi_hat=x) for x in (0, 2)
        ]
        for k in ("d", "K_c", "kappa", "c"):
            self.assertAlmostEqual(outcomes[0][k], outcomes[1][k])
        self.assertAlmostEqual(outcomes[0]["W"] - outcomes[1]["W"], 1)
        with self.assertRaises(SpecError):
            solve_uncontrolled(p, D_hat=-1, eta1_hat=0.3, eta2_hat=0.3, phi_hat=0.1)

    def test_all_nine_scenarios(self):
        cases = {c["scenario"]["kind"]: c["scenario"] for c in illustrations()}
        model = Parameters().to_dict()
        for name, opts in (
            ("synthesis", {"beta": 0.5, "zeta1": 0.5, "zeta2": 0.5}),
            ("resale", {}),
            ("digital", {"intensity": 0.4, "beta2": 0.5, "regime": "market", "literal": False}),
            ("algorithm", {"A": 2, "efficiency": 2, "regime": "open", "variant": "figure"}),
        ):
            cases[name] = {"kind": name, "model": model, "settings": opts}
        self.assertEqual(len(cases), 9)
        self.assertEqual(set(EXTENSIONS), set(cases))
        for kind, scenario in cases.items():
            with self.subTest(extension=kind):
                actual = call_tool("solve_extension", {"scenario": scenario})
                json.dumps(actual, allow_nan=False)
                with self.assertRaises(SpecError):
                    run_extension({**scenario, "arbitrary": "code"})
                with self.assertRaises(SpecError):
                    run_extension({**scenario, "settings": {**scenario["settings"], "unused": 0}})
        with self.assertRaises(SpecError):
            run_extension({**cases["growth"], "model": model})
        with self.assertRaises(SpecError):
            run_extension({"kind": "privacy", "settings": {"regime": "market", "exponent": 1}})
