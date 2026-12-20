"""Offline checks for the published shuttle study. Mutations are in memory only."""

import importlib.util
import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "check_shuttle.py"
SPEC = importlib.util.spec_from_file_location("check_shuttle", SCRIPT)
shuttle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shuttle)
ROOT = shuttle.ROOT


def replace_read(name, transform):
    original = Path.read_bytes

    def changed(path):
        data = original(path)
        return transform(data) if path == ROOT / name else data

    return patch.object(Path, "read_bytes", changed)


def alter_json(key, *route):
    def changed(raw):
        obj = json.loads(raw)
        item = obj
        for part in route[:-1]:
            item = item[part]
        item[route[-1]] = key
        return json.dumps(obj).encode()

    return changed


class ShuttleEvidenceTests(unittest.TestCase):
    def test_isolated_cli_from_unrelated_cwd(self):
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(SCRIPT)],
            cwd=ROOT / "design",
            check=True,
            capture_output=True,
            text=True,
        )
        report = json.loads(proc.stdout)
        self.assertEqual(report["status"], "checked")
        self.assertEqual(report["portable_files"], 48)
        self.assertEqual(report["main_scenarios"], 20)
        self.assertEqual(report["main_claims"], 10)
        self.assertEqual(report["main_reversals"], 0)
        self.assertEqual(report["exploration_scenarios"], 84)
        self.assertEqual(report["reversals"], ["3.19375", "3.20", "3.25", "3.275"])
        self.assertEqual(report["independent_example"], "3.19375")
        self.assertEqual(proc.stderr, "")

    def test_outer_archive_checked_before_opening(self):
        errors = io.StringIO()
        with (
            replace_read("portable.zip", lambda raw: raw + b"extra"),
            patch.object(shuttle, "ZipFile", side_effect=AssertionError("opened unverified ZIP")),
            redirect_stderr(errors),
        ):
            self.assertEqual(shuttle.main(["--root", str(ROOT)]), 2)
        self.assertIn("portable.zip", errors.getvalue())

    def test_inner_hashes_checked_even_after_outer_pin(self):
        original = ZipFile.read

        def wrong_entry(archive, name, *args, **kwargs):
            raw = original(archive, name, *args, **kwargs)
            return raw + b" " if name == "research_package.py" else raw

        with (
            patch.object(ZipFile, "read", wrong_entry),
            self.assertRaisesRegex(ValueError, "SHA256SUMS"),
        ):
            shuttle.check()

    def test_frozen_inputs_and_replication_cannot_be_substituted(self):
        for path in (
            "freeze.json",
            "study.json",
            "design/approval.md",
            "design/observed-before-exploration.json",
            "attempts/all-03/g0_high_base.json",
            "attempts/all-03/g4_low_policy.solution.json",
            "replication/independent.json",
            "replication/exploration-check.json",
            "exploration/exploration-approval.md",
            "exploration/evidence.zip",
        ):
            with (
                self.subTest(path=path),
                replace_read(path, lambda data: data + b" "),
                self.assertRaises(ValueError),
            ):
                shuttle.check()

    def test_inconsistent_claims_or_exploration_fail(self):
        bad = [
            ("attempts/study-01.json", alter_json("lt", "claims", 0, "op"), "trial"),
            ("attempts/study-01.json", alter_json(2, "scenarios", 0, "model", "periods"), "trial"),
            (
                "audit/effects.csv",
                lambda b: b.replace(b"-0.0308779703182588", b"0.04"),
                "main claim",
            ),
            ("exploration/endpoints.json", alter_json([], "observations"), "endpoints"),
            (
                "exploration/execution.json",
                alter_json("3.16", "rounds", 1, "selected", 0),
                "bisect1",
            ),
            ("exploration/execution.json", alter_json("wrong", "attempts", 83, "source"), "order"),
            ("exploration/summary.json", alter_json("3.20", "example"), "reversals"),
            (
                "exploration/scenarios.csv",
                lambda b: b.replace(b"0.6282787486725105", b"0.05"),
                "checks",
            ),
            ("exploration/points.csv", lambda b: b.replace(b",True\n", b",False\n"), "reversal"),
            (
                "exploration/example.json",
                alter_json("1", "deltas", "high", "riders"),
                "example delta",
            ),
        ]
        for name, change, reason in bad:
            with (
                self.subTest(name=name, reason=reason),
                replace_read(name, change),
                self.assertRaisesRegex(ValueError, reason),
            ):
                shuttle.check()


if __name__ == "__main__":
    unittest.main()
