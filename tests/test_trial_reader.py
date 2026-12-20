"""Reader reconciliation, disclosure and reproducibility on synthetic records only."""

import base64
import csv
import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from tests.test_trial_breakdown import synthetic
from tools import trial_breakdown, trial_tables
from tools import trial_reader as reader


class TrialReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result, receipts, votes = synthetic()
        cls.files = trial_tables.render(cls.result, synthetic=True)
        cls.files.update(trial_breakdown.render(cls.result, receipts, votes))

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for name in ("main", "paired", "families", "discordance", "sessions"):
            path = self.root / f"{name}.csv"
            path.write_bytes(self.files[path.name].encode())

    def test_summary_and_all_pairs(self):
        page = reader.render(self.root, synthetic=True)
        static, data = page.split('id="records">')
        self.assertIn("合成资料", static)
        self.assertIn("<noscript>", static)
        self.assertIn("<b>+1.46</b>", static)
        self.assertIn("472/480", static)
        self.assertIn("479/480", static)
        self.assertIn("模拟系统", static)
        self.assertNotIn("gpt-", page)
        self.assertIn("S1 gpt-5.6-luna、S2 gpt-6-luna", reader._systems(False))
        data = json.loads(data.split("</script>")[0])
        self.assertEqual(len(data["pairs"]["complete"]), 480)
        first = data["pairs"]["complete"][0]
        self.assertEqual([first[a]["action"] for a in "ABC"], ["超时", "故障", "无效答卷"])
        raw = {r["run"]: r for r in self.result["rows"]}
        for kind, pairs in data["pairs"].items():
            for p in pairs:
                for arm in "ABC":
                    row = raw.pop(p[arm]["run"])
                    self.assertEqual(
                        (row["id"], row["system"], row["arm"], row["stratum"]),
                        (p["id"], p["system"], arm, kind),
                    )
                    self.assertEqual(row["passed"], p[arm]["passed"])
            for system, view in data["views"][kind].items():
                estimates = self.result["tables"][kind][system]["paired"]
                for contrast, est in estimates.items():
                    current = view[contrast]
                    self.assertEqual(current["delta"], trial_tables._pp(est["difference"]))
                    self.assertEqual(
                        current["families"], [round(100 * x) for x in est["families"].values()]
                    )
                    self.assertEqual(current["ci"], trial_tables._ci(*trial_tables._interval(est)))
        self.assertFalse(raw)
        self.assertEqual(data["views"]["unsupported"]["pooled"]["B-A"]["ci"], "未估计")

    def test_standalone_and_only_approved_fields(self):
        page = reader.render(self.root, synthetic=True)
        script = page.split("<script>")[1].split("</script>")[0]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("default-src 'none'", page)
        self.assertIn("script-src 'sha256-" + digest + "'", page)
        for token in (
            "http:",
            "https:",
            " src=",
            " href=",
            "fetch(",
            "XMLHttpRequest",
            "innerHTML",
            "SYNTHETIC_",
            "synthetic_field",
            "input_tokens",
        ):
            self.assertNotIn(token, page)
        # Row order and unneeded free-text fields cannot change the reader.
        for name in ("sessions.csv", "paired.csv"):
            header, *body = self.files[name].splitlines()
            content = [header + ",notes"] + [
                line + ",</script><script>BAD" for line in reversed(body)
            ]
            (self.root / name).write_bytes("\n".join(content).encode())
        self.assertEqual(page, reader.render(self.root, synthetic=True))

    def test_reject_incomplete_changed_or_unsafe_inputs(self):
        for name, key, value in (
            ("main", "passed", "0"),
            ("paired", "ci95_low", "nan"),
            ("families", "B-A", "-9"),
            ("discordance", "both", "999"),
            ("sessions", "first_failed_check", "</script>"),
            ("sessions", "id", "=text()"),
            ("sessions", "passed", "1"),
            ("sessions", "action", "<p>"),
            ("sessions", "run", "f" * 65),
            ("sessions", "run", f"{1:064x}"),
            ("sessions", "family_no", "2"),
            ("sessions", None, None),
        ):
            with self.subTest(name=name, key=key, value=value):
                path = self.root / f"{name}.csv"
                rows = list(csv.DictReader(io.StringIO(self.files[path.name])))
                if key is None:
                    rows.pop()
                else:
                    rows[0][key] = value
                path.write_bytes(trial_tables._csv(rows).encode())
                with self.assertRaises((ValueError, KeyError)):
                    reader.render(self.root, synthetic=True)
                path.write_bytes(self.files[path.name].encode())

    def test_cli_writes_once_and_checks_bytes(self):
        dest = self.root / "synthetic.html"
        command = ["reader", str(self.root), "--output", str(dest), "--synthetic"]
        with patch.object(sys, "argv", command), redirect_stderr(io.StringIO()):
            reader.main()
            original = dest.read_bytes()
            with self.assertRaises(SystemExit):
                reader.main()
            command.append("--check")
            reader.main()
            dest.write_bytes(original + b" ")
            with self.assertRaises(SystemExit):
                reader.main()
            self.assertEqual(dest.read_bytes(), original + b" ")
