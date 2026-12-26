"""Tests for the sealed, 100-session direct-programming comparison."""

import itertools
import json
import runpy
import unittest
from collections import Counter
from copy import deepcopy
from unittest.mock import patch

from tools import fresh_design as design
from tools import fresh_reader as viewer
from tools import fresh_references as references
from tools import fresh_results as scores


class PairedInference(unittest.TestCase):
    def test_exact_tail_keeps_ties(self):
        for sample in ([0, 0, 0], [-1, 2, 0, 1], [2, 2, 2], [1, -2, 1, -1, 0, 1, 2]):
            stats = [
                sum(k * s for k, s in zip(sample, signs, strict=True))
                for signs in itertools.product([1, -1], repeat=len(sample))
            ]
            expected = sum(abs(x) >= abs(sum(sample)) for x in stats) / len(stats)
            self.assertEqual(scores.flip_pvalue(sample), expected)

    def test_two_systems_per_problem_move_together(self):
        rows = [
            {"id": i, "arm": arm, "system": model, "passed": arm == "B" and i < 2}
            for i in range(25)
            for arm in design.ARMS
            for model in design.SYSTEMS
        ]
        result = scores.contrast(rows)
        self.assertEqual(result["difference"], 0.08)
        self.assertEqual(result["p_flip"], 0.5)
        self.assertEqual(result["B_only"], 4)
        self.assertEqual(result["neither"], 46)
        self.assertFalse(result["supports_B"])
        self.assertEqual(result["leave_one"], [1 / 24, 2 / 24])
        for broken in [rows[:-1], rows[4:], [*rows, rows[0]]]:
            with self.assertRaises(ValueError):
                scores.contrast(broken)

    def test_all_pairs_identical(self):
        rows = [
            {"id": i, "arm": arm, "system": model, "passed": i % 3 == 0}
            for i in range(25)
            for arm in design.ARMS
            for model in design.SYSTEMS
        ]
        result = scores.contrast(rows)
        self.assertEqual(result["p_flip"], 1)
        self.assertEqual(result["ci95"], [0, 0])
        self.assertFalse(result["supports_B"])


