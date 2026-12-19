"""Grid semantics, independently checked evidence and bounded refinement."""

import unittest
from collections import Counter
from itertools import product
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, policy, regions
from econspec import data_compute as dc
from econspec.jsonio import MAX_INPUT, decode_json, encode_json
from econspec.records import make_record


def axis(name, *values):
    return {"parameter": name, "values": list(values)}


def spec(*axes, **settings):
    return {
        "base": dc.Parameters().to_dict(),
        "sharing": "closer_to_planner",
        "axes": list(axes) or [axis("phi", 0.1, 0.11), axis("rate", 0.25, 0.75)],
        **settings,
    }


class RegionTests(unittest.TestCase):
    def test_contours_keep_saddles_and_missing_edges_open(self):
        axes = {"eta1": [0.1, 0.5], "eta2": [0.1, 0.5]}
        points = [{"status": "verified", "delta_W": x, "sharing_gain": 0} for x in (1, -1, -1, 1)]
        contour = regions._contours(axes, points, [], None)
        self.assertEqual(contour["ambiguous_metrics"], 1)
        self.assertEqual(contour["near_zero_metrics"], 1)
        self.assertEqual(contour["segments"], [])
        points[-1]["delta_W"] = -1
        self.assertEqual(regions._contours(axes, points, [], None)["incomplete_metrics"], 1)
        points[-1]["status"] = "unsolved"
        self.assertEqual(regions._contours(axes, points, [], None)["missing_cells"], 1)

    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "examples" / "policy_regions.json"
        cls.example = regions.run(decode_json(path.read_bytes()))

    def test_default_grid_and_rechecked_witnesses(self):
        r = self.example
        summary = r["summary"]
        self.assertEqual(summary["scope"], "finite_grid")
        self.assertEqual(summary["attempted"], 361)
        self.assertEqual(summary["verified"], 361)
        self.assertEqual(summary["joint_improvements"], 42)
        self.assertEqual(summary["joint_rejections"], 319)
        self.assertLessEqual(summary["max_residual"], dc.TOL)
        self.assertEqual(r["points"][1]["coordinates"], {"eta1": 0.05, "eta2": 0.1})
        for key, improves in (("witness", True), ("counterexample", False)):
            witness = r[key]
            p = dc.parse_spec(witness["model"])
            point = witness["point"]
            self.assertIn(point, r["points"])
            self.assertIs(point["joint"], improves)
            self.assertEqual(witness["coordinates"], {"eta1": p.eta1, "eta2": p.eta2})
            self.assertEqual(
                witness["checks"],
                {
                    "baseline": dc.verify(p, "market", witness["baseline"]),
                    "planner": dc.verify(p, "planner", witness["planner"]),
                    "policy": policy.verify(p, 0.25, witness["policy"]),
                },
            )
            self.assertTrue(all(c["valid"] for c in witness["checks"].values()))
            self.assertAlmostEqual(
                point["delta_W"], witness["policy"]["W"] - witness["baseline"]["W"]
            )

    def test_adjacent_brackets_and_narrowed_grid(self):
        r = self.example
        coverage = r["boundary_coverage"]
        self.assertEqual(coverage["edges"], 684)
        self.assertEqual(coverage["verified_edges"], 684)
        self.assertFalse(coverage["truncated"])
        self.assertEqual(coverage["resolved"], 55)
        self.assertEqual(
            Counter(b["metric"] for b in r["boundaries"]), {"delta_W": 26, "sharing_gain": 29}
        )
        for b in r["boundaries"]:
            key = b["parameter"]
            left, right = (r["points"][i]["coordinates"] for i in b["edge"])
            self.assertAlmostEqual(right[key] - left[key], 0.05)
            self.assertEqual([k for k in left if left[k] != right[k]], [key])
            self.assertTrue(left[key] <= b["lower"] <= b["estimate"] <= b["upper"] <= right[key])
            self.assertLessEqual(b["width"], r["precision"])
            self.assertLessEqual(b["lower_value"] * b["upper_value"], 0)
        claim = r["revised_claim"]
        self.assertEqual(claim["scope"], "finite_grid")
        self.assertEqual(claim["status"], "supported_on_grid")
        self.assertTrue(claim["proof_obligations"])
        self.assertEqual(claim["sample_count"], 24)
        self.assertEqual(
            claim["conditions"],
            [
                {"parameter": "eta1", "lower": 0.1, "upper": 0.2, "count": 3},
                {"parameter": "eta2", "lower": 0.6, "upper": 0.95, "count": 8},
            ],
        )
        inside = [
            p
            for p in r["points"]
            if all(
                c["lower"] <= p["coordinates"][c["parameter"]] <= c["upper"]
                for c in claim["conditions"]
            )
        ]
        self.assertEqual(len(inside), claim["sample_count"])
        self.assertTrue(all(p["joint"] is True for p in inside))

    def test_three_axes_and_budget_crossings(self):
        r = regions.run(
            spec(
                axis("eta1", "1/5", 0.65),
                axis("eta2", 0.65, 0.8),
                axis("rate", 0.05, "1/4", 0.7),
                rate=0.25,
                budget=0.07,
            )
        )
        self.assertEqual(r["summary"]["verified"], 12)
        self.assertEqual(r["summary"]["joint_improvements"], 4)
        self.assertEqual(r["summary"]["feasible_improvements"], 3)
        self.assertEqual(r["boundary_coverage"]["edges"], 20)
        self.assertEqual(r["revised_claim"]["sample_count"], 4)
        self.assertTrue(any(b["metric"] == "budget_slack" for b in r["boundaries"]))
        for p in r["points"]:
            self.assertEqual(p["coordinates"]["rate"], p["rate"])
            self.assertEqual(p["budget_slack"], 0.07 - p["subsidy"])
            self.assertEqual(p["within_budget"], p["budget_slack"] >= 0)
        crossing = next(
            b
            for b in r["boundaries"]
            if b["parameter"] == "rate"
            and b["metric"] == "delta_W"
            and b["coordinates"]["eta1"] == b["coordinates"]["eta2"] == 0.65
        )
        self.assertAlmostEqual(crossing["estimate"], 0.600887691, delta=1e-6)

    def test_sharing_definition_and_budget_are_separate(self):
        raw = spec(axis("eta1", 0.9, 0.95), axis("eta2", 0.1, 0.2), rate=0.25, budget=0)
        closer = regions.run(raw)["points"][0]
        higher = regions.run({**raw, "sharing": "higher_quantity"})["points"][0]
        self.assertIs(closer["joint"], True)
        self.assertIs(closer["feasible_joint"], False)
        self.assertIs(higher["joint"], False)
        self.assertEqual(closer["delta_W"], higher["delta_W"])
        self.assertEqual(closer["sharing_gain"], closer["gap_gain"])
        self.assertEqual(higher["sharing_gain"], higher["delta_d"])

    def test_near_zero_and_unavailable_solutions_are_not_rejections(self):
        r = regions.run(spec(axis("phi", 0.1, 0.11), axis("rate", "1e-14", "1e-13"), budget=0))
        self.assertEqual(r["summary"]["undetermined"], 4)
        self.assertEqual(r["summary"]["joint_rejections"], 0)
        self.assertTrue(all(p["within_budget"] is False for p in r["points"]))
        self.assertIsNone(r["counterexample"])
        self.assertIsNone(r["witness"])
        self.assertEqual(r["revised_claim"]["status"], "insufficient_support")
        self.assertEqual(r["boundaries"], [])
        bad = spec(axis("eta2", 0.001, 0.65), axis("chi_c", 40, 41), rate=0.25)
        r = regions.run(bad)
        self.assertEqual(r["summary"]["unsolved"], 2)
        self.assertEqual(r["summary"]["verified"], 2)
        self.assertEqual(r["points"][0]["error"]["code"], "numeric_range")

    def test_failed_grid_point_or_midpoint_blocks_interpolation(self):
        solve = policy.solve

        def fail_middle(p, rate):
            if rate == 0.5:
                raise SpecError("numeric_range", "rate", "No reliable solution.")
            return solve(p, rate)

        with patch.object(policy, "solve", side_effect=fail_middle):
            r = regions.run(spec(axis("phi", 0.1, 0.11), axis("rate", 0.25, 0.5, 0.75)))
            self.assertEqual(r["summary"]["unsolved"], 2)
            self.assertEqual(r["boundary_coverage"]["unsolved_edges"], 5)
            self.assertEqual(r["boundaries"], [])
            r = regions.run(spec())
            self.assertEqual(r["summary"]["unsolved"], 0)
            self.assertEqual(r["boundary_coverage"]["unresolved"], 2)
            self.assertEqual(r["boundaries"], [])
            for entry in r["unresolved_intervals"]:
                self.assertEqual(entry["error"]["value"], 0.5)

    def test_refinement_limits_are_disclosed(self):
        with patch.object(regions, "MAX_EVALUATIONS", 1):
            r = regions.run(spec())
            coverage = r["boundary_coverage"]
            self.assertTrue(coverage["truncated"])
            self.assertEqual(coverage["sign_changes"], 2)
            self.assertEqual(coverage["omitted"], 1)
            self.assertEqual(coverage["unresolved"], 1)
            self.assertEqual(r["unresolved_intervals"][0]["error"]["code"], "evaluation_limit")
        r = regions.run(spec(precision="1e-30"))
        self.assertEqual(r["boundaries"], [])
        self.assertEqual(r["unresolved_intervals"][0]["error"]["code"], "precision_limit")

    def test_maximum_grid_fits_indented_cli_record(self):
        raw = spec(
            axis("eta1", *(i / 10 for i in range(1, 9))),
            axis("eta2", *(i / 10 for i in range(1, 9))),
            axis("rate", *(i / 100 for i in range(1, 65))),
            precision=0.1,
            budget=0.5,
        )
        result = regions.run(raw)
        self.assertEqual(result["summary"]["verified"], 4096)
        coverage = result["boundary_coverage"]
        self.assertTrue(coverage["truncated"])
        self.assertEqual(coverage["resolved"], regions.MAX_INTERVALS)
        self.assertEqual(coverage["sign_changes"], coverage["resolved"] + coverage["omitted"])
        record = make_record("scan_regions", raw, result)
        data = (encode_json(record, pretty=True) + "\n").encode("utf-8")
        self.assertLessEqual(len(data), MAX_INPUT)
        self.assertEqual(len(decode_json(data)["result"]["points"]), 4096)
        with patch.object(regions, "MAX_INPUT", 1024), self.assertRaises(SpecError) as ctx:
            regions.run(spec())
        self.assertEqual(ctx.exception.code, "result_too_large")

    def test_largest_box_excludes_holes(self):
        # Exhaust every binary 2x2x2 grid against all 27 possible boxes.
        coords = list(product(range(2), repeat=3))
        blocks = list(product(([0], [1], [0, 1]), repeat=3))
        for mask in product([False, True], repeat=8):
            cells = {xyz for xyz, ok in zip(coords, mask) if ok}
            boxes = [set(product(*b)) for b in blocks]
            expected = max((len(box) for box in boxes if box <= cells), default=0)
            size, bounds = regions._largest_box(mask, [2, 2, 2])
            self.assertEqual(size, expected)
            if size:
                found = set(product(*(range(lo, hi + 1) for lo, hi in bounds)))
                self.assertTrue(found <= cells)
                self.assertEqual(len(found), expected)

    def test_reject_ambiguous_invalid_or_oversize_grids(self):
        a, b = axis("eta1", 0.2, 0.6), axis("eta2", 0.3, 0.8)
        big = [i / 100 for i in range(1, 70)]
        for raw, path in (
            (spec(a, b), "rate"),
            (spec(rate=0.3), "rate"),
            (spec(rate=0), "rate"),
            (spec(a), "axes"),
            (spec(a, a), "axes[1].parameter"),
            (spec(a, axis("x", 1, 2)), "axes[1].parameter"),
            (spec(a, axis("rate", 0, 0.2)), "axes[1].values[0]"),
            (spec(a, axis("rate", 0.25, 1)), "axes[1].values[1]"),
            (spec(a, axis("theta", 0.25, "1.00000000000000000001")), "axes[1].values[1]"),
            (spec(a, axis("phi", "1/10", 0.1)), "axes[1].values[1]"),
            (spec(a, axis("N", 3, 2)), "axes[1].values[1]"),
            (spec(a, axis("chi_c", 1)), "axes[1].values"),
            (spec(axis("eta1", *big), axis("eta2", *big)), "axes"),
            (spec(budget=-1), "budget"),
            (spec(precision=0), "precision"),
            (spec(sharing="other"), "sharing"),
            (spec(base={}), "base.kind"),
        ):
            with self.subTest(path=path), self.assertRaises(SpecError) as ctx:
                regions.run(raw)
            self.assertEqual(ctx.exception.path, path)
