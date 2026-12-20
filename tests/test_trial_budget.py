"""Offline checks on synthetic request metadata. No prompts or external services."""

import hashlib
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from tools import protocol_v2 as protocol
from tools import trial_budget as budget

# Test fixtures only. The live operator must independently verify rates and limits.
CONFIG = {
    "cap_usd": "60",
    "systems": {
        "S1": {
            "model": "gpt-5-nano-2025-08-07",
            "input_limit": 400000,
            "input_per_million": "0.05",
            "output_per_million": "0.4",
        },
        "S2": {
            "model": "gpt-5-mini-2025-08-07",
            "input_limit": 400000,
            "input_per_million": "0.25",
            "output_per_million": "2",
            "cached_input_per_million": "0.025",
        },
    },
}
LUNA = {
    "cap_usd": "60",
    "systems": {
        "S1": {
            "model": "gpt-5.6-luna",
            "input_limit": 1_050_000,
            "long_context_threshold": 272_000,
            "input_per_million": "0.20",
            "output_per_million": "1.20",
        },
        "S2": {
            "model": "gpt-6-luna",
            "input_limit": 1_050_000,
            "long_context_threshold": 272_000,
            "input_per_million": "0.10",
            "output_per_million": "0.50",
        },
    },
}
LOG = "f" * 64
REQUEST = "0" * 64
SECOND = "1" * 64
PROOF = "2" * 64


