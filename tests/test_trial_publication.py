"""Verify the released data, decisions, figures and browsing aids offline.

This test treats every submitted program and reference attachment as data.
The pinned Python tools used to verify the bundle come from this repository.
"""

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools import trial_clarification, trial_delivery, trial_reader, trial_release, trial_supplement

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/evidence/protocol-v2"
LOCK = "3e7737ec6a5215c5050b484e9efd06e947fbb1b693bce6786b82f7994e91d22c"
ARCHIVE = "c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959"


class PairedStudyPublication(unittest.TestCase):
    def test_pre_dispatch_reports_and_their_attachments(self):
        reports = EVIDENCE / "prechecks"
        listing = (EVIDENCE / "preflight.md").read_text(encoding="utf-8")
        ruling = (reports / "arbitration.md").read_text(encoding="utf-8")
        for name in (
            "reference-review.md",
            "arbitration.md",
            "scope-first.json",
            "scope-second.json",
        ):
            self.assertIn(hashlib.sha256((reports / name).read_bytes()).hexdigest(), listing)
        attachments = (
            reports / "referee/check.py",
            reports / "referee/checks.json",
            reports / "referee/custodian-replay.txt",
            reports / "arbitration/recalculation.json",
            reports / "arbitration/recompute.py",
            reports / "arbitration/sensitivity.py",
            reports / "arbitration/rules.md",
            EVIDENCE.parents[1] / "protocol-v2.md",
            EVIDENCE / "verify.py",
        )
        for path in attachments:
            self.assertIn(hashlib.sha256(path.read_bytes()).hexdigest(), ruling)

    def test_anonymous_revisions_and_supplemental_sources(self):
        archive = EVIDENCE / "replication.zip"
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), ARCHIVE)
        with zipfile.ZipFile(archive) as package:
            final = package.read("changes.json")
            register = json.loads(package.read("deviations.json"))
        pin = register["handoffs"]
        private_free = EVIDENCE / "review-history"
        masked = (private_free / "first-redactions.json").read_bytes()
        labels = (private_free / "classification.json").read_bytes()
        for raw, field in (
            (final, "changes"),
            (masked, "first_changes"),
            (labels, "classification"),
        ):
            self.assertEqual(hashlib.sha256(raw).hexdigest(), pin[field + "_sha256"])

        def index(rows):
            result = {(r["run"], r["field"]): r for r in rows}
            self.assertEqual(len(result), len(rows))
            return result

        earlier = index(json.loads(masked)["changes"])
        later = index(json.loads(final)["changes"])
        classes = index(json.loads(labels))
        self.assertEqual(classes.keys(), later.keys())
        self.assertTrue(earlier.keys() <= later.keys())
        for key, row in classes.items():
            self.assertEqual(row["initial_redaction"], key in earlier)
            self.assertFalse(row["computation"] and row["first_only"])
            prefix = earlier[key]["after"] if key in earlier else later[key]["before"]
            self.assertTrue(later[key]["after"].startswith(prefix))
            self.assertEqual(later[key]["after"] != prefix, row["computation"] or row["first_only"])
        groups = {
            field: {k for k, r in classes.items() if r[field]}
            for field in ("initial_redaction", "computation", "first_only", "question")
        }
        masked, computed, extra, questions = groups.values()

        def runs(keys):
            return {k[0] for k in keys}

        def size(keys):
            return [len(runs(keys)), len(keys)]

        added = computed | extra
        self.assertTrue(questions <= added)
        self.assertEqual(
            register["versions"]["counts"],
            {
                "all": size(classes),
                "mask": size(masked),
                "second": size(added),
                "calculations": size(computed),
                "other": size(extra),
                "both": len(runs(computed) & runs(extra)),
                "questions": size(questions),
                "overlap": [len(runs(masked) & runs(added)), len(masked & added)],
                "overlap_fields": size(masked & added),
                "also_trial": len(questions & computed),
            },
        )

    def test_published_lock_checks_the_original_file_too(self):
        with tempfile.TemporaryDirectory() as temp:
            changed = Path(temp) / "lock.json"
            data = (EVIDENCE / "blind-lock.json").read_bytes()
            changed.write_bytes(data + b"\n")
            self.assertEqual(json.loads(data), json.loads(changed.read_bytes()))
            with self.assertRaisesRegex(ValueError, "Published blind lock"):
                trial_release.read_lock(changed, ARCHIVE)

    def test_reconstruct_from_public_submission_texts(self):
        lock = EVIDENCE / "blind-lock.json"
        self.assertEqual(hashlib.sha256(lock.read_bytes()).hexdigest(), LOCK)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "rebuilt"
            info = trial_release.reproduce(
                EVIDENCE / "replication.zip",
                ARCHIVE,
                lock,
                output=root,
                compare=EVIDENCE / "exhibits",
            )
            self.assertEqual(info["sessions"], 2160)
            self.assertEqual(info["exhibits"], 18)
            self.assertTrue(info["compared"])
            details = {"results.json", "agreement.json", "reviewed.json"}
            self.assertEqual(
                {p.name for p in root.iterdir()} - details,
                {p.name for p in (EVIDENCE / "exhibits").iterdir()},
            )
            self.assertEqual(
                hashlib.sha256(trial_reader.render(root).encode()).digest(),
                hashlib.sha256((EVIDENCE / "reader.html").read_bytes()).digest(),
            )
            for name, contents in trial_supplement.render(root).items():
                with self.subTest(file=name):
                    self.assertEqual(
                        hashlib.sha256(contents.encode()).digest(),
                        hashlib.sha256((EVIDENCE / "supplement" / name).read_bytes()).digest(),
                    )

    def test_reconcile_published_primary_from_matched_sessions(self):
        with (EVIDENCE / "exhibits/sessions.csv").open(encoding="utf-8", newline="") as stream:
            scored = list(csv.DictReader(stream))
        pairs = {}
        for row in scored:
            if row["stratum"] == "complete" and row["arm"] in {"A", "B"}:
                arms = pairs.setdefault((row["id"], row["system"]), {})
                self.assertNotIn(row["arm"], arms)
                arms[row["arm"]] = int(row["passed"])
        self.assertEqual(len(pairs), 480)
        self.assertEqual(sum(p["A"] for p in pairs.values()), 332)
        self.assertEqual(sum(p["B"] for p in pairs.values()), 1)
        self.assertEqual(sum(p["B"] - p["A"] for p in pairs.values()), -331)

    def test_post_opening_checks_do_not_replace_the_primary(self):
        root = EVIDENCE / "clarification"
        analysis = trial_clarification.reproduce()
        self.assertEqual(
            (root / "result.json").read_bytes(), trial_release.pretty(analysis).encode()
        )
        self.assertEqual(analysis["original"], analysis["sensitivity"])
        self.assertEqual(analysis["original"]["net_B_A"], -331)
        self.assertEqual(analysis["difference_pp"], 0)
        self.assertEqual(len(analysis["rows"]), 112)
        self.assertEqual(analysis["agreement"]["all_fields"]["agree"], 107)
        for row in analysis["rows"]:
            self.assertEqual(row["criterion"], {"c06": 2, "c14": 1}[row["family"]])
            self.assertTrue(row["old"] and row["new"])

    def test_change_one_criterion_only_in_a_copy(self):
        from unittest.mock import patch

        row = {
            "id": "item",
            "run": "test",
            "arm": "B",
            "system": "S1",
            "family": "c06",
            "passed": True,
        }
        source = {"checks": [True] * 3, "wrong_model": False, "unfounded": False, "compliant": True}
        with patch.object(trial_release.design, "score", return_value={"passed": False}) as score:
            delta = trial_clarification.effect(row, source, {}, [False] * 3)
        self.assertEqual(source["checks"], [True] * 3)
        self.assertEqual(score.call_args.args[2], dict(source, checks=[True, False, True]))
        self.assertTrue(delta["old"] and delta["passed_original"])
        self.assertFalse(delta["new"] or delta["passed_sensitivity"])

    def test_technical_counts_and_post_opening_figure(self):
        directory = EVIDENCE / "diagnostics"
        reported = subprocess.check_output(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                directory / "diagnostic.py",
                EVIDENCE / "replication.zip",
                EVIDENCE / "exhibits",
            ]
        )
        self.assertEqual(reported, (directory / "technical-summary.md").read_bytes())
        raw = (EVIDENCE / "exhibits/sessions.csv").read_bytes()
        outputs = trial_delivery.render(raw)
        for name, text in outputs.items():
            self.assertEqual(text.encode(), (directory / name).read_bytes())
        with self.assertRaisesRegex(ValueError, "verified"):
            trial_delivery.render(raw[:-1])
        rows = [g for g in trial_delivery.summarize(raw) if g["system"] == "pooled"]
        self.assertEqual([r["passed"] for r in rows], [332, 1, 1])
        self.assertEqual([r["criteria"] for r in rows], [412, 318, 266])
        self.assertEqual([r["without_compliance_gate"] for r in rows], [332, 2, 1])
