"""Independent equations, permit incidence, fiscal identities and input controls."""

import json
import math
import unittest
from dataclasses import replace
from decimal import Decimal, localcontext
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, policy, replay
from econspec import data_compute as dc
from econspec import instruments as mix
from econspec.jsonio import decode_json

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "instrument_mix.json"


def _reference(m, planner=False):
    """Solve both marginal equations directly in labor units at 60 digits.

    This does not use the engine's entry-share root, its storage subproblem,
    any recovered price or its branch choice.
    """
    with localcontext() as ctx:
        ctx.prec = 60

        def D(value):
            return Decimal(str(value))

        e, f, cs, cc, g, N, t, phi = (D(getattr(m.base, k)) for k in dc.PARAMETERS)
        h = 1 - f
        b = D(1) if planner else 1 - 1 / g
        a = 1 / (g - 1) + e if planner else 1 / g
        qp, qi, qd = (
            1 - D(getattr(m.subsidies, k)) if not planner else D(1) for k in mix.SUBSIDIES
        )
        share = D(1) if planner else D(m.household_data_share) * (1 - D(m.data_income_tax))
        A, B, C, H = b * e / qd, b * (1 - e) / qp, a * f / qd, phi / (share * cs**2)
        target = D("1e-42")

        def foc(s, j):
            u = 1 - s - j
            entry = N**t * (s / cs) ** f * (j / cc) ** h
            r = entry / (N + entry)
            return (A + C * r) / s - H * s - B / u, a * h * r / j - qi * B / u, r, entry

        def root(s, j, fixed):
            for _ in range(80):
                u = 1 - s - j
                x, y, r, entry = foc(s, j)
                residual = abs(x) if fixed else max(abs(x), abs(y))
                if residual < target:
                    return s, j, y, entry
                v = r * (1 - r)
                xs = (C * f * v - A - C * r) / s**2 - H - B / u**2
                if fixed:
                    ds, dj = -x / xs, D(0)
                else:
                    xj = C * h * v / (s * j) - B / u**2
                    ys = a * h * f * v / (s * j) - qi * B / u**2
                    yj = a * h * (h * v - r) / j**2 - qi * B / u**2
                    det = xs * yj - xj * ys
                    ds, dj = (xj * y - yj * x) / det, (ys * x - xs * y) / det
                step = D(1)
                for _ in range(64):
                    s1, j1 = s + step * ds, j + step * dj
                    if min(s1, j1) > 0 and s1 + j1 < 1:
                        p, q, _, _ = foc(s1, j1)
                        if (abs(p) if fixed else max(abs(p), abs(q))) < residual:
                            s, j = s1, j1
                            break
                    step /= 2
                else:
                    raise ArithmeticError("No improving reference step")
            raise ArithmeticError("No reference root")

        s, j, _, entry = root(D(".36"), D(".18"), False)
        mu = D(0)
        if m.innovation_capacity is not None and j > cc * D(m.innovation_capacity):
            s, j, mu, entry = root(s, cc * D(m.innovation_capacity), True)
            if mu < 0:
                raise ArithmeticError("Negative shadow")
        d, K1, K2 = s / cs, (1 - s - j) / cc, j / cc
        M = N + entry
        y = d**e * (K1 / M) ** (1 - e)
        c = (M * y ** (1 - 1 / g)) ** (g / (g - 1))
        result = {
            "d": d,
            "K_c1": K1,
            "K_c2": K2,
            "delta_N": entry,
            "c": c,
            "W": c.ln() - phi * d**2 / 2,
        }
        if planner:
            return {**result, "shadow_value": mu * cc}
        wage = B * c / (1 - s - j)
        rent = mu * j * c
        household_data = phi * c * d**2
        # Recover the residual tax from the household, not the government ledger.
        tax = wage + N * c / (g * M) + household_data + (1 - D(m.public_rent_share)) * rent - c
        return {**result, "w": wage, "permit_price": mu * cc * c, "capacity_rent": rent, "tax": tax}


