"""Descriptive tables from synthetic cases, including deliberately interrupted pairs."""

import unittest

from tests.test_trial_tables import read_csv, synthetic_inputs
from tools import protocol_v2 as design
from tools import trial_breakdown as breakdown
from tools import trial_release as release


def synthetic():
    plan, refs, votes = synthetic_inputs()
    rename = {key: f"H{i:016x}" for i, key in enumerate(refs)}
    for key, ref in refs.items():
        ref["id"] = rename[key]
    receipts = []
    for i, (row, vote) in enumerate(zip(plan, votes, strict=True)):
        row["id"] = rename[row["id"]]
        vote["run"] = row["run"] = f"{i:064x}"
        if vote["answer"]:
            vote["answer"]["id"] = row["id"]
        if i in (1, 2):
            vote.update(
                answer=None, checks=[False] * 3, reproduced=False, proved=False, independent=False
            )
        receipts.append(
            {
                "run": row["run"],
                "answer": vote["answer"],
                "receipt_status": {0: "timeout", 1: "error", 2: "invalid"}.get(i, "submitted"),
            }
        )
    result = design.analyze(plan, {rename[k]: v for k, v in refs.items()}, votes)
    return result, receipts, votes


class BreakdownTests(unittest.TestCase):
    def test_pair_counts_gates_and_bounds(self):
        result, receipts, votes = synthetic()
        files = breakdown.render(result, receipts, votes)
        self.assertEqual(len(read_csv(files, "sessions.csv")), 2160)
        self.assertEqual(len(read_csv(files, "actions.csv")), 27)
        self.assertEqual(len(read_csv(files, "discordance.csv")), 27)
        for row in read_csv(files, "actions.csv"):
            n = int(row["n"])
            self.assertEqual(n, sum(int(row["stage_" + key]) for key in breakdown.STAGES))
            self.assertEqual(
                n, sum(int(row["receipt_" + key]) for key in breakdown.review.STATUSES)
            )
            self.assertEqual(
                n, int(row["stage_unavailable"]) + sum(int(row[k]) for k in breakdown.RESPONSES)
            )
        for pair in read_csv(files, "discordance.csv"):
            n = int(pair["pairs"])
            self.assertEqual(
                n, sum(int(pair[k]) for k in ("both", "left_only", "right_only", "neither"))
            )
            diff = (int(pair["left_only"]) - int(pair["right_only"])) / n
            self.assertAlmostEqual(float(pair["difference"]), diff)
            self.assertLessEqual(float(pair["worst_case_low"]), diff)
            self.assertGreaterEqual(float(pair["worst_case_high"]), diff)
        (main,) = read_csv(
            files, "discordance.csv", stratum="complete", system="pooled", contrast="B-A"
        )
        self.assertEqual(main["pairs"], "480")
        self.assertAlmostEqual(
            float(main["worst_case_high"]) - float(main["worst_case_low"]), 2 / 480
        )
        self.assertAlmostEqual(float(main["difference"]), result["primary"]["difference"])
        (secondary,) = read_csv(
            files, "discordance.csv", stratum="complete", system="S1", contrast="C-B"
        )
        self.assertEqual(secondary["left_errors_or_timeouts"], "0")
        self.assertEqual(secondary["right_errors_or_timeouts"], "1")
        for text in files.values():
            self.assertNotIn("SYNTHETIC_", text)
            self.assertNotIn("synthetic_field", text)

    def test_inconsistent_receipt_and_unbound_keys(self):
        result, receipts, votes = synthetic()
        receipts[0]["receipt_status"] = "fabricated"
        with self.assertRaisesRegex(ValueError, "Different scoring"):
            breakdown.render(result, receipts, votes)
        receipts[0]["receipt_status"] = "timeout"
        result["rows"][2]["id"] = "=untrusted"
        with self.assertRaises(ValueError):
            breakdown.render(result, receipts, votes)

    def test_interleaved_histories_do_not_change_the_run_binding(self):
        a, b = {"run": "a", "delta": 2}, {"run": "b", "delta": 3}
        logged = {"registration_sha256": release.REGISTRATION, "ledger_tip": "0" * 64}
        accounting = {**logged, "events": [a, b, b, a]}
        logs = {
            **logged,
            "rows": [
                {"run": e["run"], "events_sha256": breakdown.review.digest([e, e])} for e in (a, b)
            ],
        }
        release.bind_logs(logs, accounting, "0" * 64)
        accounting["events"].append(a)
        with self.assertRaisesRegex(ValueError, "Different replay"):
            release.bind_logs(logs, accounting, "0" * 64)