def usage(incoming=1000, outgoing=100, cached=0):
    return {
        "input_tokens": incoming,
        "output_tokens": outgoing,
        "input_tokens_details": {"cached_tokens": cached},
        "output_tokens_details": {"reasoning_tokens": outgoing // 2},
        "total_tokens": incoming + outgoing,
    }


def fixed_config(cap, incoming):
    systems = deepcopy(CONFIG["systems"])
    for item in systems.values():
        item.update(input_limit=incoming, input_per_million="1", output_per_million="1")
    return {"systems": systems, "cap_usd": cap}


class BudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        public = protocol.item_ids(protocol.read(protocol.PUBLIC))
        cls.plan = protocol.schedule(public, bytes(32))
        cls.starts = [a["run"] for a in cls.plan[::3]]
        cls.run1, cls.run2 = [
            next(a["run"] for a in cls.plan[::3] if a["system"] == s) for s in protocol.SYSTEMS
        ]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "study ledger.db"

    def book(self, config=CONFIG):
        return budget.Budget.create(self.path, self.plan, config)

    def test_tiered_quotes_are_integer_ceilings_without_dispatch(self):
        self.assertEqual(budget.quote_pico(LUNA, "S1", 16_384), 449_491_200_000)
        self.assertEqual(budget.quote_pico(LUNA, "S2", 16_384), 222_288_000_000)
        self.assertEqual(budget.quote_pico(LUNA, "S1", 384), 420_691_200_000)
        self.assertEqual(budget.quote_pico(CONFIG, "S2", 16_384), 132_768_000_000)
        self.assertIs(type(budget.quote_pico(LUNA, "S2", 1)), int)
        self.assertFalse(self.path.exists())
        for key, value in (
            ("long_context_threshold", True),
            ("long_context_threshold", 272_001),
            ("long_context_threshold", 0),
            ("long_context_threshold", 1_050_000),
            ("input_limit", 1_049_999),
            ("input_per_million", "0.1"),
            ("output_per_million", "1.200001"),
            ("cached_input_per_million", "0.02"),
        ):
            config = deepcopy(LUNA)
            config["systems"]["S1"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                budget.quote_pico(config, "S1", 100)
        for limit in (True, 0, -1, 16_385, 1.5):
            with self.assertRaises(ValueError):
                budget.quote_pico(LUNA, "S1", limit)
        missing = deepcopy(LUNA)
        del missing["systems"]["S2"]["long_context_threshold"]
        with self.assertRaisesRegex(ValueError, "Luna long-context"):
            budget.quote_pico(missing, "S2", 1)

    def test_offline_estimate_uses_synthetic_counts_and_never_reserves(self):
        amount = sum(budget.estimate_pico(LUNA, s, 10_000, 16_384) for s in ("S1", "S2"))
        self.assertEqual(amount * 1080, 33_321_024_000_000)
        self.assertIs(type(amount), int)
        self.assertFalse(self.path.exists())
        self.assertEqual(budget.estimate_pico(LUNA, "S1", 272_000, 0), 54_400_000_000)
        self.assertEqual(budget.estimate_pico(LUNA, "S1", 272_001, 0), 108_800_400_000)
        self.assertEqual(budget.estimate_pico(LUNA, "S2", 1_049_900, 100), 210_055_000_000)
        for counts in ((True, 1), (1, False), (1, -1), (1, 16_385), (1_049_901, 100)):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                budget.estimate_pico(LUNA, "S1", *counts)

    def test_short_threshold_and_first_long_token_reprice_the_whole_request(self):
        book = self.book(LUNA)
        expected = 0
        for system, short, long in (
            ("S1", 54_520_000_000, 108_980_400_000),
            ("S2", 27_250_000_000, 54_475_200_000),
        ):
            runs = [x["run"] for x in self.plan[::3] if x["system"] == system]
            for i, charge in enumerate((short, long)):
                tokens = usage(272_000 + i, 100)
                tokens["input_tokens_details"].update(
                    cache_write_tokens=0,
                    cache_write_tokens_details={"ttl_30m_tokens": 0, "ttl_12h_tokens": 0},
                )
                held = book.reserve(runs[i], REQUEST, 100)
                self.assertEqual(held["reserved_pico"], budget.quote_pico(LUNA, system, 100))
                event = book.settle(
                    held["ticket"], tokens, outcome="submitted", evidence_sha256=LOG
                )
                self.assertEqual(event["basis"], "metered")
                self.assertEqual(event["charge_pico"], charge)
                self.assertEqual(charge, budget.estimate_pico(LUNA, system, 272_000 + i, 100))
                self.assertEqual(event["usage"]["cache_write_tokens"], 0)
                self.assertIs(type(event["charge_pico"]), int)
                self.assertEqual(event["delta"], charge - held["reserved_pico"])
                expected += charge
        reopened = budget.Budget(self.path).audit()
        self.assertEqual(reopened, book.audit())
        self.assertEqual(Decimal(reopened["summary"]["metered_usd"]) * budget.PICO, expected)
        for name, long_in, long_out in (("S1", 400_000, 1_800_000), ("S2", 200_000, 750_000)):
            rates = reopened["rates_pico_per_token"][name]
            self.assertEqual(rates["long_context_threshold"], 272_000)
            self.assertEqual((rates["long_in"], rates["long_out"]), (long_in, long_out))

    def test_tool_limits_and_pricing_restart_for_each_physical_request(self):
        book = self.book(LUNA)
        held = book.reserve(self.run1, REQUEST, 16_384)
        event = book.settle(
            held["ticket"],
            usage(272_000, 16_000),
            outcome="tool",
            local_calls=1,
            evidence_sha256=LOG,
        )
        self.assertEqual(event["charge_pico"], 73_600_000_000)
        reopened = budget.Budget(self.path)
        with self.assertRaises(budget.LimitExceeded):
            reopened.reserve(self.run1, SECOND, 385)
        second = reopened.reserve(self.run1, SECOND, 384)
        self.assertEqual(second["reserved_pico"], 420_691_200_000)
        # Missing optional cache metadata is compatible with explicit/no-breakpoint requests.
        event = book.settle(
            second["ticket"],
            {"input_tokens": 200_000, "output_tokens": 384},
            outcome="submitted",
            evidence_sha256=LOG,
        )
        self.assertEqual(event["charge_pico"], 40_460_800_000)
        report = reopened.audit()
        cost = next(r["cost"] for r in budget.review_costs(report) if r["run"] == self.run1)
        self.assertEqual(cost["input_tokens"], 472_000)
        self.assertEqual(cost["output_tokens"], 16_384)
        self.assertEqual(Decimal(str(cost["usd"])), Decimal("0.1140608"))

    def test_concurrent_long_reservations_and_unknown_usage_survive_crash(self):
        book = self.book({**LUNA, "cap_usd": "0.8989824"})
        runs = [r["run"] for r in self.plan[::3] if r["system"] == "S1"]
        barrier = Barrier(8)

        def reserve(run):
            other = budget.Budget(self.path)
            barrier.wait(timeout=20)
            try:
                return other.reserve(run, REQUEST, 16_384)
            except budget.LimitExceeded:
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            held = [h for h in pool.map(reserve, runs[:8]) if h is not None]
        self.assertEqual(len(held), 2)
        self.assertEqual(budget.Budget(self.path).audit()["summary"]["available_usd"], "0")
        book.settle(held[0]["ticket"], {"input_tokens": 100}, outcome="error", evidence_sha256=LOG)
        book.settle(held[1]["ticket"], usage(), outcome="submitted", evidence_sha256=LOG)
        restarted = budget.Budget(self.path)
        summary = restarted.audit()["summary"]
        self.assertEqual(summary["unknown_usd"], "0.4494912")
        self.assertEqual(summary["metered_usd"], "0.00032")
        self.assertEqual(summary["available_usd"], "0.4491712")
        self.assertFalse(summary["locked"])
        with self.assertRaises(budget.LimitExceeded):
            restarted.reserve(runs[9], SECOND, 16_384)
        self.assertEqual(restarted.reserve(runs[9], SECOND, 1)["reserved_pico"], 420_001_800_000)

    def test_unexpected_cache_counters_lock_even_a_retry_or_partial_response(self):
        for i, details in enumerate(
            (
                {"cached_tokens": 1},
                {"cached_tokens": 1001},
                {"cache_write_tokens": 1},
                {"cache_write_tokens": -1},
                {"cache_write_tokens": "malformed"},
                {"cache_write_tokens_details": {"ttl_30m_tokens": 5}},
                {"cache_write_tokens": 0, "cache_write_tokens_details": {"ttl_12h_tokens": 7}},
            )
        ):
            with self.subTest(details=details):
                path = self.path.with_name(f"cache-{i}.db")
                book = budget.Budget.create(path, self.plan, LUNA)
                held = book.reserve(self.run2, REQUEST, 100)
                raw = usage()
                raw["input_tokens_details"] = details
                if i == 2:
                    del raw["input_tokens"]
                event = book.settle(held["ticket"], raw, outcome="retry", evidence_sha256=LOG)
                self.assertEqual(event["basis"], "breach")
                self.assertEqual(event["outcome"], "error")
                self.assertEqual(event["charge_pico"], held["reserved_pico"])
                self.assertEqual(event["delta"], 0)
                reopened = budget.Budget(path)
                audit = reopened.audit()
                self.assertTrue(audit["summary"]["locked"])
                self.assertEqual(audit["summary"]["available_usd"], "0")
                self.assertFalse(audit["ready"])
                self.assertNotIn("malformed", json.dumps(audit))
                cost = next(r["cost"] for r in budget.review_costs(audit) if r["run"] == self.run2)
                self.assertIsNone(cost["usd"])
                with self.assertRaises(budget.LimitExceeded):
                    reopened.reserve(self.run1, SECOND, 1)

    def test_input_output_context_or_model_breach_never_releases_a_hold(self):
        for i, (values, model) in enumerate(
            (
                (usage(1_100_000, 100), None),
                (usage(1_049_901, 100), None),
                (usage(1, 101), None),
                (usage(10, 1), "different-snapshot"),
                ({"input_tokens": 1_050_001}, None),
                ({"output_tokens": 101}, None),
            )
        ):
            with self.subTest(i=i):
                path = self.path.with_name(f"limits-{i}.db")
                b = budget.Budget.create(path, self.plan, LUNA)
                hold = b.reserve(self.run1, REQUEST, 100)
                pending = b.reserve(self.run2, REQUEST, 100)
                event = b.settle(
                    hold["ticket"], values, outcome="submitted", evidence_sha256=LOG, model=model
                )
                self.assertEqual(event["basis"], "breach")
                self.assertEqual(event["delta"], 0)
                self.assertGreaterEqual(event["charge_pico"], hold["reserved_pico"])
                if i == 0:
                    self.assertEqual(event["charge_pico"], 440_180_000_000)
                # Existing outstanding calls can be reconciled, but cannot reopen the book.
                settled = b.settle(
                    pending["ticket"],
                    usage(1_049_900, 100),
                    outcome="submitted",
                    evidence_sha256=LOG,
                )
                self.assertEqual(settled["basis"], "metered")
                self.assertEqual(settled["charge_pico"], 210_055_000_000)
                audit = budget.Budget(path).audit()
                self.assertEqual(audit["summary"]["available_usd"], "0")
                self.assertTrue(audit["summary"]["locked"])

    def test_declared_cap_cannot_be_raised_or_understated_by_rounding(self):
        for invalid in ("60.000000000001", "0", "nan", "-1", True, 0.1):
            with self.assertRaises(ValueError):
                self.book({**CONFIG, "cap_usd": invalid})
        for key, invalid in (
            ("input_limit", False),
            ("input_per_million", "0.0000001"),
            ("cached_input_per_million", "100"),
            ("output_per_million", -1),
        ):
            config = deepcopy(CONFIG)
            config["systems"]["S1"][key] = invalid
            with self.assertRaises(ValueError):
                self.book(config)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.book({**CONFIG, "cap_usd": Decimal(60)}).cap, 60 * 10**12)
        with self.assertRaises(FileExistsError):
            self.book()

    def test_binding_budget_to_all_runs_and_balanced_order(self):
        for broken in (
            self.plan[1:],
            self.plan[:-1] + self.plan[:1],
            self.plan[1:] + self.plan[:1],
        ):
            with self.assertRaises(ValueError):
                budget.Budget.create(self.path, broken, CONFIG)
        b = self.book()
        audit = b.audit()
        self.assertEqual(len(audit["ready"]), 720)
        self.assertEqual(len(audit["sessions"]), 2160)
        with self.assertRaisesRegex(ValueError, "within-block"):
            b.reserve(self.plan[1]["run"], REQUEST, 1)
        with self.assertRaises(ValueError):
            b.reserve("unknown", REQUEST, 1)
        with self.assertRaises(ValueError):
            b.reserve(self.starts[0], "not a request digest", 1)
        with self.assertRaises(ValueError):
            b.reserve(self.starts[0], REQUEST, 16385)

    def test_strict_sixty_dollar_ceiling_including_crash_and_unknown_charge(self):
        b = self.book(fixed_config("60", 59_999_999))
        hold = b.reserve(self.starts[0], REQUEST, 1)
        self.assertEqual(hold["reserved_pico"], budget.HARD_CAP)
        b = budget.Budget(self.path)
        self.assertEqual(b.audit()["summary"]["held_usd"], "60")
        with self.assertRaises(budget.LimitExceeded):
            b.reserve(self.starts[1], SECOND, 1)
        with self.assertRaises(ValueError):
            b.reserve(self.starts[0], REQUEST, 1)
        with self.assertRaises(ValueError):
            b.stop(self.starts[0], outcome="error", evidence_sha256=LOG)
        b.settle(hold["ticket"], None, outcome="error", evidence_sha256=LOG)
        report = budget.Budget(self.path).audit()
        self.assertEqual(report["summary"]["unknown_usd"], "60")
        self.assertEqual(report["summary"]["available_usd"], "0")
        self.assertIsNone(report["sessions"][0]["usd"])
        with self.assertRaises(budget.LimitExceeded):
            b.reserve(self.starts[1], SECOND, 1)

    def test_concurrent_connections_reserve_atomically_and_release_only_metered_savings(self):
        b = self.book(fixed_config("0.0003", 99))
        barrier = Barrier(12)

        def reserve(i):
            barrier.wait(timeout=20)
            try:
                return b.reserve(self.starts[i], REQUEST, 1)
            except budget.LimitExceeded:
                return None

        with ThreadPoolExecutor(max_workers=12) as pool:
            held = [h for h in pool.map(reserve, range(12)) if h is not None]
        self.assertEqual(len(held), 3)
        self.assertEqual(b.audit()["summary"]["available_usd"], "0")
        b.settle(held[0]["ticket"], usage(10, 1), outcome="submitted", evidence_sha256=LOG)
        with self.assertRaises(budget.LimitExceeded):
            b.reserve(self.starts[12], SECOND, 1)
        b.settle(held[1]["ticket"], usage(10, 1), outcome="invalid", evidence_sha256=LOG)
        b.reserve(self.starts[12], SECOND, 1)
        report = budget.Budget(self.path).audit()["summary"]
        self.assertEqual(report["metered_usd"], "0.000022")
        self.assertEqual(report["held_usd"], "0.0002")
        self.assertEqual(report["available_usd"], "0.000078")

    def test_exact_per_token_pricing_cached_input_and_reasoning(self):
        b = self.book()
        mini = b.reserve(self.run2, REQUEST, 16384)
        nano = b.reserve(self.run1, SECOND, 16384)
        self.assertEqual(mini["reserved_pico"], 132768000000)
        self.assertEqual(nano["reserved_pico"], 26553600000)
        b.settle(mini["ticket"], usage(cached=100), outcome="submitted", evidence_sha256=LOG)
        b.settle(nano["ticket"], usage(), outcome="submitted", evidence_sha256=LOG)
        data = b.audit()
        by_run = {r["run"]: r for r in data["sessions"]}
        self.assertEqual(by_run[self.run2]["usd"], "0.0004275")
        self.assertEqual(by_run[self.run1]["usd"], "0.00009")
        self.assertEqual(by_run[self.run1]["output_tokens"], 100)
        self.assertEqual(data["summary"]["committed_usd"], "0.0005175")
        with self.assertRaises(ValueError):
            b.settle(mini["ticket"], usage(), outcome="submitted", evidence_sha256=LOG)
        with self.assertRaises(ValueError):
            b.reserve(self.run1, REQUEST, 1)
        self.assertEqual(budget.Budget(self.path).audit(), data)

    def test_single_retry_requires_zero_generation_proof_and_same_payload(self):
        b = self.book()
        first = b.reserve(self.starts[0], REQUEST, 100)
        options = {"outcome": "retry", "evidence_sha256": LOG}
        with self.assertRaisesRegex(ValueError, "server evidence"):
            b.settle(first["ticket"], usage(0, 0), **options)
        options["no_generation_sha256"] = PROOF
        for invalid in (None, usage(100, 1)):
            with self.assertRaisesRegex(ValueError, "server evidence"):
                b.settle(first["ticket"], invalid, **options)
        b.settle(first["ticket"], usage(10, 0), **options)
        for token, output in ((SECOND, 100), (REQUEST, 99)):
            with self.assertRaisesRegex(ValueError, "identical"):
                b.reserve(self.starts[0], token, output)
        retry = budget.Budget(self.path).reserve(self.starts[0], REQUEST, 100)
        with self.assertRaisesRegex(ValueError, "single retry"):
            b.settle(retry["ticket"], usage(0, 0), **options)
        b.settle(retry["ticket"], usage(), outcome="submitted", evidence_sha256=LOG)
        self.assertEqual(b.audit()["sessions"][0]["input_tokens"], 1010)
        self.assertIn(self.plan[1]["run"], b.audit()["ready"])

    def test_tool_continuations_share_generation_call_and_time_limits(self):
        b = self.book()
        first = b.reserve(self.starts[0], REQUEST, 16000)
        b.settle(
            first["ticket"], usage(500, 16000), outcome="tool", local_calls=32, evidence_sha256=LOG
        )
        with self.assertRaises(budget.LimitExceeded):
            b.reserve(self.starts[0], SECOND, 385)
        with self.assertRaises(ValueError):
            b.reserve(self.starts[0], REQUEST, 384)
        last = b.reserve(self.starts[0], SECOND, 384)
        with self.assertRaisesRegex(ValueError, "Tool limit"):
            b.settle(last["ticket"], usage(), outcome="tool", local_calls=1, evidence_sha256=LOG)
        b.settle(last["ticket"], usage(200, 384), outcome="submitted", evidence_sha256=LOG)
        session = b.audit()["sessions"][0]
        self.assertEqual(session["output_tokens"], 16384)
        self.assertEqual(session["input_tokens"], 700)
        other = b.reserve(self.starts[1], REQUEST, 200)
        b.settle(other["ticket"], usage(), outcome="tool", local_calls=1, evidence_sha256=LOG)
        with patch.object(budget.time, "time_ns", return_value=other["time_ns"] + budget.WINDOW_NS):
            with self.assertRaises(budget.LimitExceeded):
                b.reserve(self.starts[1], SECOND, 100)
            b.stop(self.starts[1], outcome="timeout", evidence_sha256=LOG)
        self.assertEqual(budget.Budget(self.path).audit()["sessions"][3]["state"], "timeout")

    def test_unknown_and_inconsistent_usage_cannot_be_booked_as_zero(self):
        b = self.book()
        bad = [
            None,
            {},
            usage(True, 0),
            {**usage(), "total_tokens": 1},
            usage(10, 1, 11),
            usage(-1, 0),
        ]
        expected = 0
        for run, values in zip(self.starts, bad):
            hold = b.reserve(run, REQUEST, 100)
            expected += hold["reserved_pico"]
            event = b.settle(hold["ticket"], values, outcome="error", evidence_sha256=LOG)
            self.assertEqual(event["basis"], "unknown")
        report = b.audit()
        self.assertEqual(Decimal(report["summary"]["unknown_usd"]) * budget.PICO, expected)
        self.assertEqual(report["summary"]["metered_usd"], "0")
        self.assertIsNone(report["sessions"][0]["input_tokens"])
        hold = b.reserve(self.starts[10], SECOND, 1)
        with patch.object(budget.time, "time_ns", return_value=hold["time_ns"] + budget.WINDOW_NS):
            result = b.settle(hold["ticket"], usage(1, 1), outcome="submitted", evidence_sha256=LOG)
        self.assertEqual(result["outcome"], "timeout")

    def test_provider_limit_violation_stops_new_traffic_and_preserves_observed_charge(self):
        b = self.book(fixed_config("0.0003", 99))
        first = b.reserve(self.starts[0], REQUEST, 1)
        other = b.reserve(self.starts[1], REQUEST, 1)
        incident = b.settle(
            first["ticket"], usage(200, 10), outcome="submitted", evidence_sha256=LOG
        )
        self.assertEqual(incident["basis"], "breach")
        self.assertEqual(incident["charge_pico"], 210_000_000)
        self.assertEqual(incident["outcome"], "error")
        summary = budget.Budget(self.path).audit()["summary"]
        self.assertTrue(summary["locked"])
        self.assertEqual(summary["available_usd"], "0")
        b.settle(other["ticket"], usage(1, 1), outcome="error", evidence_sha256=LOG)
        with self.assertRaises(budget.LimitExceeded):
            b.reserve(self.starts[2], SECOND, 1)
        self.assertEqual(b.audit()["ready"], [])

    def test_digest_chain_and_header_survive_interruption_with_append_only_events(self):
        b = self.book()
        tip = b.audit()["summary"]["tip"]
        b.reserve(self.starts[0], REQUEST, 1)
        self.assertNotEqual(tip, b.audit()["summary"]["tip"])
        db = sqlite3.connect(self.path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE events SET delta=0")
            db.rollback()
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM header")
            db.rollback()
            row = db.execute(
                "SELECT run, ticket, kind, delta, breach, body, digest FROM events"
            ).fetchone()
            db.execute(
                "INSERT INTO events(run,ticket,kind,delta,breach,body,digest) VALUES(?,?,?,?,?,?,?)",
                (row[0], hashlib.sha256(b"synthetic").hexdigest(), *row[2:]),
            )
            db.commit()
        finally:
            db.close()
        with self.assertRaisesRegex(ValueError, "Corrupt"):
            budget.Budget(self.path)
        with self.assertRaisesRegex(ValueError, "Corrupt"):
            b.audit()

    def test_cached_input_without_pinned_discount_is_a_ceiling_and_not_a_bill(self):
        b = self.book()
        ticket = b.reserve(self.run1, REQUEST, 100)
        event = b.settle(
            ticket["ticket"], usage(cached=500), outcome="submitted", evidence_sha256=LOG
        )
        self.assertEqual(event["basis"], "ceiling")
        self.assertEqual(event["charge_pico"], 90_000_000)
        audit = b.audit()
        self.assertIsNone(next(r for r in audit["sessions"] if r["run"] == self.run1)["usd"])
        self.assertNotIn("prompt", json.dumps(audit))

    def test_review_export_preserves_absent_and_unobserved_costs(self):
        b = self.book()
        first = b.reserve(self.run1, REQUEST, 100)
        b.settle(first["ticket"], usage(1, 1), outcome="submitted", evidence_sha256=LOG)
        second = b.reserve(self.run2, SECOND, 100)
        b.settle(second["ticket"], None, outcome="timeout", evidence_sha256=LOG)
        rows = budget.review_costs(b.audit())
        self.assertEqual(len(rows), 2160)
        lookup = {r["run"]: r["cost"] for r in rows}
        self.assertEqual(set(lookup[self.run1]), set(protocol.COSTS))
        self.assertEqual(Decimal(str(lookup[self.run1]["usd"])), Decimal("0.00000045"))
        self.assertFalse(any(x is not None for x in lookup[self.run2].values()))
        self.assertIsNone(lookup[self.run1]["review_seconds"])


if __name__ == "__main__":
    unittest.main()