class Opening(unittest.TestCase):
    def test_references_and_commitment(self):
        self.assertEqual(references.check(), 25)
        plan = design.build()
        self.assertEqual(len(plan["key"]), 25)
        for uid, task in plan["questions"].items():
            self.assertEqual(set(task), {"id", "prompt", "fields", "claims"})
            self.assertEqual(len(task["fields"]), 8)
            self.assertEqual(task["id"], uid)
            self.assertEqual(len(task["claims"]), 2)
            self.assertEqual(sum(plan["key"][uid]["claims"]), 1)

    def test_allocation(self):
        plan = design.build()
        schedule = plan["schedule"]
        self.assertEqual(len({x["run"] for x in schedule}), 100)
        self.assertEqual(len({(x["id"], x["system"], x["arm"]) for x in schedule}), 100)
        self.assertEqual(Counter(x["arm"] for x in schedule[::2]), {"A": 25, "B": 25})
        for a, b in zip(schedule[::2], schedule[1::2], strict=True):
            self.assertEqual((a["id"], a["system"]), (b["id"], b["system"]))
            self.assertNotEqual(a["arm"], b["arm"])
        for uid in plan["key"]:
            self.assertEqual({x["arm"] for x in schedule[::2] if x["id"] == uid}, {"A", "B"})

    def test_perturbed_key_fails(self):
        k = next(iter(design.build()["key"].values()))
        old = {"values": k["values"], "truth": k["claims"]}
        for mut in ("truth", "values", "missing"):
            new = deepcopy(old)
            field = next(iter(new["values"]))
            if mut == "truth":
                new["truth"].reverse()
            elif mut == "missing":
                new["values"].pop(field)
            else:
                new["values"][field] += 1
            with self.assertRaises(ValueError):
                design.compare(k["values"], old, new)

    def test_public_tables(self):
        rows, tables = scores.results()
        self.assertEqual(len(rows), 100)
        for k, v in scores.files(rows, tables).items():
            self.assertEqual((scores.ROOT / k).read_bytes(), v.encode())
        self.assertEqual(tables["primary"]["items"], 25)
        self.assertEqual(tables["primary"]["pairs"], 50)
        self.assertEqual(tables["primary"]["difference"], tables["pooled"]["difference"])
        for row in rows:
            self.assertEqual(row["strict"], row["passed"] and row["judgments"])
        self.assertEqual(tables, json.loads((scores.ROOT / "tables.json").read_bytes()))

    def test_reconstruct_without_grader(self):
        check = runpy.run_path(str(scores.ROOT / "replication/check.py"))["check"]
        rebuilt = check(scores.ROOT)
        rows, tables = scores.results()
        self.assertEqual(rebuilt["sessions_checked"], len(rows))
        for arm in design.ARMS:
            for name in ("passed", "strict"):
                self.assertEqual(rebuilt[name][arm], tables["pooled"]["arms"][arm][name])
        primary = tables["primary"]
        self.assertEqual(rebuilt["B_minus_A"], primary["difference"])
        self.assertEqual(rebuilt["sign_flip_p"], primary["p_flip"])
        self.assertEqual(rebuilt["leave_one_out_range"], primary["leave_one"])
        for x, y in zip(rebuilt["ci95"], primary["ci95"], strict=True):
            self.assertAlmostEqual(x, y, places=8)

    def test_disputed_arithmetic_does_not_change_pass(self):
        rows, _ = scores.results()
        by_run = {r["run"]: r for r in rows}
        (notice,) = design.read("errata")
        row = by_run[notice["run"]]
        self.assertEqual(row["first_stop"], "numbers")
        self.assertEqual(len(row["mismatches"]), 8)
        self.assertEqual(row["opinions"][notice["opinion"] - 1]["bits"], notice["sealed_bits"])
        self.assertTrue(row["disputed"])
        self.assertEqual([v["bits"][-1] for v in row["opinions"][:2]], ["1", "1"])
        self.assertAlmostEqual(0.75 * (21.84 - 11.2) + 0.25 * (23.84 - 12.8), 10.74)

    def test_bare_number_evidence_bound_to_all_three_replays(self):
        rows = scores.validate(design.build())
        details = design.read("diagnostics")
        bad = [(r, d) for r, d in zip(rows, details, strict=True) if r["bare_number"]]
        self.assertEqual(len(bad), 6)
        self.assertEqual(sum(r["numeric"] for r, _ in bad), 4)
        first, detail = bad[0]
        changed = deepcopy(first)
        changed["repeats"][0]["source"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "bare number"):
            scores.inspect_delivery(changed, detail)

    def test_projection_changes_are_detected(self):
        plan = design.build()
        original = design.read
        for part, message in [
            ("holdout", "Inconsistent replay"),
            ("meter", "Inconsistent totals"),
            ("timeline", "Request chronology"),
            ("summaries", "Wrong summary"),
        ]:
            data = original(part)
            if part == "holdout":
                item = next(x for x in data if x["repeats"])
                item["repeats"][0]["output"] = "0" * 64
            elif part == "meter":
                data["shared"]["python"] += 1
            elif part == "timeline":
                data[0]["received_utc"].pop()
            else:
                data[0]["run"] = data[1]["run"]

            def changed(name, root, changed_part=part, payload=data):
                return payload if name == changed_part else original(name, root)

            with (
                self.subTest(part=part),
                patch.object(design, "read", changed),
                self.assertRaisesRegex(ValueError, message),
            ):
                scores.validate(plan)

    def test_interpretation_of_the_fixed_primary_endpoint(self):
        rows, tables = scores.results()
        self.assertEqual((tables["primary"]["A_only"], tables["primary"]["B_only"]), (8, 3))
        self.assertEqual(tables["primary"]["p_flip"], 0.28125)
        self.assertEqual(tables["request_sensitivity"]["difference_bounds"], [-0.16, -0.08])
        self.assertEqual(tables["review_sensitivity"]["B"]["bare_number_eligible"], 2)
        self.assertEqual(tables["numeric"]["difference"], 0.02)
        self.assertEqual(sum(bool(x["masked"]) for x in rows), 12)
        self.assertEqual(sum(len(x["masked"]) for x in rows), 13)
        self.assertEqual(sum(x["summary"] is not None for x in rows), 93)

    def test_viewer_has_all_sessions_and_no_live_fetch(self):
        html = viewer.render()
        self.assertEqual((scores.ROOT / "reader.html").read_bytes(), html.encode())
        self.assertIn("default-src 'none'", html)
        self.assertNotIn("fetch(", html)
        payload = html.split('<script type="application/json" id="data">')[1].split("</script>")[0]
        self.assertNotIn("<", payload)
        data = json.loads(payload)
        self.assertEqual(len(data["items"]), 25)
        self.assertTrue(all(len(item["rows"]) == 4 for item in data["items"]))
        self.assertEqual(data["meter"]["closed"], 100)
