"""Closed-box coverage, independently bounded logs and economic counterchecks."""

import json
import random
import unittest
from copy import deepcopy
from decimal import ROUND_CEILING, Decimal, localcontext
from fractions import Fraction
from itertools import combinations, product
from math import prod
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, replay
from econspec import enclosures as enc
from econspec.controls.policy_audit import reference
from econspec.jsonio import MAX_INPUT, decode_json, encode_json

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "policy_box.json"


def example(*indices):
    spec = decode_json(EXAMPLE.read_bytes())
    if indices:
        spec["boxes"] = [spec["boxes"][i] for i in indices]
    return spec


def exact_log(x):
    # log x = 2 atanh((x-1)/(x+1)). Bound the omitted terms by a geometric series.
    z = (x - 1) / (x + 1)
    term, partial = z, Fraction(0)
    for n in range(400):
        partial += 2 * term / (2 * n + 1)
        term *= z * z
        tail = 2 * abs(term) / ((2 * n + 3) * (1 - z * z))
        if tail < Fraction(1, 10**80):
            return partial - tail, partial + tail
    raise AssertionError("Series bound failed to converge.")


class ArithmeticTests(unittest.TestCase):
    def test_enclose_exact_fraction_endpoints_in_all_quadrants(self):
        rng = random.Random(157)
        for _ in range(150):
            a, b = sorted(
                Fraction(rng.randrange(-100, 101), rng.randrange(1, 100)) for _ in range(2)
            )
            c, d = sorted(
                Fraction(rng.randrange(-100, 101), rng.randrange(1, 100)) for _ in range(2)
            )
            x = enc._I(enc._I.exact(a).lo, enc._I.exact(b).hi)
            y = enc._I(enc._I.exact(c).lo, enc._I.exact(d).hi)
            for l, r in product((a, b), (c, d)):
                checks = [(x + y, l + r), (x - y, l - r), (x * y, l * r), (abs(x), abs(l))]
                if c * d > 0:
                    checks.append((x / y, l / r))
                for interval, exact in checks:
                    self.assertLessEqual(Fraction(interval.lo), exact)
                    self.assertGreaterEqual(Fraction(interval.hi), exact)
        with self.assertRaises(ArithmeticError):
            enc.ONE / enc._I(Decimal(-1), Decimal(1))

    def test_logs_and_secants_against_rational_series(self):
        for q in ("1/8", "2/3", "1", "1.125", "7/4", "8", "1e-27", "-1e-27"):
            x = Fraction(q)
            if abs(x) < Fraction(1, 100):
                x += 1
            lo, hi = exact_log(x)
            log = enc._I.exact(x).ln()
            self.assertLessEqual(Fraction(log.lo), lo)
            self.assertGreaterEqual(Fraction(log.hi), hi)
            slope = enc._secant(enc._I.exact(x - 1))
            if x == 1:
                self.assertEqual(slope, enc.ONE)
            else:
                lower, upper = sorted((lo / (x - 1), hi / (x - 1)))
                self.assertLessEqual(Fraction(slope.lo), lower)
                self.assertGreaterEqual(Fraction(slope.hi), upper)
        with self.assertRaises(ArithmeticError):
            enc.ZERO.ln()

    def test_decimal_context_and_proposal_independence(self):
        spec = example(0, 1, 2)
        result = enc.run(spec)
        with localcontext() as ctx:
            ctx.prec, ctx.Emin, ctx.Emax = 1, -3, 3
            ctx.rounding = ROUND_CEILING
            ctx.capitals = 0
            for signal in ctx.traps:
                ctx.traps[signal] = True
            self.assertEqual(enc.run(spec), result)
            with patch.object(enc, "_propose", side_effect=AssertionError):
                self.assertTrue(enc.verify(spec, result)["valid"])


class EnclosureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = example()
        cls.result = enc.run(cls.spec)
        cls.groups = {r["id"]: r for r in cls.result["regions"]}

    def test_uniform_claims_and_two_different_sharing_concepts(self):
        self.assertEqual(self.result["scope"], "continuous_box")
        self.assertEqual(self.result["status"], "complete")
        self.assertFalse(self.result["method"]["lean_checked"])
        self.assertEqual(self.result["counts"]["undetermined"], 0)
        for name, quantity, closer in (
            ("baseline", False, False),
            ("less_data", False, True),
            ("more_data", True, True),
            ("v11_rectangle", True, True),
        ):
            group = self.groups[name]
            self.assertIs(group["joint"], closer)
            self.assertEqual(group["certified_fraction"], "1")
            self.assertGreater(Decimal(group["bounds"]["delta_W"][0]), enc.SIGN_TOL)
            for key, positive in (("delta_d", quantity), ("gap_gain", closer)):
                lo, hi = map(Decimal, group["bounds"][key])
                self.assertTrue(lo > enc.SIGN_TOL if positive else hi < -enc.SIGN_TOL)
        rect = self.groups["v11_rectangle"]
        self.assertEqual(rect["box"], {"eta1": ["1/10", "1/5"], "eta2": ["3/5", "19/20"]})
        self.assertGreater(rect["counts"]["leaves"], 1)
        self.assertGreater(Decimal(rect["bounds"]["delta_W"][0]), Decimal("1e-6"))
        self.assertGreater(Decimal(rect["bounds"]["gap_gain"][0]), Decimal("1.9e-5"))
        higher = enc.run({**example(2), "sharing": "higher_quantity"})["regions"][0]
        self.assertFalse(higher["joint"])
        self.assertEqual(higher["bounds"]["sharing_gain"], higher["bounds"]["delta_d"])
        self.assertEqual(higher["signs"]["gap_gain"], "positive")

    def assert_partition(self, region):
        def box(raw):
            return {k: tuple(map(Fraction, v)) for k, v in raw.items()}

        outer = box(region["box"])
        leaves = [box(r["box"]) for r in region["leaves"]]
        covered = 0
        for leaf in leaves:
            self.assertEqual(set(leaf), set(outer))
            for k, (lo, hi) in leaf.items():
                self.assertTrue(outer[k][0] <= lo < hi <= outer[k][1])
            covered += prod(hi - lo for lo, hi in leaf.values())
        self.assertEqual(covered, prod(hi - lo for lo, hi in outer.values()))
        for a, b in combinations(leaves, 2):
            self.assertTrue(any(a[k][1] <= b[k][0] or b[k][1] <= a[k][0] for k in outer))

    def test_exact_cover_and_strict_root_brackets(self):
        for group in self.result["regions"]:
            self.assert_partition(group)
            for leaf in group["leaves"]:
                self.assertEqual(len(leaf["path"]), leaf["depth"])
                self.assertEqual(set(leaf["solutions"]), {"market", "planner", "policy"})
                for row in leaf["solutions"].values():
                    lo, hi = map(Decimal, row["r"])
                    self.assertTrue(0 < lo < hi < 1)
                    for lo, hi in row["s_at_r"]:
                        self.assertTrue(0 < Decimal(lo) < Decimal(hi) < 1)
                    x, y, z, w = map(Decimal, row["storage_signs"])
                    self.assertTrue(x > 0 > y and z > 0 > w)
                    left, right = map(Decimal, row["entry_signs"])
                    self.assertTrue(left < 0 < right)

    def assert_enclosed(self, interval, value):
        lo, hi = map(Decimal, interval)
        self.assertTrue(lo <= value <= hi, (lo, value, hi))

    def assert_reference(self, leaf, coordinates, parameters, rate):
        params = {**parameters, **coordinates}
        rate = params.pop("rate", rate)
        m = reference(params)
        z = reference(params, rate)
        plan = reference(params, planner=True)

        def parameter(name):
            q = Fraction(str(params[name]))
            return Decimal(q.numerator) / q.denominator

        with localcontext(prec=55):
            N = parameter("N")
            for name, row in (("market", m), ("policy", z), ("planner", plan)):
                evidence = leaf["solutions"][name]
                for key in ("L_s", "W", "kappa", "d", "K_c2"):
                    self.assert_enclosed(evidence[key], row[key])
                self.assert_enclosed(evidence["r"], row["delta_N"] / (row["delta_N"] + N))
            before, after = abs(m["d"] - plan["d"]), abs(z["d"] - plan["d"])
            for key, value in (
                ("delta_d", z["d"] - m["d"]),
                ("delta_W", z["W"] - m["W"]),
                ("market_gap", before),
                ("policy_gap", after),
                ("gap_gain", before - after),
            ):
                self.assert_enclosed(leaf["bounds"][key], value)
            sec = leaf["secant"]
            if sec["passes"]:
                cc = parameter("chi_c")
                b = 1 - 1 / parameter("gamma")
                dj = cc * (z["K_c2"] - m["K_c2"])
                self.assert_enclosed(sec["inc_j"], z["K_c2"] / m["K_c2"] - 1)
                self.assert_enclosed(sec["v"], (z["L_s"] - m["L_s"]) / dj)
                factor = (z["W"] - m["W"]) * b * m["c"] / (m["w"] * dj)
                self.assert_enclosed(sec["welfare_factor"], factor)

    def test_independent_newton_check_at_corners_and_interior(self):
        params = self.spec["base"]["parameters"]
        for group in self.result["regions"]:
            for leaf in (
                group["leaves"][:1] + group["leaves"][-1:]
                if len(group["leaves"]) > 1
                else group["leaves"]
            ):
                for pair in product(*leaf["box"].values()):
                    self.assert_reference(leaf, dict(zip(leaf["box"], pair)), params, "1/4")
                interior = {
                    k: str((2 * Fraction(lo) + 5 * Fraction(hi)) / 7)
                    for k, (lo, hi) in leaf["box"].items()
                }
                self.assert_reference(leaf, interior, params, "1/4")

    def test_rate_and_privacy_as_exact_axes(self):
        spec = example(1)
        spec["boxes"][0].update(rate=["6/25", "13/50"], phi=["9/100", "11/100"])
        result = enc.run(spec)
        self.assertTrue(enc.verify(spec, result)["valid"])
        region = result["regions"][0]
        self.assertTrue(region["joint"])
        self.assert_partition(region)
        for leaf in region["leaves"]:
            for pair in product(*leaf["box"].values()):
                self.assert_reference(
                    leaf, dict(zip(leaf["box"], pair)), spec["base"]["parameters"], "1/4"
                )

    def test_nonunit_initial_stock_and_zero_privacy(self):
        spec = example(0)
        spec["sharing"] = "higher_quantity"
        parameters = spec["base"]["parameters"]
        parameters.update(gamma="17/5", N="7/3", chi_s="3/8", chi_c="1/6", theta="4/7", phi=0)
        result = enc.run(spec)
        self.assertTrue(enc.verify(spec, result)["valid"])
        region = result["regions"][0]
        self.assertFalse(region["joint"])
        for leaf in region["leaves"]:
            for pair in product(*leaf["box"].values()):
                self.assert_reference(leaf, dict(zip(leaf["box"], pair)), parameters, "1/4")

    def test_zero_endpoint_blocks_a_uniform_strict_conclusion(self):
        spec = example(1)
        spec["boxes"][0]["rate"] = [0, "1/4"]
        spec["max_leaves"] = 16
        result = enc.run(spec)
        region = result["regions"][0]
        self.assert_partition(region)
        self.assertIsNone(region["joint"])
        self.assertGreater(region["counts"]["joint_improvement"], 0)
        for leaf in region["leaves"]:
            if leaf["box"]["rate"][0] == "0":
                self.assertIsNone(leaf["joint"])
                self.assert_enclosed(leaf["bounds"]["delta_W"], 0)
                self.assert_enclosed(leaf["bounds"]["gap_gain"], 0)

    def test_budget_retains_unresolved_portions_and_rational_faces(self):
        raw = {**example(3), "max_depth": 0}
        result = enc.run(raw)
        self.assertEqual(result["status"], "partial")
        leaf = result["regions"][0]["leaves"][0]
        self.assertEqual(leaf["limit"], "max_depth")
        self.assertIsNone(leaf["joint"])
        self.assertFalse(enc.verify(raw, result)["valid"])
        spec = {
            **example(0),
            "rate": 0.28,
            "max_leaves": 8,
            "boxes": [{"id": "mixed", "eta1": ["1/6", "1/3"], "eta2": ["3/4", "5/6"]}],
        }
        region = enc.run(spec)["regions"][0]
        self.assert_partition(region)
        self.assertEqual(region["status"], "mixed")
        self.assertEqual(region["counts"]["leaves"], 8)
        self.assertGreater(region["counts"]["undetermined"], 0)
        self.assertTrue(0 < Fraction(region["certified_fraction"]) < 1)
        for r in region["leaves"]:
            if r["joint"] is None:
                self.assertEqual(r["limit"], "max_leaves")
        self.assertTrue(
            any("11/48" in r["box"]["eta1"] or "5/24" in r["box"]["eta1"] for r in region["leaves"])
        )

    def test_zero_tiny_and_unresolved_inputs(self):
        raw = example(0)
        for rate, reason, sign in (
            (0, "zero_policy", "zero"),
            ("1e-20", "below_sign_tolerance", "negative"),
        ):
            result = enc.run({**raw, "rate": rate})
            leaf = result["regions"][0]["leaves"][0]
            self.assertIsNone(leaf["joint"])
            self.assertEqual(leaf["reason"], reason)
            self.assertEqual(leaf["signs"]["delta_d"], sign)
            self.assertEqual(result["counts"]["leaves"], 1)
        precise = {**raw, "rate": "0." + "9" * 60, "max_depth": 0}
        self.assertIsNone(enc.run(precise)["regions"][0]["bounds"])
        wrong = [
            (Decimal(".1"), Decimal(".98"), Decimal(".99")),
            (Decimal(".2"), Decimal(".98"), Decimal(".99")),
        ]
        with patch.object(enc, "_propose", return_value=wrong):
            leaf = enc.run({**raw, "max_depth": 0})["regions"][0]["leaves"][0]
            self.assertEqual(leaf["reason"], "storage_sign")
            self.assertIsNone(leaf["bounds"])
            self.assertIsNone(leaf["joint"])

    def test_bad_certificates_even_if_the_summary_is_unchanged(self):
        raw = example(0)
        result = enc.run(raw)
        for key, value in (
            ("joint", 0),
            ("status", "joint_improvement"),
            ("depth", 1),
            ("path", "1"),
            ("bounds", {}),
            ("secant", {}),
            ("box", {}),
        ):
            edited = deepcopy(result)
            edited["regions"][0]["leaves"][0][key] = value
            self.assertFalse(enc.verify(raw, edited)["valid"], key)
        for key, value in (
            ("r", ["0.1", "0.2"]),
            ("entry_signs", ["-1", "1"]),
            ("storage_signs", ["1", "-1", "1", "-1"]),
            ("W", ["0", "1"]),
            ("s_at_r", [[".9", ".99"], [".9", ".99"]]),
            ("r", ["NaN", "1"]),
        ):
            edited = deepcopy(result)
            edited["regions"][0]["leaves"][0]["solutions"]["policy"][key] = value
            self.assertFalse(enc.verify(raw, edited)["valid"], key)
        for tamper in ("remove", "duplicate", "prefix"):
            edited = deepcopy(self.result)
            rows = edited["regions"][-1]["leaves"]
            if tamper == "remove":
                rows.pop()
            elif tamper == "duplicate":
                rows[0] = rows[-1]
            else:
                rows[0]["path"] = ""
            self.assertEqual(enc.verify(self.spec, edited)["reason"], "coverage")

    def test_api_verify_and_replay(self):
        raw = example(0, 1, 2)
        record = call_tool("export_box", raw)
        self.assertEqual(record["result"], call_tool("certify_box", raw))
        self.assertEqual(replay(json.loads(json.dumps(record)))["status"], "reproduced")
        with patch.object(enc, "_propose", side_effect=AssertionError):
            checked = call_tool("verify_box", {"spec": self.spec, "certificate": self.result})
        self.assertEqual(checked, {"valid": True, "leaves": self.result["counts"]["leaves"]})
        self.assertLess(len(encode_json(self.result, pretty=True).encode()), MAX_INPUT)
        record["result"]["regions"][0]["leaves"][0]["solutions"]["market"]["W"][0] = "0"
        with self.assertRaises(SpecError):
            replay(record)

    def test_input_guardrails(self):
        raw = example(0)
        for override in (
            {"sharing": "none"},
            {"boxes": []},
            {"rate": 1},
            {"rate": True},
            {"rate": -1},
            {"rate": "1.0000000000000000000001"},
            {"max_leaves": 0},
            {"max_depth": True},
            {"max_depth": enc.MAX_DEPTH + 1},
            {"max_leaves": enc.MAX_LEAVES + 1},
            {"boxes": raw["boxes"] * 2},
            {"unsupported": 1},
        ):
            with self.assertRaises(SpecError):
                enc.run({**raw, **override})
        for change in (
            {"eta1": [0, 0.1]},
            {"eta2": [0.8, 1]},
            {"rate": [0.2, 0.2]},
            {"eta1": [0.3, 0.2]},
            {"eta1": [True, 1]},
            {"phi": [-1, 1]},
            {"phi": [0]},
            {"N": [1, 2]},
        ):
            with self.assertRaises(SpecError):
                enc.run({**raw, "boxes": [{**raw["boxes"][0], **change}]})
        for key, value in (("gamma", 1), ("N", 0), ("phi", -1), ("theta", 2), ("chi_c", "1e-999")):
            malformed = deepcopy(raw)
            malformed["base"]["parameters"][key] = value
            with self.assertRaises(SpecError):
                enc.run(malformed)
        with patch.object(enc, "MAX_INPUT", 256), self.assertRaises(SpecError) as err:
            enc.run(raw)
        self.assertEqual(err.exception.code, "record_too_large")


if __name__ == "__main__":
    unittest.main()
