"""Price and capacity comparisons must survive changes of numerical scale."""

import unittest

from econspec import SpecError, call_tool, replay
from econspec.data_compute import TOL, Parameters
from econspec.resale import audit_row


def synthesis(beta=0.5, **params):
    scenario = {
        "kind": "synthesis",
        "model": Parameters(**params).to_dict(),
        "settings": {"beta": beta, "zeta1": 0.5, "zeta2": 0.5},
    }
    args = {"scenario": scenario}
    result = call_tool("audit_branches", args)
    replay({"tool": "audit_branches", "arguments": args, "result": result})
    return result["branches"]


class BranchPrecisionTests(unittest.TestCase):
    def test_price_bounds_do_not_depend_on_consumption_scale(self):
        # theta=1 fixes delta_N/N and the allocation when N changes.
        for N in (1e-10, 1e-7, 1, 1e7):
            with self.subTest(N=N):
                rows = synthesis(N=N, theta=1, chi_s=0.5, chi_c=0.5)
                both = rows["both"]
                z = both["candidate"]
                self.assertAlmostEqual(z["p_fc"] / z["p_fc_upper"], 1.215955385856402)
                self.assertEqual(both["status"], "rejected")
                self.assertEqual(both["failed"], ["price"])
                self.assertEqual(rows["compute"]["status"], "passed_checks")
                self.assertEqual(synthesis(N=N, theta=1)["both"]["status"], "passed_checks")

    def test_price_and_cap_rounding_to_same_subnormal_cannot_certify_a_tie(self):
        # Both numbers can round to the smallest positive binary64 despite
        # the same 18.8% price violation visible at N = 1.
        params = {"theta": 1, "chi_s": 0.5, "chi_c": 0.5, "gamma": 1.38722}
        self.assertEqual(synthesis(**params)["both"]["failed"], ["price"])
        with self.assertRaises(SpecError) as caught:
            synthesis(**params, N=1e-100)
        self.assertEqual(caught.exception.code, "numeric_range")

    def test_negative_price_at_tiny_scale_fails_separately(self):
        both = synthesis(N=1e-10, theta=1, chi_s=0.5, chi_c=0.5, phi=2)["both"]
        z = both["candidate"]
        self.assertLess(abs(z["p_fc"]), TOL)
        self.assertLess(z["p_fc"] / z["p_fc_upper"], -0.3)
        self.assertEqual(both["failed"], ["price", "branch_condition"])

    def test_tiny_capacities_still_distinguish_both_strict_branches(self):
        for beta, expected in ((0.5, "compute"), (4, "storage")):
            with self.subTest(beta=beta):
                rows = synthesis(beta=beta, chi_s=1e10, chi_c=1e10)
                z = rows[expected]["candidate"]
                self.assertLess(max(z["d"], beta * z["K_c"]), TOL)
                self.assertEqual(
                    [k for k, v in rows.items() if v["status"] == "passed_checks"], [expected]
                )

    def test_capacity_tie_belongs_only_to_the_kink(self):
        # Equal elasticities and zero privacy give s = eta1/(1+zeta1)
        # in the compute branch. Pick beta to bind both capacities there.
        beta = 0.65 / (1.5 - 0.65)
        for cost in (1e-8, 1, 1e10):
            with self.subTest(cost=cost):
                rows = synthesis(beta=beta, chi_s=cost, chi_c=cost, phi=0)
                self.assertFalse(rows["compute"]["tests"]["branch_condition"])
                self.assertEqual(rows["both"]["status"], "passed_checks")

    def test_tiny_mixed_data_payments_need_relative_agreement(self):
        # Choose delta_N so that brP = A*psi, then perturb just one payment.
        p = Parameters()
        psi = 1e-12
        payment = (1 - 1 / p.gamma) * p.eta1 * psi
        dn = p.N * payment / (p.eta2 * (1 / p.gamma + payment) - payment)
        row = {
            "d": 1,
            "K_c": 4,
            "kappa": 0.3,
            "delta_N": dn,
            "psi": psi,
            "log_c": 0,
            "privacy": -0.05,
            "W": -0.05,
        }
        self.assertTrue(audit_row(p, "mixed", row)["price_test_passed"])
        wrong = audit_row(p, "mixed", {**row, "psi": psi * 2})
        self.assertLess(abs(wrong["price_margin"]), TOL)
        self.assertFalse(wrong["price_test_passed"])

    def test_strict_incentives_require_resolvable_gaps(self):
        # At the innovation corner bu and A can both be much smaller than TOL.
        p = Parameters(eta1=1e-12)
        A = (1 - 1 / p.gamma) * p.eta1
        row = {"d": 1, "K_c": 4, "kappa": 0.3, "log_c": 0, "privacy": -0.05, "W": -0.05}
        for ratio, passed in ((1 + 1e-12, False), (1.2, True)):
            payment = ratio * A
            dn = p.N * payment / (p.eta2 * (1 / p.gamma + A) - payment)
            result = audit_row(p, "innovation", {**row, "delta_N": dn})
            self.assertGreater(result["price_margin"], 0)
            self.assertLess(result["price_margin"], TOL)
            self.assertEqual(result["price_test_passed"], passed)

        # At the production corner the comparable quantity is the value/cost ratio.
        p = Parameters(theta=0, N=1)
        row.update(kappa=0, delta_N=0)
        threshold = audit_row(p, "production", row)["entry_ratio"]
        for ratio, passed in ((1 - 1e-12, False), (0.8, True)):
            result = audit_row(Parameters(theta=0, N=threshold / ratio), "production", row)
            self.assertGreater(result["price_margin"], 0)
            self.assertEqual(result["price_test_passed"], passed)
