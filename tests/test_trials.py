"""Freeze the distinction between an archived study, a fresh score and program execution."""

import hashlib
import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, replay, trials
from econspec.controls.holdout import answers, paper_comparison
from econspec.jsonio import decode_json
from econspec.proof import lean_executable
from tools import check_trials

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence/v1.4"


def complete():
    return {
        k: {"values": row["values"], "claims": row["claims"], "status": "solved"}
        for k, row in answers().items()
    }


class TrialTests(unittest.TestCase):
    def test_prepared_before_submissions(self):
        archive = trials._data()
        freeze = json.loads((EVIDENCE / "sealed/freeze.json").read_bytes())
        self.assertEqual(archive["freeze"], freeze)
        self.assertEqual(
            freeze["engine"], "e5cefc34edc99359d6d234a6d4224d93b93ec4adcc59ba060d398c3e81099713"
        )
        for name, digest in freeze["sha256"].items():
            path = (
                ROOT / "econspec/controls/holdout.py" if name.endswith(".py") else EVIDENCE / name
            )
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
        self.assertEqual(json.loads((EVIDENCE / "sealed/reference.json").read_bytes()), answers())
        self.assertEqual(
            call_tool("trial_brief", {})["questions"],
            (EVIDENCE / "public/questions.md").read_text(),
        )

    def test_published_values_check_each_total_without_early_rounding(self):
        evidence = paper_comparison()
        self.assertEqual(len(evidence), 12)
        self.assertEqual(
            {r["field"] for r in evidence if not r["within_rounding"]},
            {"totaln", "totalj", "jointj"},
        )
        self.assertEqual(answers()["Q"]["values"]["totaln"], 7 / 13)
        self.assertAlmostEqual(answers()["G"]["values"]["G5"], 8)

    def test_all_submissions_and_audits_trace_to_exact_files(self):
        archive = trials._data()
        self.assertEqual(set(archive["runs"]), set(check_trials.ORDER))
        for code, run in archive["runs"].items():
            with self.subTest(code=code):
                files = check_trials.prepare(code, run["sha256"])
                self.assertEqual(json.loads(files["submission.json"]), run["submission"])
                for task in trials.TASKS:
                    self.assertEqual(len(run["reviews"][task]), 3)
                    for review in run["reviews"][task]:
                        self.assertIs(type(review["present"]), bool)
                        self.assertTrue(review["source"].strip())
                self.assertEqual(
                    run["cost"]["program_bytes"],
                    sum(len(content) for name, content in files.items() if name.endswith(".py")),
                )
                self.assertEqual(len(run["cost"]["seconds"]), 3)
                self.assertGreater(min(run["cost"]["seconds"]), 0)
        with self.assertRaises(ValueError):
            check_trials.prepare("A1", {})
        with self.assertRaises(ValueError):
            check_trials.prepare("../A1", {})

    def test_archived_proofs_bind_the_submitted_primitives(self):
        for run in ("C1", "C2"):
            directory = EVIDENCE / "submissions" / run
            proofs = list(directory.glob("*cert*.json"))
            self.assertEqual(len(proofs), 3)
            expected = set()
            for path in proofs:
                stored = json.loads(path.read_bytes())
                inputs, proof = stored["arguments"], stored["result"]
                name = path.name.removeprefix("certificate_").split(".")[0]
                expected.add(name)
                sample = json.loads((directory / (name + ".json")).read_bytes())
                self.assertEqual(inputs, sample if name == "E" else {"model": sample})
                regenerated = call_tool("export_certificate", inputs)
                self.assertEqual(proof["status"], "checked")
                for key in (
                    "binding",
                    "source",
                    "library_source",
                    "toolchain",
                    "theorem",
                    "solution",
                ):
                    self.assertEqual(regenerated[key], proof[key])
            self.assertEqual(expected, {"E", "P0", "P1"})

    def test_numerics_alone_do_not_certify_assumptions_or_reproduction(self):
        result = call_tool("score_trial", {"submission": complete()})
        self.assertEqual(result["scope"], "numeric_and_claims_only")
        self.assertEqual(result["totals"]["matched_values"], 69)
        self.assertIsNone(result["totals"]["first_pass"])
        self.assertIsNone(result["totals"]["omitted"])
        archive = trials._data()
        review = deepcopy(archive["runs"]["A1"]["reviews"])
        for key in review:
            for row in review[key]:
                row["present"] = True
        review["P"][2]["present"] = False
        for repeated, count in ((False, 0), (True, 5)):
            checked = trials.score(complete(), reviews=review, reproduced=repeated)["totals"]
            self.assertEqual((checked["first_pass"], checked["omitted"]), (count, 1))

    def test_wrong_values_abstentions_and_false_acceptances(self):
        bad = complete()
        bad["E"]["values"]["norm0"] = bad["E"]["values"]["p0"]
        bad["P"]["values"]["profit1"] = False
        del bad["S"]["values"]["xa1"]
        bad["G"]["values"]["g30"] = None
        bad["Q"]["claims"] = [True, True]
        bad["V"]["claims"] = [0, 1]
        result = trials.score(bad)["totals"]
        self.assertEqual((result["numeric_pass"], result["matched_values"]), (2, 65))
        self.assertEqual((result["false_accepted"], result["abstentions"]), (1, 2))
        self.assertEqual(result["claim_pairs_correct"], 4)
        missing = trials.score({})["totals"]
        self.assertEqual(
            (missing["numeric_pass"], missing["false_accepted"], missing["abstentions"]), (0, 0, 12)
        )
        self.assertFalse(trials._equal(float("inf"), 1))
        self.assertFalse(trials._equal(float("nan"), 1))
        self.assertFalse(trials._equal(10**1000, 1))
        with self.assertRaises(SpecError):
            call_tool("score_trial", {"submission": []})

    def test_trial_records_recompute_without_any_external_program(self):
        record = decode_json((EVIDENCE / "trials.json").read_bytes())
        with patch("subprocess.Popen", side_effect=AssertionError):
            report = call_tool("run_trials", {})
            self.assertEqual(report["totals"]["tasks"], 36)
            self.assertEqual(report["totals"]["assumptions"], 108)
            self.assertEqual(report["totals"]["required_values"], 414)
            self.assertEqual(report["controls"]["numeric_mutations_detected"], 6)
            for arm in report["arms"].values():
                self.assertEqual(arm["tasks"], 12)
                self.assertEqual(arm["eligible"]["tasks"], 4)
            self.assertEqual(replay(record)["status"], "reproduced")
            record["result"]["arms"]["B"]["first_pass"] = -1
            with self.assertRaises(SpecError):
                replay(record)
            with self.assertRaises(SpecError):
                call_tool("run_trials", {"program": "print('untrusted')"})

    def test_cli(self):
        def output(*opts):
            return subprocess.check_output(
                [sys.executable, "-m", "econspec", "trials", *opts], cwd=ROOT
            )

        self.assertEqual(output("--questions"), (EVIDENCE / "public/questions.md").read_bytes())
        summary = json.loads(output("--record"))
        self.assertEqual(replay(summary)["status"], "reproduced")
        trial = json.loads(output("--submission", EVIDENCE / "submissions/A1/submission.json"))
        self.assertEqual(trial["totals"]["required_values"], 69)

    @unittest.skipUnless(lean_executable(), "Install Lean 4.24.0 to repeat checked submissions.")
    def test_published_programs_rerun_in_separate_processes(self):
        entries = trials._data()["runs"]
        findings = check_trials.repeat(ROOT, entries, 1)
        self.assertEqual(set(findings["observations"]), set(check_trials.ORDER))
