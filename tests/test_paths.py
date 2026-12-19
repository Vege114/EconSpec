"""Dynamic timelines, readable reports, strict record replay and calendar questions."""

import csv
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, replay
from econspec.analysis_report import save_report, verify_report
from econspec.jsonio import decode_json, encode_json
from econspec.path_report import render

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence/v2.0"
QUESTION = "创新算力补贴率为25%，从第3期开始，持续4期，如何影响长期增长率？"
FAMILIES = ("knowledge_growth", "ramsey", "generations")


def example(key):
    return json.loads((ROOT / f"examples/{key}.json").read_bytes())


def draft(q):
    return call_tool("plan_growth", {"question": q})


def run(*args, data=None, error=False):
    result = subprocess.run(
        [sys.executable, "-m", "econspec", *args],
        cwd=ROOT,
        input=data,
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    if result.returncode != (2 if error else 0):
        raise AssertionError(result.stderr or result.stdout[:300])
    return json.loads(result.stderr)["error"] if error else result.stdout


class GrowthQuestions(unittest.TestCase):
    def test_dates_in_both_languages_and_provenance(self):
        cases = (
            QUESTION,
            "２５％的研发算力补贴，第３期起，连续４期，如何影响福利？",
            "What is the effect of a 25% innovation compute subsidy from period 3 for 4 periods on long-run growth?",
            "创新算力补贴率1/4，由当期定额税筹资，第3期生效，实施4期。",
        )
        for question in cases:
            with (
                self.subTest(question=question),
                patch("econspec.knowledge_growth.solve", side_effect=AssertionError),
            ):
                result = draft(question)
                self.assertTrue(result["ready"], result["issues"])
                self.assertEqual(result["status"], "needs_review")
                self.assertEqual(result["model"]["policy"], example("knowledge_growth")["policy"])
                self.assertEqual(result["provenance"]["parameters"]["source"], "example")
                for k in ("rate", "duration", "delay"):
                    self.assertIn(result["provenance"][k]["text"], question)
        for q, kind in (
            ("立即永久实施 25% 创新算力补贴", "permanent"),
            ("立即实施 25% 创新算力补贴，持续 3 期", "temporary"),
            ("创新算力补贴率0.25，第1期起永久实施", "announced"),
            ("0.25 innovation compute subsidy immediately for 3 periods", "temporary"),
        ):
            with self.subTest(kind=kind):
                z = draft(q)
                self.assertTrue(z["ready"], z["issues"])
                self.assertEqual(z["model"]["policy"]["timing"], kind)
                self.assertEqual(
                    "comparison_duration" in z["provenance"], kind in ("announced", "permanent")
                )
        high = draft("创新算力补贴25%，第75期开始，持续4期")
        self.assertEqual(high["model"]["periods"], 80)

    def test_no_silent_rate_timing_or_funding_inference(self):
        for q in (
            "创新算力补贴能否提高福利10%，立即永久实施？",
            "福利提高10%的创新算力补贴，第3期开始，持续4期。",
            "创新算力补贴率25%，第3期开始，持续4期，通过发行国债融资",
            "创新算力补贴率25%，永久，持续4期，立即实施",
            "创新算力补贴率25%，立即实施，福利提高10%？",
            "创新算力补贴率25%，第0期起一直不实施",
            "创新算力补贴立即永久实施，生产弹性30%",
            "创新算力补贴率25%，由当期定额税筹资，永久实施",
            "创新算力补贴率-1%，立即永久实施",
            "创新算力补贴率100%，立即永久实施",
            "创新算力补贴率1/0，立即永久实施",
            "创新算力补贴率1/2，立即实施，持续0期",
            "创新算力补贴率25%，第76期开始，持续4期",
            "25% innovation compute subsidy from period 3 financed by debt for 2 periods",
            "临时创新算力补贴率为25%，第3期开始",
        ):
            with self.subTest(q=q):
                z = draft(q)
                self.assertFalse(z["ready"])
                self.assertTrue(z["issues"])
                self.assertIsNone(z["model"])
        for q in ("", None, "a" * 501):
            with self.assertRaises(SpecError):
                draft(q)
        for question in (
            QUESTION,
            "Can an innovation compute subsidy change the long-run growth rate?",
        ):
            with self.assertRaises(SpecError) as caught:
                call_tool("plan_research", {"question": question})
            self.assertEqual(caught.exception.code, "dynamic_question")

    def test_pipe_reviewed_model_to_cli(self):
        model = run("plan-growth", QUESTION, "--model")
        self.assertEqual(json.loads(model), json.loads(run("plan-growth", QUESTION))["model"])
        self.assertIn("1.7055%", run("paths", "-", data=model))
        bad = run("plan-growth", "补贴创新", "--model", error=True)
        self.assertEqual(bad["code"], "incomplete_plan")
        bad = run("paths", "examples/production.json", error=True)
        self.assertEqual(bad["code"], "unsupported_report")


class PathWorkflows(unittest.TestCase):
    def test_export_and_replay_across_legacy_shell_encoding(self):
        record = subprocess.check_output(
            [
                sys.executable,
                "-m",
                "econspec",
                "paths",
                "examples/knowledge_growth.json",
                "--record",
            ],
            env={**os.environ, "PYTHONIOENCODING": "cp1252"},
            cwd=ROOT,
            timeout=30,
        )
        self.assertIn("知识积累", record.decode("utf-8"))
        self.assertEqual(replay(decode_json(record))["status"], "reproduced")

    def test_large_finite_workforce_survives_json_round_trip(self):
        m = example("generations")
        m["periods"] = 80
        m["parameters"]["population_growth"] = 7939
        record = call_tool("export_experiment", {"model": m})
        n = record["result"]["solution"]["candidate"]["baseline"]["path"][-1]["workers"]
        self.assertGreater(n, 1e308)
        self.assertEqual(replay(decode_json(encode_json(record).encode()))["status"], "reproduced")

    def test_tiny_signed_flows_zeros_and_steady_state_levels(self):
        m = example("ramsey")
        m.update(productivity=[1], baseline_productivity=[1])
        m["parameters"].update(bequest_weight=0, delta="0.9999999999999999")
        record = call_tool("export_experiment", {"model": m})
        for field in ("investment", "saving_rate"):
            for side in ("candidate", "baseline"):
                r = deepcopy(record)
                row = r["result"]["solution"][side]
                self.assertLess(row[field][0], 0)
                row[field][0] *= -1
                with self.subTest(field=field, side=side), self.assertRaises(SpecError) as exc:
                    replay(r)
                self.assertIn(f".{side}.{field}[0]", exc.exception.path)
        m.update(productivity=[1e-6], baseline_productivity=[1e-6])
        m["parameters"].update(alpha=0.8, beta=0.8, sigma=1, delta=1, initial_capital=1e-6)
        record = call_tool("export_experiment", {"model": m})
        self.assertEqual(replay(record)["status"], "reproduced")
        for key in ("capital", "consumption", "output"):
            r = deepcopy(record)
            ss = r["result"]["solution"]["steady_state"]["candidate"]
            self.assertTrue(0 < ss[key] < 1e-13)
            ss[key] = 0
            with self.subTest(key=key), self.assertRaises(SpecError):
                replay(r)
        record["result"]["solution"]["candidate"]["investment"][0] = 1e-14
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "study"
            save_report(target, record)
            with self.assertRaises(SpecError) as exc:
                verify_report(target)
            self.assertEqual(exc.exception.code, "replay_mismatch")

    def test_replay_checks_original_equations_and_differences_on_both_saved_paths(self):
        m = example("ramsey")
        m.update(productivity=["4/3"], baseline_productivity=["4/3"])
        m["parameters"].update(beta=0.75, delta=0, initial_capital=1, sigma=1)
        record = call_tool("export_experiment", {"model": m})
        for side in ("candidate", "baseline"):
            r = deepcopy(record)
            row = r["result"]["solution"][side]
            row["capital"][-1] += 2e-13
            audit = call_tool("verify_ramsey", {"model": m, "candidate": row})
            self.assertFalse(audit["valid"])
            with self.subTest(side=side), self.assertRaises(SpecError) as exc:
                replay(r)
            self.assertEqual(exc.exception.path, f"record.result.solution.{side}")
        record["result"]["solution"]["comparison"]["delta_investment"][0] = 1e-15
        with self.assertRaises(SpecError):
            replay(record)

    def test_open_a_bundled_page_only(self):
        from econspec.server import serve

        with (
            patch("econspec.server.make_server") as make,
            patch("econspec.server.webbrowser.open") as launch,
            patch("builtins.print"),
        ):
            make.return_value.__enter__.return_value.server_port = 8157
            serve(0, open_browser=True, page="paths")
            launch.assert_called_once_with("http://127.0.0.1:8157/paths")
            make.assert_called_once_with(0)
            for name in ("//external", "../docs", "paths.js", "paths?to=external"):
                with self.assertRaises(SpecError):
                    serve(0, open_browser=True, page=name)
            self.assertEqual(launch.call_count, 1)

    def test_rebuild_published_reports(self):
        for key, periods, summary, phrase in (
            ("ramsey", 24, 2, "终端资本"),
            ("generations", 16, 10, "初期退休者"),
            ("knowledge_growth", 96, 6, "平衡增长"),
        ):
            directory = EVIDENCE / key
            with self.subTest(model=key):
                self.assertEqual(verify_report(directory)["verified_files"], 4)
                doc = (directory / "index.html").read_text()
                self.assertIn(phrase, doc)
                self.assertIn("<svg", doc)
                self.assertNotIn("<script", doc)
                self.assertNotIn("Infinity", doc)
                self.assertIn(phrase, run("paths", f"examples/{key}.json"))
                for filename, count in (("comparison.csv", summary), ("paths.csv", periods)):
                    with (directory / filename).open() as stream:
                        self.assertEqual(len(list(csv.DictReader(stream))), count)
        proof = decode_json((EVIDENCE / "tail.json").read_bytes())
        source = call_tool("export_certificate", proof["arguments"])
        for key in ("binding", "source", "library_source", "toolchain", "solution"):
            self.assertEqual(proof["result"][key], source[key])
        self.assertEqual(len(proof["result"]["axioms"]), 29)

    def test_input_and_record_round_trip(self):
        for key in FAMILIES:
            args = {"model": example(key)}
            r = call_tool("export_experiment", args)
            self.assertEqual(replay(decode_json(encode_json(r).encode()))["status"], "reproduced")
            self.assertEqual(
                json.loads(run("paths", f"examples/{key}.json", "--record")),
                json.loads(run("export", f"examples/{key}.json")),
            )
            self.assertEqual(r["result"]["solution"]["status"], "verified")

    def test_perturbations_smaller_than_standard_relative_tolerance(self):
        for key, path in (
            ("knowledge_growth", ("temporary", "tail", "discount_ratio")),
            ("knowledge_growth", ("candidate", "path", 0, "asset_price")),
            ("generations", ("candidate", "comparison", "cohorts", 1, "delta_W")),
        ):
            r = call_tool("export_experiment", {"model": example(key)})
            z = r["result"]["solution"]
            for part in path[:-1]:
                z = z[part]
            z[path[-1]] = math.nextafter(z[path[-1]], math.inf)
            with self.assertRaises(SpecError) as ctx:
                replay(r)
            self.assertEqual(ctx.exception.code, "replay_mismatch")
        m = example("ramsey")
        m["parameters"].update(bequest_weight=0)
        r = call_tool("export_experiment", {"model": m})
        r["result"]["solution"]["candidate"]["capital"][-1] = 1e-15
        with self.assertRaises(SpecError):
            replay(r)

    def test_missing_controls_and_output_integrity(self):
        raw = example("knowledge_growth")
        raw["policy"]["rate"] = "4/5"
        r = call_tool("export_experiment", {"model": raw})
        self.assertEqual(r["result"]["solution"]["comparison_status"], "partial")
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "study"
            save_report(target, r)
            self.assertEqual(verify_report(target)["verified_files"], 4)
            self.assertIn("无法求解", (target / "index.html").read_text())
            with self.assertRaises(SpecError):
                save_report(target, r)
            for name in ("comparison.csv", "paths.csv", "index.html", "record.json"):
                p = target / name
                before = p.read_bytes()
                p.write_bytes(before + b" ")
                with self.assertRaises(SpecError) as caught:
                    verify_report(target)
                self.assertEqual(caught.exception.path, name)
                p.write_bytes(before)
        static = call_tool("run_model", {"model": example("production")})
        with self.assertRaises(SpecError):
            render(static)
        # Actions are restricted to the verified, bundled models.
        fake = deepcopy(r)
        fake["result"]["compiled"]["kind"] = "other"
        with self.assertRaises(SpecError):
            replay(fake)

    def test_short_horizons_and_exact_rates(self):
        raw = example("generations")
        raw["periods"] = 1
        raw["parameters"]["payroll_tax"] = "1/7"
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "report"
            result = json.loads(run("paths", "-", "--output", out, data=json.dumps(raw)))
            self.assertEqual(result["tool"], "run_model")
            self.assertIn("1/7", (out / "index.html").read_text())
            self.assertNotIn("<svg", (out / "index.html").read_text())
            self.assertEqual(json.loads(run("verify-report", out))["verified_files"], 4)