class Instruments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        cls.m = mix.parse(cls.raw)

    def test_neutral_recovers_paper_and_single_subsidy(self):
        for params in (
            dc.Parameters(),
            dc.Parameters(phi=0, eta1=0.8, eta2=0.45),
            dc.Parameters(N=3, gamma=5),
        ):
            result = mix.solve(mix.Mix(params))
            for key, regime in (("candidate", "market"), ("planner", "planner")):
                expected = dc.solve(params, regime)
                for name in (*dc.QUANTITIES, *(dc.PRICES if regime == "market" else ())):
                    self.assertAlmostEqual(result[key][name], expected[name], delta=1e-11, msg=name)
            self.assertEqual(result["candidate"]["subsidy"], 0)
            self.assertEqual(result["candidate"]["tax"], 0)
            self.assertEqual(result["candidate"], result["baseline"])
            self.assertEqual(result["candidate"], result["neutral"])
            for rate in (0.25, 0.7):
                q = mix.Mix(params, mix.Subsidies(innovation_compute=rate))
                row = mix.solve_market(q)
                expected = policy.solve(params, rate)
                for name in (
                    *dc.QUANTITIES,
                    *dc.PRICES,
                    "tax",
                    "subsidy",
                    "compute_bill",
                    "entry_cost",
                ):
                    self.assertAlmostEqual(row[name], expected[name], delta=1e-11, msg=name)

    def test_independent_decimal_reference(self):
        for m in (
            self.m,
            replace(self.m, innovation_capacity=None),
            replace(self.m, base=dc.Parameters(eta1=0.4, eta2=0.7, phi=0, theta=0, N=2)),
            replace(
                self.m,
                subsidies=mix.Subsidies(0.4, 0.12, 0.05),
                public_rent_share=1,
                innovation_capacity=1.1,
            ),
        ):
            output = mix.solve(m)
            for planner in (True, False):
                row = output["planner" if planner else "candidate"]
                with self.subTest(model=m, planner=planner):
                    for key, value in _reference(m, planner).items():
                        self.assertAlmostEqual(row[key], float(value), delta=1e-12, msg=key)

    def test_keep_comparison_scopes_and_accounts_distinct(self):
        result = mix.solve(self.m)
        row = result["candidate"]
        self.assertEqual(row["capacity_branch"], "binding")
        self.assertEqual(result["baseline"]["capacity_branch"], "binding")
        self.assertEqual(result["neutral"]["capacity_branch"], "slack")
        self.assertEqual(result["planner"]["capacity_branch"], "binding")
        self.assertTrue(all(t["valid"] for t in result["reference_checks"].values()))
        self.assertLess(row["tax"], 0)
        self.assertEqual(row["government_balance"], 0)
        self.assertAlmostEqual(
            row["tax"] + row["public_data_revenue"] + row["public_rent"] + row["data_tax"],
            row["subsidy"],
        )
        self.assertAlmostEqual(row["household_profit"] + row["entry_cost"], row["gross_profit"])
        self.assertAlmostEqual(
            row["raw_data_revenue"],
            row["household_data_income"] + row["public_data_revenue"] + row["data_tax"],
        )
        comparison = result["comparison"]
        self.assertAlmostEqual(comparison["vs_baseline"]["delta_W"], 0.03177609200077)
        self.assertAlmostEqual(comparison["vs_neutral"]["delta_W"], -0.06410497653188)
        self.assertIs(comparison["vs_baseline"]["joint"], True)
        self.assertIs(comparison["vs_neutral"]["joint"], False)
        self.assertEqual(mix.solve_planner(self.m), mix.solve_planner(self.m.neutral()))
        self.assertNotAlmostEqual(result["planner"]["d"], dc.solve(self.m.base, "planner")["d"])

    def test_innovation_subsidy_goes_to_permit_holders_if_already_capped(self):
        for share in (0, 0.5, 1):
            m = mix.Mix(
                dc.Parameters(),
                mix.Subsidies(innovation_compute=0.25),
                innovation_capacity=0.5,
                public_rent_share=share,
            )
            policy_row = mix.solve_market(m)
            control = mix.solve_market(m.baseline())
            for key in (*dc.QUANTITIES, *dc.PRICES):
                self.assertEqual(control[key], policy_row[key])
            self.assertAlmostEqual(
                policy_row["capacity_rent"] - control["capacity_rent"], policy_row["subsidy"]
            )
            self.assertAlmostEqual(
                policy_row["tax"] - control["tax"], (1 - share) * policy_row["subsidy"]
            )

    def test_public_ownership_of_permits_only_redirects_the_rent(self):
        private, public = (mix.solve_market(replace(self.m, public_rent_share=x)) for x in (0, 1))
        for key in (*dc.QUANTITIES, *dc.PRICES, "permit_price", "capacity_rent", "subsidy"):
            self.assertEqual(private[key], public[key])
        self.assertGreater(public["public_rent"], 0)
        self.assertEqual(private["household_rent"], public["public_rent"])
        self.assertEqual(private["public_rent"], public["household_rent"])
        self.assertAlmostEqual(private["tax"] - public["tax"], public["capacity_rent"])

    def test_tax_and_property_rights_have_separate_ledgers(self):
        a = replace(self.m, data_income_tax=0.25, household_data_share=0.8)
        b = replace(self.m, data_income_tax=0, household_data_share=0.6)
        x, y = mix.solve_market(a), mix.solve_market(b)
        self.assertGreater(x["data_tax"], y["data_tax"])
        self.assertLess(x["public_data_revenue"], y["public_data_revenue"])
        for name in (*dc.QUANTITIES, "household_data_income", "tax"):
            self.assertAlmostEqual(x[name], y[name], delta=1e-12)
        self.assertLess(x["d"], mix.solve_market(replace(a, data_income_tax=0))["d"])

    def test_cap_edges_and_shadow_value(self):
        free = replace(self.m, innovation_capacity=None)
        for solve, verify, price in (
            (mix.solve_market, mix.verify, "permit_price"),
            (mix.solve_planner, mix.verify_planner, "shadow_value"),
        ):
            q = solve(free)
            self.assertEqual(q["capacity_branch"], "unlimited")
            cap = q["K_c2"]
            for factor, branch in ((1 - 1e-11, "binding"), (1, "threshold"), (1 + 1e-11, "slack")):
                scenario = replace(free, innovation_capacity=cap * factor)
                row = solve(scenario)
                self.assertEqual(row["capacity_branch"], branch)
                self.assertEqual(row["capacity_binding"], factor <= 1)
                self.assertEqual(row[price] > 0, factor < 1)
                self.assertTrue(verify(scenario, row)["near_switch"])
                self.assertFalse(
                    verify(scenario, {**row, "capacity_binding": not row["capacity_binding"]})[
                        "valid"
                    ]
                )
                self.assertFalse(
                    verify(scenario, {**row, price: 0 if factor < 1 else 1e-18})["valid"]
                )
            self.assertFalse(
                verify(
                    replace(free, innovation_capacity=math.nextafter(cap, 0)),
                    {**q, "capacity_branch": "slack", "capacity_slack": 0},
                )["valid"]
            )
        hi, lo = (
            mix.solve_planner(replace(self.m, innovation_capacity=0.9 + x))["W"]
            for x in (1e-6, -1e-6)
        )
        self.assertAlmostEqual(
            (hi - lo) / 2e-6, mix.solve_planner(self.m)["shadow_value"], delta=1e-8
        )

    def test_verify_every_coordinate_without_solving(self):
        result = mix.solve(self.m)
        with patch.object(
            mix, "_allocation", side_effect=AssertionError("No solving in verification")
        ):
            for name, check in (("candidate", mix.verify), ("planner", mix.verify_planner)):
                row = result[name]
                self.assertTrue(check(self.m, decode_json(json.dumps(row).encode()))["valid"])
                for key, value in row.items():
                    if key == "residual":
                        continue
                    with self.subTest(name=name, key=key):
                        if key == "capacity_branch":
                            changed = "slack"
                        elif key == "capacity_binding":
                            changed = 1
                        else:
                            changed = value * 1.01 if value else 0.01
                        self.assertFalse(
                            check(self.m, {**row, key: changed, "residual": 0})["valid"]
                        )

    def test_tiny_transfers_and_no_underflow(self):
        for m, key in (
            (
                mix.Mix(dc.Parameters(), mix.Subsidies(innovation_compute="1e-70")),
                "innovation_subsidy",
            ),
            (mix.Mix(dc.Parameters(), mix.Subsidies(data_purchase="1e-70")), "data_subsidy"),
            (mix.Mix(dc.Parameters(), data_income_tax="1e-70"), "data_tax"),
            (
                mix.Mix(dc.Parameters(), innovation_capacity=1e-50, public_rent_share="1e-70"),
                "public_rent",
            ),
        ):
            row = mix.solve_market(m)
            self.assertGreater(row[key], 0)
            self.assertLess(abs(row["tax"]), 1e-65)
            for item in (key, "tax"):
                self.assertFalse(mix.verify(m, {**row, item: 0})["valid"])
        with self.assertRaises(SpecError):
            mix.solve_market(mix.Mix(dc.Parameters(), mix.Subsidies(production_compute="1e-312")))

    def test_bad_fields_and_precision(self):
        for patch_input, path in (
            ({"kind": "wrong"}, "model.kind"),
            ({"innovation_capacity": 0}, "model.innovation_capacity"),
            ({"subsidies": {"data_purchase": True}}, "model.subsidies.data_purchase"),
            ({"subsidies": {"innovation_compute": 1}}, "model.subsidies.innovation_compute"),
            ({"subsidies": {"resale": 0.5}}, "model.subsidies.resale"),
            ({"household_data_share": 0}, "model.household_data_share"),
            ({"household_data_share": "1.0000000000000000000001"}, "model.household_data_share"),
            ({"household_data_share": "0.9999999999999999999999"}, "model.household_data_share"),
            ({"data_income_tax": -1e-18}, "model.data_income_tax"),
            ({"public_rent_share": 1.01}, "model.public_rent_share"),
            (
                {"base": {"kind": dc.KIND, "parameters": {"theta": 2}}},
                "model.base.parameters.theta",
            ),
        ):
            with self.subTest(change=patch_input), self.assertRaises(SpecError) as err:
                mix.parse({**self.raw, **patch_input})
            self.assertEqual(err.exception.path, path)
        self.assertEqual(mix.parse(self.m.to_dict()), self.m)
        self.assertEqual(
            mix.compile_problem(self.m)["references"]["baseline"], self.m.baseline().to_dict()
        )

    def test_tool_roundtrip(self):
        model = self.raw
        run = call_tool("export_experiment", {"model": model})
        self.assertEqual(replay(decode_json(json.dumps(run).encode()))["status"], "reproduced")
        for key, tool in (
            ("candidate", "verify_instruments"),
            ("planner", "verify_constrained_planner"),
        ):
            candidate = run["result"]["solution"][key]
            self.assertTrue(call_tool(tool, {"model": model, "candidate": candidate})["valid"])
            self.assertFalse(
                call_tool(tool, {"model": model, "candidate": {**candidate, "d": 1}})["valid"]
            )
        run["result"]["solution"]["candidate"]["public_rent"] = 0
        with self.assertRaises(SpecError):
            replay(run)
