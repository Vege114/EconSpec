"""Independent controls for continuous enclosure claims.

Run `python3 -m tests.test_enclosure_controls` to check every corner and
midpoint of every sample leaf. The routine test suite uses a subset.
"""

import json
import unittest
from decimal import Decimal as D
from decimal import localcontext
from fractions import Fraction as F
from functools import lru_cache
from itertools import combinations, pairwise, product
from math import prod
from pathlib import Path

from econspec import enclosures as enc
from econspec.controls.policy_audit import DEFAULTS, reference
from econspec.controls.rational_enclosures import audit_leaf


def sample():
    return json.loads(
        (Path(__file__).resolve().parents[1] / "examples" / "policy_box.json").read_text(
            encoding="utf-8"
        )
    )


def _decimal(x):
    return D(x.numerator) / D(x.denominator)


def _domain(box):
    return {k: tuple(map(F, v)) for k, v in box.items()}


def _inside(test, pair, value, label):
    lo, hi = map(F, pair)
    test.assertLessEqual(lo, F(value), label)
    test.assertGreaterEqual(hi, F(value), label)


def check_cover(test, region):
    """Geometry only. No use of the engine's split routine, depth or path data."""
    base = _domain(region["box"])
    boxes = []

    def volume(box):
        return prod(hi - lo for lo, hi in box.values())

    for row in region["leaves"]:
        box = _domain(row["box"])
        test.assertEqual(set(box), set(base))
        for key, (lo, hi) in box.items():
            test.assertTrue(base[key][0] <= lo < hi <= base[key][1])
        boxes.append(box)
    for a, b in combinations(boxes, 2):
        test.assertTrue(any(a[k][1] <= b[k][0] or b[k][1] <= a[k][0] for k in base))
    test.assertEqual(sum(map(volume, boxes)), volume(base))
    certified = sum(
        volume(b) for b, row in zip(boxes, region["leaves"]) if row["joint"] is not None
    )
    test.assertEqual(F(region["certified_fraction"]), certified / volume(base))


@lru_cache(maxsize=2048)
def _solutions(primitives, rate):
    # Newton in storage and innovation labor. These controls do not use the
    # interval root brackets, scalar entry equation or log secant identities.
    p = dict(primitives)
    market = reference(p)
    return {
        "market": market,
        "policy": reference(p, rate) if rate else market,
        "planner": reference(p, planner=True),
    }


def check_point(test, certificate, leaf, point):
    p = {k: F(v) for k, v in certificate["base"]["parameters"].items()}
    p.update(point)
    rate = p.pop("rate", F(certificate["rate"]))
    solutions = _solutions(tuple(sorted(p.items())), rate)
    with localcontext(prec=60):
        for regime, row in solutions.items():
            proof = leaf["solutions"][regime]
            r = row["delta_N"] / (_decimal(p["N"]) + row["delta_N"])
            _inside(test, proof["r"], r, regime + ".r")
            for key in ("L_s", "kappa", "d", "K_c2", "W"):
                _inside(test, proof[key], row[key], regime + "." + key)
        m, y, opt = solutions["market"], solutions["policy"], solutions["planner"]
        dd = y["d"] - m["d"]
        dw = y["W"] - m["W"]
        before, after = abs(m["d"] - opt["d"]), abs(y["d"] - opt["d"])
        gain = before - after
        objective = dd if certificate["sharing"] == "higher_quantity" else gain
        for name, value in (
            ("delta_d", dd),
            ("delta_W", dw),
            ("gap_gain", gain),
            ("sharing_gain", objective),
            ("market_gap", before),
            ("policy_gap", after),
        ):
            _inside(test, leaf["bounds"][name], value, name)
        if leaf["joint"] is not None:
            sign = min(dw, objective)
            test.assertTrue(sign > D("1e-10") if leaf["joint"] else sign < D("-1e-10"))
        sec = leaf["secant"]
        if sec["passes"]:
            dj = (y["K_c2"] - m["K_c2"]) * _decimal(p["chi_c"])
            j = m["K_c2"] * _decimal(p["chi_c"])
            _inside(test, sec["inc_j"], dj / j, "relative input change")
            if dj:
                b = 1 - 1 / _decimal(p["gamma"])
                _inside(test, sec["v"], (y["L_s"] - m["L_s"]) / dj, "storage response")
                _inside(
                    test, sec["welfare_factor"], dw * b * m["c"] / (m["w"] * dj), "welfare factor"
                )


