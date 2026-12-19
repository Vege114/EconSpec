"""Production networks, circular demand, arbitrary units and direct verification."""

import json
import math
import unittest
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, network
from econspec.jsonio import decode_json, encode_json


def example():
    path = Path(__file__).resolve().parents[1] / "examples" / "production_network.json"
    return decode_json(path.read_bytes())


def single_sector():
    return {
        "kind": network.KIND,
        "factors": ["work"],
        "goods": ["good"],
        "numeraire": "good",
        "markets": ["good", "work"],
        "resources": {"work": 1},
        "households": [{"id": "h", "shares": {"good": 1}, "endowment": {"work": 1}}],
        "firms": [
            {
                "id": "f",
                "output": "good",
                "productivity": 2,
                "inputs": {"work": "1/2"},
                "owners": {"h": 1},
            }
        ],
    }


def changed_leaf(obj):
    for key, value in obj.items():
        if isinstance(value, dict):
            for path, change in changed_leaf(value):
                yield f"{key}.{path}", {**obj, key: change}
        else:
            yield key, {**obj, key: value * 1.05 if value else 1e-15}


class NetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = network.parse(example())
        cls.r = network.solve(cls.m)
        cls.z = cls.r["candidate"]

    def assert_invalid(self, spec, code):
        with self.assertRaises(SpecError) as caught:
            network.parse(spec)
        self.assertEqual(caught.exception.code, code)
        self.assertTrue(caught.exception.path.startswith("model."))

    def test_two_sector_hand_calculation(self):
        self.assertEqual(self.r["status"], "verified")
        self.assertTrue(self.r["converged"])
        self.assertTrue(self.r["checks"]["valid"])
        self.assertLess(self.r["checks"]["residual"], 1e-14)
        self.assertEqual(self.r["sales_relative_to_first"], {"grain": "1", "tools": "1"})
        self.assertEqual(
            self.z,
            {
                "prices": {"labor": 2, "capital": 4, "grain": 1, "tools": 2},
                "incomes": {"workers": 6, "owners": 4},
                "allocations": {
                    "workers": {"grain": 4.5, "tools": 0.75},
                    "owners": {"grain": 1.5, "tools": 1.25},
                },
                "firms": {
                    "farm": {"inputs": {"labor": 2, "tools": 2}, "output": 8, "profit": 0},
                    "workshop": {"inputs": {"capital": 0.5, "grain": 2}, "output": 4, "profit": 4},
                },
            },
        )
        self.assertEqual(self.m.to_dict(), example())
        self.assertEqual(network.parse(self.m.to_dict()), self.m)

    def test_compiled_provenance_and_independent_rows(self):
        c = network.compile_problem(self.m)
        encode_json([c, self.r, network.MODEL_SCHEMA, network.CANDIDATE_SCHEMA])
        self.assertEqual(c["diagnostics"]["unknowns"], 18)
        self.assertEqual(c["diagnostics"]["structural_rank"], 18)
        rows = {eq["id"]: eq for eq in c["equations"]}
        self.assertEqual(set(rows), set(self.r["checks"]["residuals"]))
        self.assertEqual(len(rows), len(c["equations"]))
        self.assertEqual(
            {key for key, row in rows.items() if not row["used_for_closure"]},
            {"market.grain", "returns.farm", "returns.workshop", "budget.owners", "budget.workers"},
        )
        self.assertTrue(
            all(
                r["variables"]
                and set(r["variables"]) <= set(c["variables"])
                and r["source"]
                and r["expression"]
                for r in rows.values()
            )
        )
        self.assertEqual(
            c["parameter_sources"]["farm_A"], example()["parameters"]["farm_A"]["source"]
        )
        self.assertEqual(rows["market.grain"]["source"], example()["market_sources"]["grain"])
        self.assertEqual(
            rows["optimality.workshop.grain"]["source"], example()["firms"][1]["source"]
        )
        self.assertEqual(c["returns_to_scale"], {"farm": "constant", "workshop": "decreasing"})
        system = c["reduced_system"]
        self.assertEqual(system["income_coefficients"], [["1/2", "1/4"], ["0", "1/2"]])
        self.assertEqual(system["sales_feedback"], [["3/8", "5/8"], ["5/8", "3/8"]])
        self.assertEqual(system["log_price_matrix"], [["1", "-1/2"], ["-1/4", "1"]])
        for column in zip(*system["sales_feedback"]):
            self.assertEqual(sum(map(Fraction, column)), 1)

    def test_reorder_and_change_numeraire(self):
        spec = example()
        for key in ("factors", "goods", "firms", "markets", "households"):
            spec[key].reverse()
        self.assertEqual(network.solve(network.parse(spec))["candidate"], self.z)
        for k, scale in self.z["prices"].items():
            spec["numeraire"] = k
            current = network.solve(network.parse(spec))["candidate"]
            self.assertEqual(current["prices"][k], 1)
            for key in ("prices", "incomes"):
                self.assertEqual(current[key], {item: x / scale for item, x in self.z[key].items()})
            self.assertEqual(current["allocations"], self.z["allocations"])
            for firm, plan in self.z["firms"].items():
                self.assertEqual(current["firms"][firm], {**plan, "profit": plan["profit"] / scale})

    def test_productivity_shock_propagates_around_cycle(self):
        spec = example()
        spec["parameters"]["farm_A"]["value"] = 8
        r = network.solve(network.parse(spec))
        self.assertEqual(r["sales_relative_to_first"], self.r["sales_relative_to_first"])
        self.assertLess(r["checks"]["residual"], 1e-14)
        z = r["candidate"]
        self.assertAlmostEqual(z["prices"]["tools"] / 2, 2 ** (6 / 7))
        self.assertAlmostEqual(z["firms"]["farm"]["output"] / 8, 2 ** (8 / 7))
        self.assertAlmostEqual(z["firms"]["workshop"]["output"] / 4, 2 ** (2 / 7))
        self.assertFalse(network.verify(self.m, z)["valid"])

    def test_intermediate_only_product_and_hidden_excess_supply(self):
        spec = example()
        for h in spec["households"]:
            h["shares"] = {"grain": 1}
        m = network.parse(spec)
        r = network.solve(m)
        self.assertEqual(r["sales_relative_to_first"]["tools"], "1/2")
        z = r["candidate"]
        self.assertAlmostEqual(
            z["firms"]["workshop"]["output"], z["firms"]["farm"]["inputs"]["tools"]
        )
        self.assertEqual(z["allocations"]["workers"]["tools"], 0)
        z["allocations"]["workers"]["tools"] = 1e-30
        self.assertFalse(network.verify(m, z)["valid"])
        spec["firms"][0]["inputs"] = {"labor": 1}
        self.assert_invalid(spec, "inactive_good")

    def test_multiple_factors_and_input_marginal_products(self):
        spec = example()
        spec["factors"].append("land")
        spec["resources"]["land"] = 1
        spec["households"][0]["endowment"]["land"] = 1
        spec["goods"].append("wood")
        spec["markets"].extend(["wood", "land"])
        spec["firms"][0]["inputs"] = {"wood": "1/3", "tools": "1/3", "labor": "1/3"}
        spec["firms"].append(
            {
                "id": "mill",
                "output": "wood",
                "productivity": "4/3",
                "inputs": dict.fromkeys(["capital", "labor", "land", "grain"], "1/4"),
                "owners": {"owners": 1},
            }
        )
        m = network.parse(spec)
        r = network.solve(m)
        self.assertEqual(set(r["checks"]["markets"]), set(spec["markets"]))
        self.assertLess(r["checks"]["residual"], 1e-14)
        z = r["candidate"]
        p = z["prices"]
        for f in m.firms:
            plan = z["firms"][f.id]
            x = plan["inputs"]

            def output(bundle, firm=f):
                return float(firm.productivity) * math.prod(
                    bundle[g] ** float(a) for g, a in firm.inputs.items()
                )

            self.assertAlmostEqual(plan["output"], output(x))
            for g, a in f.inputs.items():
                self.assertAlmostEqual(p[f.output] * float(a) * output(x) / x[g], p[g])
                for scale in (0.99, 1.01):
                    changed = {**x, g: x[g] * scale}
                    profit = p[f.output] * output(changed) - sum(
                        p[k] * q for k, q in changed.items()
                    )
                    self.assertLess(profit, plan["profit"])

    def test_periodic_trade_and_disconnected_incomes(self):
        spec = example()
        spec["firms"][0]["inputs"] = {"labor": 1}
        spec["firms"][1]["inputs"] = {"capital": 1}
        h1, h2 = spec["households"]
        h1["shares"], h2["shares"] = {"tools": 1}, {"grain": 1}
        m = network.parse(spec)
        self.assertEqual(
            network.compile_problem(m)["reduced_system"]["sales_feedback"], [["0", "1"], ["1", "0"]]
        )
        self.assertEqual(network.solve(m)["candidate"]["incomes"], {"workers": 8, "owners": 8})
        h1["shares"], h2["shares"] = {"grain": 1}, {"tools": 1}
        self.assert_invalid(spec, "disconnected_network")
        h1["shares"] = {"grain": "1/2", "tools": "1/2"}
        self.assert_invalid(spec, "disconnected_network")

    def test_closed_crs_cycle_and_zero_wealth(self):
        spec = example()
        spec["goods"].extend(["a", "b"])
        spec["markets"].extend(["a", "b"])
        for name, other in (("a", "b"), ("b", "a")):
            spec["firms"].append(
                {
                    "id": "f" + name,
                    "output": name,
                    "productivity": 1,
                    "inputs": {other: 1},
                    "owners": {"workers": 1},
                }
            )
        self.assert_invalid(spec, "nonproductive_cycle")
        spec = example()
        spec["households"].append({"id": "third", "shares": {"tools": 1}, "endowment": {}})
        spec["firms"][0]["owners"] = {"third": 1}
        self.assert_invalid(spec, "zero_wealth")
        spec["firms"][1]["owners"] = {"third": 1}
        del spec["parameters"]["share"]
        self.assertGreater(network.solve(network.parse(spec))["candidate"]["incomes"]["third"], 0)

    def test_single_sector_and_almost_closed_self_use(self):
        spec = single_sector()
        r = network.solve(network.parse(spec))
        self.assertEqual(
            r["candidate"]["firms"]["f"], {"output": 2, "inputs": {"work": 1}, "profit": 1}
        )
        self.assertEqual(r["candidate"]["prices"], {"good": 1, "work": 1})
        f = spec["firms"][0]
        f["inputs"] = {"work": "1e-15", "good": "0.999999999999999"}
        f["productivity"] = 1
        r = network.solve(network.parse(spec))
        self.assertTrue(r["checks"]["valid"])
        self.assertAlmostEqual(r["candidate"]["firms"]["f"]["output"], math.exp(-1), places=14)
        f["productivity"] = 2
        with self.assertRaises(SpecError) as caught:
            network.solve(network.parse(spec))
        self.assertEqual(caught.exception.code, "numeric_range")

    def test_independent_verifier_checks_every_leaf_and_all_markets(self):
        with (
            patch.object(network, "_solve_linear", side_effect=AssertionError),
            patch.object(network, "_system", side_effect=AssertionError),
            patch.object(network, "_recover", side_effect=AssertionError),
        ):
            self.assertTrue(network.verify(self.m, self.z)["valid"])
            for path, changed in changed_leaf(self.z):
                with self.subTest(field=path):
                    self.assertFalse(network.verify(self.m, changed)["valid"])
        forged = deepcopy(self.z)
        forged["allocations"]["owners"] = {"grain": 1, "tools": 1.5}
        forged["allocations"]["workers"] = {"grain": 5, "tools": 0.5}
        audit = network.verify(self.m, forged)
        self.assertFalse(audit["valid"])
        self.assertFalse(any(audit["markets"].values()))
        self.assertFalse(any(audit["firms"].values()))
        for key, error in audit["households"].items():
            self.assertEqual(audit["residuals"][f"budget.{key}"], 0)
            self.assertGreater(error, 0)
        forged = deepcopy(self.z)
        forged["firms"]["farm"]["profit"] = 1e-30
        self.assertEqual(network.verify(self.m, forged)["residuals"]["returns.farm"], 1)
        forged = deepcopy(self.z)
        forged["firms"]["farm"]["output"] = 9
        self.assertNotEqual(network.verify(self.m, forged)["markets"]["grain"], 0)

    def test_typed_candidate_and_exact_parameter_records(self):
        raw = json.dumps(example()).replace('"1/2"', "0.5")
        m = network.parse(decode_json(raw.encode()))
        self.assertEqual(network.solve(m)["candidate"], self.z)
        self.assertEqual(network.parse(json.loads(encode_json(m.to_dict()))), m)
        for key, value in (
            ("prices", {"grain": 1}),
            ("firms", {}),
            ("checks", {}),
            ("prices", {**self.z["prices"], "capital": 0}),
            ("incomes", {"workers": 6, "owners": True}),
        ):
            with self.subTest(key=key), self.assertRaises(SpecError):
                network.verify(m, {**self.z, key: value})
        bad = deepcopy(self.z)
        bad["firms"]["farm"]["inputs"]["capital"] = 0
        with self.assertRaises(SpecError):
            network.verify(m, bad)

    def test_input_contract(self):
        for path, value, code in (
            (("unknown",), 1, "unexpected_field"),
            (("numeraire",), "money", "unknown_numeraire"),
            (("goods",), ["grain", "labor"], "duplicate_good"),
            (("markets",), ["tools", "labor", "capital"], "missing_market"),
            (("markets",), ["tools", "tools", "labor", "capital"], "invalid_market"),
            (("resources", "capital"), 2, "resource_mismatch"),
            (("market_sources", "tools"), "", "invalid_source"),
            (("parameters", "farm_A", "domain"), "strict", "unsupported_domain"),
            (("parameters", "share", "value"), 2, "out_of_domain"),
            (("parameters", "unused"), {"domain": "positive", "value": 1}, "unused_parameter"),
            (("households", 0, "endowment", "labor"), -1, "negative_quantity"),
            (("households", 0, "id"), "owners", "duplicate_id"),
            (("households", 0, "shares", "tools"), "1/3", "invalid_shares"),
            (("firms", 1, "output"), "grain", "invalid_output"),
            (("firms", 0, "productivity"), "$undefined", "unknown_parameter"),
            (("firms", 1, "productivity"), 0, "invalid_productivity"),
            (("firms", 1, "owners"), {"workers": "1/2"}, "ownership_sum"),
            (("firms", 0, "inputs"), {"labor": 1, "tools": "1/3"}, "invalid_returns"),
            (("firms", 0, "inputs"), {}, "invalid_returns"),
            (("firms", 0, "inputs"), {"labor": True}, "invalid_number"),
            (("firms", 0, "inputs"), {"tools": "1/2"}, "inactive_factor"),
            (("firms", 0, "inputs", "oil"), 1, "unexpected_field"),
        ):
            spec = example()
            target = spec
            for k in path[:-1]:
                target = target[k]
            target[path[-1]] = value
            with self.subTest(path=path, code=code):
                self.assert_invalid(spec, code)
