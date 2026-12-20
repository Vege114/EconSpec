"""Reviewed pension drafts must bind the question, edits, paths and archive."""

import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, ask, call_tool, replay
from econspec.analysis_report import verify_report
from econspec.controls import lifetime
from econspec.jsonio import decode_json, encode_json

ROOT = Path(__file__).resolve().parents[1]
PROMPT = "养老金缴费率从 10% 提高到 15%，哪一代受益？"


def planned(question=PROMPT):
    return call_tool("ask", {"question": question})


def confirm(d):
    return {
        "question": d["question"],
        "review": {"model": d["model"], "assumptions": d["assumptions"], "confirmed": True},
    }


class Intake(unittest.TestCase):
    def test_exact_inputs_review_and_counterfactual(self):
        for query in (
            PROMPT,
            "养老金由１０％永久上调至１５％",
            "现收现付制度下，缴费率由 1/10 改为 3/20，第 1 到 2 期出生者受益吗？",
            "Raise the payroll tax from 10% to 15%. Who gains?",
            "Pension from 10 percent to 15 percent.",
            "养老金由0.10升至0.15，不发债。",
        ):
            with (
                self.subTest(question=query),
                patch.object(ask.olg, "solve", side_effect=AssertionError),
            ):
                plan = planned(query)
                self.assertEqual(plan["status"], "needs_confirmation")
                self.assertEqual(plan["recommendation"]["id"], "generations")
                p = plan["model"]["parameters"]
                self.assertEqual((p["baseline_tax"], p["payroll_tax"]), ("1/10", "3/20"))
                self.assertEqual({x["field"] for x in plan["questions"]}, set(ask.CONFIRM))
        q = planned()
        result = call_tool("ask", confirm(q))
        self.assertEqual(result["edits"], [])
        self.assertEqual(len(result["rows"]), 10)
        self.assertTrue(result["lifetime_check"]["valid"])
        self.assertTrue(all(e["source"] for e in result["compiled"]["equations"]))
        self.assertAlmostEqual(result["rows"][0]["consumption_equivalent"], 1 / 22)
        self.assertAlmostEqual(result["rows"][1]["consumption_equivalent"], -0.00863915)
        self.assertAlmostEqual(result["rows"][-1]["consumption_equivalent"], -0.03705, places=5)

    def test_review_is_explicit_and_scoped(self):
        args = confirm(planned())
        for key, bad in [
            ("financing", "bonds"),
            ("start", 1),
            ("start", False),
            ("permanent", False),
            ("permanent", 1),
            ("welfare", "income"),
        ]:
            obj = deepcopy(args)
            obj["review"]["assumptions"][key] = bad
            with self.assertRaises(SpecError):
                call_tool("ask", obj)
        for flag in (False, 1, "yes", None):
            args["review"]["confirmed"] = flag
            with self.assertRaises(SpecError):
                call_tool("export_ask", args)
        for q in (
            "分阶段提高",
            "第 2 期起提高",
            "政府发债筹资",
            "仅实施 3 期",
            "临时改革",
            "fully funded",
            "phased in",
            "bond finance",
            "starting in period 2",
            "delayed pension",
        ):
            d = planned(q + " " + PROMPT)
            self.assertEqual(d["status"], "unsupported", q)
            self.assertTrue(d["limitations"])
            with self.assertRaises(SpecError):
                call_tool("export_ask", confirm(d))
        for bad in ("", None, " \n", True, "太" * 1501):
            with self.assertRaises(SpecError):
                planned(bad)

    def test_one_rate_is_never_a_pair(self):
        for q in (
            "养老金缴费率提高到15%",
            "养老金上涨会怎样？",
            "基准缴费率为 10%，谁得到养老金？",
        ):
            d = planned(q)
            self.assertEqual(d["status"], "needs_input")
            with self.assertRaises(SpecError):
                call_tool("export_ask", confirm(d))
            d["model"]["parameters"].update(baseline_tax="1/10", payroll_tax="3/20")
            self.assertTrue(call_tool("ask", confirm(d))["edits"])
        self.assertEqual(planned("养老金从10%提高5个百分点")["status"], "unsupported")

    def test_fallback_generates_validated_declarations_or_says_what_is_missing(self):
        p = planned("最大化 -(x-2)**2，约束 x <= 1")
        self.assertEqual(p["model"]["kind"], "economy.system")
        solution = call_tool("solve_equilibrium", {"model": p["model"]})
        self.assertEqual(solution["candidate"]["values"]["x"], 1)
        self.assertTrue(p["limitations"])
        self.assertEqual(planned("火星的产业链会怎样？")["status"], "unsupported")
        self.assertEqual(planned("最大化 __import__('os')")["status"], "unsupported")
        self.assertEqual(
            planned("政府只补贴创新部门使用的算力，能否改善数据共享并提高福利？")["recommendation"][
                "id"
            ],
            "plan_research",
        )
        self.assertEqual(
            planned("第3期开始补贴研发算力25%，持续4期")["recommendation"]["id"], "plan_growth"
        )
        self.assertEqual(planned("投入产出")["status"], "handoff")

    def test_model_names_take_priority_over_shared_mechanisms(self):
        for question, expected in (
            (" 投入产出 ", "production_network"),
            ("production network", "production_network"),
            ("碳税", "climate"),
            ("carbon tax", "climate"),
        ):
            draft = planned(question)
            self.assertEqual(draft["status"], "handoff")
            self.assertEqual(draft["recommendation"]["id"], expected)
        broad = planned("growth")
        self.assertEqual(broad["status"], "needs_input")
        self.assertIsNone(broad["model"])
        self.assertEqual(broad["questions"][0]["field"], "model")

    def test_replay_retains_input_and_edits_and_detects_tampering(self):
        args = confirm(planned())
        args["review"]["model"]["parameters"]["alpha"] = 0.2
        record = call_tool("export_ask", args)
        raw = encode_json(record).encode()
        saved = decode_json(raw)
        self.assertEqual(replay(saved)["status"], "reproduced")
        self.assertEqual(
            record["result"]["edits"],
            [{"field": "parameters.alpha", "before": "1/3", "after": "1/5"}],
        )
        self.assertAlmostEqual(record["result"]["rows"][1]["consumption_equivalent"], 0.009674594)
        for key in ("question", "edits", "rows", "compiled", "lifetime_check"):
            changed = decode_json(raw)
            changed["result"][key] = None
            with self.assertRaises(SpecError):
                replay(changed)
        r = record["result"]
        candidate = r["solution"]["candidate"]
        candidate["policy"]["path"][1]["retirement_consumption"] += 1
        self.assertFalse(lifetime.audit(r["model"], candidate)["valid"])

    def test_cli_review_and_report_rendering(self):
        def cli(*args):
            return subprocess.run(
                [sys.executable, "-m", "econspec", "ask", *args],
                check=False,
                cwd=ROOT,
                capture_output=True,
            )

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "draft.json"
            out = path.parent / "study"
            path.write_bytes(cli(PROMPT + "<script>alert(1)</script>").stdout)
            self.assertNotEqual(cli("--draft", path).returncode, 0)
            self.assertNotEqual(cli(PROMPT, "--confirm").returncode, 0)
            run = cli("--draft", path, "--confirm", "--output", out)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(verify_report(out)["verified_files"], 7)
            self.assertNotIn("<script>", (out / "index.html").read_text())
            self.assertTrue(json.loads((out / "review.json").read_bytes())["confirmed"])
            (out / "welfare.csv").write_text("altered")
            with self.assertRaises(SpecError):
                verify_report(out)
