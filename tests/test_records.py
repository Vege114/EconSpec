"""Read old evidence without silently applying a newer reporting rule."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from econspec import SpecError, call_tool, example_model, replay
from econspec.jsonio import decode_json
from econspec.replay import restore_research
from econspec.research_report import save_study, verify_study
from tests.test_research import small_plan

ROOT = Path(__file__).resolve().parents[1]


class EvidenceVersions(unittest.TestCase):
    def test_archive_round_trip_preserves_the_report_language(self):
        folder = ROOT / "docs/evidence/v1.0"
        record = restore_research(decode_json((folder / "study.json").read_bytes()))
        self.assertNotIn("focus_answer", record["result"])
        self.assertNotIn("format_version", record)
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "original"
            save_study(dest, record, check=False)
            self.assertEqual(verify_study(dest)["template_version"], "1")
            for name in ("findings.json", "REPLAY.md", "points.csv", "delta_W.svg"):
                self.assertEqual((dest / name).read_bytes(), (folder / name).read_bytes())

    def test_versioned_report_answers_the_specified_rate_first(self):
        plan = small_plan()
        plan.update(
            question="政府只补贴创新部门95%的算力支出，能否改善共享？",
            focus_rate=0.95,
            rates=[0, 0.05, 0.95],
            alternative_elasticities=[{"eta1": 0.2, "eta2": 0.8}],
        )
        record = call_tool("export_research", {"plan": plan})
        self.assertEqual(record["format_version"], "2")
        self.assertEqual(record["template_version"], "2")
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "new"
            saved = save_study(dest, record, check=False)
            result = verify_study(dest)
            self.assertEqual(result["format_version"], "2")
            self.assertEqual(result["template_version"], "2")
            findings = json.loads((dest / "findings.json").read_text())
            self.assertEqual(findings["answer"]["status"], "witness")
            focus = findings["focus_answer"]
            self.assertEqual(focus, saved["focus_answer"])
            self.assertEqual(focus["scenarios"]["improved"], 0)
            html = (dest / "index.html").read_text()
            self.assertLess(html.index(focus["text"]), html.index(findings["answer"]["text"]))
            proof = json.loads((dest / "proof.json").read_text())
            proof.pop("format_version")
            (dest / "proof.json").write_text(json.dumps(proof))
            with self.assertRaises(SpecError) as ctx:
                verify_study(dest)
            self.assertEqual(ctx.exception.path, "proof.json")

    def test_reject_unknown_versions_and_incompatible_content(self):
        record = call_tool("export_research", {"plan": small_plan()})
        for v in (True, None, 2, "1", "3", ["2"]):
            for field in ("format_version", "template_version"):
                with self.subTest(field=field, v=v), self.assertRaises(SpecError) as ctx:
                    replay({**record, field: v})
                self.assertEqual(ctx.exception.path, "record." + field)
        for field in ("template_version", "format_version"):
            record.pop(field)
            with self.assertRaises(SpecError):
                replay(record)
        trial = call_tool("export_experiment", {"model": example_model()["model"]})
        self.assertEqual(trial["format_version"], "2")
        self.assertEqual(replay(trial)["status"], "reproduced")
        with self.assertRaises(SpecError):
            replay({**trial, "template_version": "2"})
        trial.pop("format_version")
        self.assertEqual(replay(trial)["status"], "reproduced")

    def test_legacy_question_must_be_reviewed_before_migration(self):
        from econspec.research import run

        plan = small_plan()
        plan["question"] = "创新算力补贴能否提高福利25%？"
        legacy = {
            "tool": "run_research",
            "arguments": {"plan": plan},
            "result": run(plan, legacy=True),
        }
        self.assertEqual(replay(legacy)["status"], "reproduced")
        with self.assertRaises(SpecError):
            call_tool("export_research", {"plan": plan})
        legacy["result"]["summary"]["verified"] = 0
        with self.assertRaises(SpecError):
            restore_research(legacy)
