"""Check trade against the household and firm problems, including corner solutions."""

import math
import unittest
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError
from econspec import heckscher as ho
from econspec.jsonio import decode_json, encode_json


def example():
    return decode_json(
        (Path(__file__).resolve().parents[1] / "examples/factor_trade.json").read_bytes()
    )


def symmetric(k):
    raw = example()
    raw["goods"][0].update(capital_share="3/4", demand_share="1/2", productivity=1)
    raw["goods"][1].update(capital_share="1/4", demand_share="1/2")
    raw["countries"][0].update(capital=k, labor=1)
    raw["countries"][1].update(capital=1, labor=k)
    return ho.parse(raw)


class FactorTradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = ho.parse(example())
        cls.result = ho.solve(cls.model)

    def test_compiled_system_and_json_round_trip(self):
        compiled = ho.compile_problem(self.model)
        self.assertEqual(ho.parse(compiled["model"]), self.model)
        self.assertEqual(compiled["diagnostics"]["unknowns"], 38)
        self.assertEqual(compiled["diagnostics"]["active_equations"], 38)
        self.assertEqual(compiled["diagnostics"]["dropped_market"], "cloth")
        equations = compiled["equations"]
        ids = {e["id"] for e in equations}
        self.assertEqual(len(ids), len(equations))
        self.assertEqual(ids, self.result["checks"]["residuals"].keys())
        for e in equations:
            self.assertTrue(e["expression"])
            self.assertTrue(e["source"])
            self.assertTrue(e["variables"])
            self.assertTrue(set(e["variables"]) <= compiled["variables"].keys())
            self.assertIsInstance(e["used_for_closure"], bool)
        record = {"compiled": compiled, "solution": self.result}
        decoded = decode_json(encode_json(record, pretty=True).encode())
        restored = ho.parse(decoded["compiled"]["model"])
        self.assertEqual(ho.solve(restored), self.result)
        self.assertTrue(ho.verify(restored, decoded["solution"]["candidate"])["valid"])

    def test_prices_autarky_trade_and_real_consumption(self):
        result = self.result
        self.assertTrue(result["checks"]["valid"])
        self.assertTrue(result["autarky"]["checks"]["valid"])
        self.assertTrue(result["proposition"]["holds"])
        self.assertTrue(result["proposition"]["factor_price_equalization"])
        self.assertEqual(result["proposition"]["predicted_exporter"], "North")
        candidate = result["candidate"]
        p = candidate["prices"]["machines"]
        self.assertAlmostEqual(p, (12 / 13 * 200 / 250) ** 0.4 / 1.3)
        rows = candidate["countries"]
        self.assertEqual(rows["North"]["wage"], rows["South"]["wage"])
        self.assertEqual(rows["North"]["rental"], rows["South"]["rental"])
        for country, gain, sign in (("North", 2.787019, 1), ("South", 5.691060, -1)):
            before = result["autarky"]["candidate"]["countries"][country]
            after = rows[country]
            self.assertGreater(sign * (p - before["prices"]["machines"]), 0)
            self.assertTrue(all(z["net_exports"] == 0 for z in before["goods"].values()))
            self.assertAlmostEqual(after["goods"]["machines"]["net_exports"], sign * 104.157090920)
            self.assertAlmostEqual(after["goods"]["cloth"]["net_exports"], -sign * 70.970300099)
            self.assertAlmostEqual(after["goods"]["cloth"]["consumption"], after["income"] * 0.55)
            self.assertAlmostEqual(
                after["goods"]["machines"]["consumption"] * p, after["income"] * 0.45
            )
            self.assertAlmostEqual(after["real_income"], after["income"] / after["price_index"])
            self.assertAlmostEqual(after["W"], math.log(after["real_income"]))
            effect = result["comparison"]["countries"][country]
            self.assertAlmostEqual(effect["delta_W"], after["W"] - before["W"])
            self.assertAlmostEqual(effect["real_gain_percent"], gain, places=5)
        # The southern country buys more consumption despite falling nominal income.
        self.assertLess(
            rows["South"]["income"], result["autarky"]["candidate"]["countries"]["South"]["income"]
        )

    def test_counterfactuals_resolve_the_entire_economy(self):
        cases = self.result["counterfactuals"]
        for case in cases.values():
            raw = example()
            for g in raw["goods"]:
                g["capital_share"] = case["capital_share"][g["id"]]
            for c in raw["countries"]:
                c["capital"] = case["capital"][c["id"]]
            self.assertEqual(sum(map(Fraction, case["capital"].values())), 250)
            self.assertTrue(ho.verify(ho.parse(raw), case["candidate"])["valid"])
            self.assertTrue(case["checks"]["valid"])
        intensity = cases["reverse_intensity"]["proposition"]
        self.assertEqual(intensity["capital_intensive_good"], "cloth")
        self.assertEqual(intensity["observed_exporter"], "North")
        abundance = cases["reverse_abundance"]
        self.assertEqual(abundance["proposition"]["observed_exporter"], "South")
        self.assertEqual(
            abundance["solver"]["production"], {"North": "specialized", "South": "diversified"}
        )
        self.assertFalse(abundance["proposition"]["factor_price_equalization"])
        equal = cases["equal_abundance"]
        self.assertIsNone(equal["proposition"]["holds"])
        self.assertEqual(equal["proposition"]["status"], "equal_abundance")
        for c in equal["candidate"]["countries"].values():
            self.assertTrue(all(g["net_exports"] == 0 for g in c["goods"].values()))

    def test_diversification_boundary_and_complete_specialization(self):
        for k, branch in [
            ("2.99999999999999999", "diversified"),
            (3, "boundary"),
            ("3.00000000000000001", "specialized"),
            (4, "specialized"),
        ]:
            with self.subTest(k=k):
                m = symmetric(k)
                result = ho.solve(m)
                self.assertTrue(result["checks"]["valid"])
                self.assertTrue(result["proposition"]["holds"])
                self.assertEqual(
                    result["proposition"]["factor_price_equalization"], branch != "specialized"
                )
                self.assertEqual(set(result["solver"]["production"].values()), {branch})
                candidate = result["candidate"]
                self.assertEqual(candidate["prices"], {"machines": 1.0, "cloth": 1.0})
                for cid, inactive in (("North", "cloth"), ("South", "machines")):
                    z = candidate["countries"][cid]["goods"][inactive]
                    self.assertEqual(z["output"] > 0, branch == "diversified")
                    if k == 4:
                        self.assertAlmostEqual(z["unit_cost"], math.sqrt(4 / 3))
                    if branch != "diversified":
                        self.assertEqual((z["labor"], z["capital"]), (0, 0))
                        self.assertEqual(z["net_exports"], -z["consumption"])

    def test_equal_intensity_allows_multiple_trade_patterns(self):
        m = symmetric(2)
        m = replace(m, goods=tuple(replace(g, capital_share=Fraction(1, 2)) for g in m.goods))
        result = ho.solve(m)
        self.assertEqual(result["solver"]["trade_pattern"], "indeterminate")
        self.assertEqual(result["solver"]["selection"], "no_trade")
        self.assertEqual(result["proposition"]["status"], "equal_intensity")
        self.assertIsNone(result["proposition"]["holds"])
        alternative = deepcopy(result["candidate"])
        # With identical intensities either country can reallocate all inputs
        # to one good. Symmetry lets the two countries exchange the surpluses.
        for cid, id_good in (("North", "machines"), ("South", "cloth")):
            self.assertEqual(result["comparison"]["countries"][cid]["delta_W"], 0)
            for name, z in alternative["countries"][cid]["goods"].items():
                self.assertEqual(z["net_exports"], 0)
                for k in ("capital", "labor", "output"):
                    z[k] *= 2 if name == id_good else 0
                z["net_exports"] = z["output"] - z["consumption"]
        self.assertTrue(ho.verify(m, alternative)["valid"])

    def test_numeraire_permutation_and_scale(self):
        x = self.model
        reordered = replace(x, countries=x.countries[::-1], goods=x.goods[::-1])
        original = self.result["candidate"]
        self.assertEqual(ho.solve(reordered)["candidate"], original)
        changed = ho.solve(replace(x, numeraire="machines"))
        scaled = ho.solve(
            replace(
                x,
                countries=tuple(
                    replace(c, labor=7 * c.labor, capital=7 * c.capital) for c in x.countries
                ),
            )
        )
        for cid, z in original["countries"].items():
            other = changed["candidate"]["countries"][cid]
            self.assertAlmostEqual(z["wage"] / original["prices"]["machines"], other["wage"])
            self.assertEqual(z["real_income"], other["real_income"])
            for gid, g in z["goods"].items():
                for k in ("labor", "capital", "output", "consumption", "net_exports"):
                    self.assertEqual(g[k], other["goods"][gid][k])
                    self.assertAlmostEqual(
                        7 * g[k], scaled["candidate"]["countries"][cid]["goods"][gid][k]
                    )
        self.assertEqual(changed["comparison"], self.result["comparison"])

    def test_verification_rejects_false_accounts_without_solving(self):
        corner = symmetric(4)
        complete = ho.solve(corner)["candidate"]
        with patch.object(ho, "_world_ratio", side_effect=AssertionError("No root solve")):
            self.assertTrue(ho.verify(self.model, self.result["candidate"])["valid"])
            for key in self.result["candidate"]["prices"]:
                candidate = deepcopy(self.result["candidate"])
                candidate["prices"][key] *= 1.01
                self.assertFalse(ho.verify(self.model, candidate)["valid"])
            for cid, z in self.result["candidate"]["countries"].items():
                for key in z.keys() - {"goods"}:
                    candidate = deepcopy(self.result["candidate"])
                    candidate["countries"][cid][key] *= 1.01
                    self.assertFalse(ho.verify(self.model, candidate)["valid"], key)
                for gid, g in z["goods"].items():
                    for key in g:
                        candidate = deepcopy(self.result["candidate"])
                        candidate["countries"][cid]["goods"][gid][key] *= 1.01
                        self.assertFalse(ho.verify(self.model, candidate)["valid"], key)
            complete["countries"]["North"]["goods"]["cloth"]["unit_cost"] = 0.75
            report = ho.verify(corner, complete)
            self.assertFalse(report["valid"])
            self.assertGreater(report["residuals"]["no_entry.North.cloth"], 0)

    def test_model_and_candidate_domains(self):
        for group, key, value in [
            ("goods", "demand_share", 0.15),
            ("goods", "capital_share", 1),
            ("goods", "productivity", 0),
            ("goods", "id", "cloth"),
            ("countries", "id", "South"),
            ("countries", "labor", -5),
            ("countries", "capital", True),
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(SpecError):
                raw = example()
                raw[group][0][key] = value
                ho.parse(raw)
        for key, value in [("goods", []), ("numeraire", "cash"), ("source", 42), ("tax", 0.1)]:
            with self.subTest(key=key), self.assertRaises(SpecError):
                ho.parse({**example(), key: value})
        for key, value in [
            ("output", -1),
            ("consumption", 0),
            ("net_exports", float("nan")),
            ("quantity", 0),
        ]:
            with self.subTest(key=key), self.assertRaises(SpecError):
                bad = deepcopy(self.result["candidate"])
                bad["countries"]["South"]["goods"]["cloth"][key] = value
                ho.verify(self.model, bad)