def check_leaves(test, spec, certificate, *, all_points):
    primitives = DEFAULTS | spec["base"]["parameters"]
    test.assertEqual(
        {k: F(v) for k, v in primitives.items()},
        {k: F(v) for k, v in certificate["base"]["parameters"].items()},
    )
    test.assertEqual(F(spec["rate"]), F(certificate["rate"]))
    test.assertEqual(spec.get("sharing", "closer_to_planner"), certificate["sharing"])
    count = 0
    for requested, region in zip(spec["boxes"], certificate["regions"], strict=True):
        test.assertEqual(requested["id"], region["id"])
        test.assertEqual(
            _domain({k: v for k, v in requested.items() if k != "id"}), _domain(region["box"])
        )
        check_cover(test, region)
        rows = region["leaves"]
        for i, leaf in enumerate(rows):
            audit_leaf(certificate, leaf)
            for name, pair in leaf["bounds"].items():
                for endpoint in pair:
                    _inside(test, region["bounds"][name], endpoint, name)
            if not all_points and i not in {0, len(rows) // 2, len(rows) - 1}:
                continue
            box = _domain(leaf["box"])
            points = list(product(*box.values()))
            points.append(tuple((a + b) / 2 for a, b in box.values()))
            for point in points:
                check_point(test, certificate, leaf, dict(zip(box, point)))
                count += 1
    return count


def rational_box(rate):
    return {
        "base": {
            "kind": "data_compute.xie_wei_li_2026",
            "parameters": {
                "N": "17/11",
                "theta": "2/3",
                "chi_s": "1/7",
                "chi_c": "2/9",
                "gamma": "13/5",
            },
        },
        "rate": 0,
        "boxes": [
            {
                "id": "ratios",
                "eta1": ["1/5", "7/34"],
                "eta2": ["3/4", "16/21"],
                "rate": rate,
                "phi": ["1/10", "11/109"],
            }
        ],
        "max_depth": 0,
    }


class EnclosureControls(unittest.TestCase):
    def test_interval_operators_enclose_exact_rationals(self):
        pairs = [
            ("-8", "-1.5"),
            ("-7", "0"),
            ("-2.3", "9"),
            ("0", "0"),
            ("0", "11"),
            ("0.002", "1e3"),
            ("1.1111111111111111111111111111111111112", "1.1111111111111111111111111111111111113"),
        ]
        for first, second in product(pairs, repeat=2):
            x, y = (enc._I(*map(D, p)) for p in (first, second))
            for a, b in product(map(F, first), map(F, second)):
                for enclosure, value in (
                    (x + y, a + b),
                    (x - y, a - b),
                    (x * y, a * b),
                    (-x, -a),
                    (abs(x), abs(a)),
                ):
                    _inside(self, (enclosure.lo, enclosure.hi), value, "arithmetic")
                    _inside(self, enclosure.pair(), value, "published result")
                if y.lo > 0 or y.hi < 0:
                    z = x / y
                    _inside(self, (z.lo, z.hi), a / b, "division")
            if x.lo <= 0 <= x.hi:
                self.assertEqual(abs(x).lo, 0)
        for value in (F(1, 3), F(11, 17), F(1, 10**99 + 7), 1 - F(1, 10**119)):
            z = enc._I.exact(value)
            _inside(self, (z.lo, z.hi), value, "parameter")
            _inside(self, z.pair(), value, "published parameter")

    def test_logarithm_and_secant_near_zero_and_domain_edge(self):
        with localcontext(prec=140):
            values = list(
                map(
                    D,
                    (
                        "-0.999999999999999999999999",
                        "-0.8",
                        "-1e-16",
                        "-1e-17",
                        "-1e-60",
                        "0",
                        "1e-60",
                        "1e-17",
                        "1e-16",
                        "0.5",
                        "3.5",
                        "1e27",
                    ),
                )
            )
            for a, b in pairwise(values):
                secant = enc._secant(enc._I(a, b))
                for z in (a, (a + b) / 2, b):
                    ref = (1 + z).ln() / z if z else D(1)
                    _inside(self, (secant.lo, secant.hi), ref, "slope")
                    log = enc._point(1 + z).ln()
                    _inside(self, (log.lo, log.hi), (1 + z).ln(), "logarithm")

    def test_sample_coverage_and_joint_newton_controls(self):
        c = enc.run(sample())
        self.assertEqual(c["status"], "complete")
        self.assertGreater(check_leaves(self, sample(), c, all_points=False), 0)

    def test_four_dimensional_nonterminating_parameters(self):
        for rate in (["1/4", "11/43"], ["0", "1/10000"]):
            c = enc.run(rational_box(rate))
            row = c["regions"][0]["leaves"][0]
            self.assertTrue(row["secant"]["passes"])
            self.assertEqual(check_leaves(self, rational_box(rate), c, all_points=True), 17)
            if rate[0] == "0":
                self.assertIsNone(row["joint"])
                for key in ("delta_d", "delta_W", "gap_gain"):
                    _inside(self, row["bounds"][key], 0, key)
            else:
                self.assertTrue(row["joint"])


if __name__ == "__main__":
    test = unittest.TestCase()
    certificate = enc.run(sample())
    count = check_leaves(test, sample(), certificate, all_points=True)
    print(f"Checked {count} sample locations across {certificate['counts']['leaves']} leaves.")
    print(
        f"Distinct parameter vectors including shared boundaries: {_solutions.cache_info().currsize}"
    )
