"""Acceptance tests for a reviewed question, reproducible evidence, and its limits."""

import csv
import json
import unittest
import zipfile
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from econspec import SpecError, call_tool, policy, replay, research
from econspec import data_compute as dc
from econspec.jsonio import decode_json, encode_json
from econspec.research_report import save_study, study_zip, verify_study
from tests.test_interfaces import ROOT, cli


def example(name):
    return json.loads((ROOT / "examples" / f"{name}.json").read_text())


def small_plan():
    plan = example("innovation_study")
    plan.update(rates=[0, 0.25], alternative_elasticities=[])
    return plan


class QuestionTests(unittest.TestCase):
    def test_no_implicit_consent(self):
        draft = call_tool("plan_research", {"question": research.QUESTION})
        self.assertEqual(draft["status"], "needs_confirmation")
        self.assertEqual({q["key"] for q in draft["questions"]}, set(research.ASSUMPTIONS))
        plan = draft["plan"]
        self.assertIs(plan["confirmed"], False)
        self.assertEqual({**plan, "confirmed": True}, example("innovation_study"))
        for consent in (False, 1, "true", None):
            plan["confirmed"] = consent
            for name in ("run_research", "export_research"):
                with self.assertRaises(SpecError) as context:
                    call_tool(name, {"plan": plan})
                self.assertEqual(context.exception.code, "confirmation_required")

    def test_english_and_named_numbers(self):
        question = "Will a 23% subsidy for innovation computing increase data sharing? eta1=1/5, eta2=80%, phi=1 / 10"
        plan = research.plan_research(question)["plan"]
        self.assertEqual(plan["assumptions"]["sharing"], "higher_quantity")
        self.assertEqual(plan["focus_rate"], 0.23)
        self.assertEqual(len(plan["rates"]), 21)
        self.assertEqual(len(plan["alternative_elasticities"]), 1)
        self.assertEqual(
            plan["model"]["parameters"], dc.Parameters(eta1=0.2, eta2=0.8).to_dict()["parameters"]
        )
        q = "在生产数据弹性为0.7、η₂=13/20、φ=0.02%下，创新算力补贴1/4%能否提高福利？"
        plan = research.plan_research(q)["plan"]
        self.assertEqual(plan["focus_rate"], 0.0025)
        self.assertEqual(plan["model"]["parameters"]["eta1"], 0.7)
        self.assertEqual(plan["model"]["parameters"]["phi"], 0.0002)
        self.assertEqual(
            research.plan_research("创新算力补贴，补贴率为1/3")["plan"]["focus_rate"], 1 / 3
        )

    def test_no_silent_fallback_for_unsupported_or_ambiguous_questions(self):
        for text in [
            "资本如何积累？",
            "研发算力补助由所得税提供",
            "同时补贴创新和生产算力",
            "innovation compute subsidy with debt financing",
            "创新算力补贴 10% 和 40%",
            "创新算力补贴100％",
            "创新算力补贴0%",
            "创新算力补贴 beta1=0.2",
            "创新算力补贴 eta1=1/0",
            "创新算力补贴 phi=0.01，φ=0.02",
            "\n创新算力补贴",
            "创新算力补贴" * 100,
        ]:
            with self.subTest(question=text), self.assertRaises(SpecError):
                research.plan_research(text)

    def test_reject_mismatches_and_malformed_grids(self):
        for changes in [
            {"question": "创新算力补贴30%"},
            {"question": "创新算力补贴，phi=3/10"},
            {"rates": [0.01, 0.25]},
            {"rates": [0, 0.25, 0.25]},
            {"rates": [0, 0.25, 1]},
            {"rates": [0, 0.1]},
            {"rates": [0] * 52},
            {"focus_rate": 0},
            {"alternative_elasticities": [{"eta1": 0.65, "eta2": 0.65}]},
            {"assumptions": {**research.ASSUMPTIONS, "financing": "debt"}},
        ]:
            with self.subTest(changes=changes), self.assertRaises(SpecError):
                research.run({**small_plan(), **changes})


class ResearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = call_tool("export_research", {"plan": example("innovation_study")})

    def test_roadmap_question(self):
        result = self.record["result"]
        info = result["summary"]
        self.assertEqual(
            (info["attempted"], info["verified"], info["joint_improvements"]), (60, 60, 14)
        )
        self.assertEqual(result["model"], example("innovation_policy"))
        self.assertEqual(result["answer"]["status"], "witness")
        self.assertEqual(info["positive_rates"], 57)
        self.assertEqual(info["joint_rejections"], 43)
        self.assertEqual(info["undetermined_positive"], 0)
        self.assertEqual(result["claim"]["status"], "counterexample")
        self.assertEqual(result["claim"]["quantifier"], "forall_positive_grid_rates")
        for s in result["series"]:
            self.assertTrue(s["zero_recovery"]["valid"])
            branches = s["branch_checks"]
            self.assertEqual(branches["observed"], ["interior"])
            self.assertEqual(branches["switches"], [])
            minima = branches["minimum_margins"]
            self.assertEqual(len(minima), 5)
            self.assertTrue(all(row["value"] > 0 for row in minima.values()))
            self.assertAlmostEqual(minima["innovation_net_price_ratio"]["value"], 0.05)
            self.assertEqual(minima["innovation_net_price_ratio"]["rate"], 0.95)
            self.assertLess(s["zero_recovery"]["max_difference"], 1e-12)
            self.assertIsNone(s["points"][0]["joint"])
            self.assertEqual(s["points"][0]["tax"], 0)
            for p in s["points"]:
                self.assertLess(p["residual"], 1e-10)
                self.assertEqual(p["tax"], p["subsidy"])
        base, high_innovation, high_production = result["series"]
        current = base["points"][5]
        self.assertAlmostEqual(current["delta_W"], 0.018737381775)
        self.assertAlmostEqual(current["delta_d"], -0.026766244792)
        self.assertFalse(current["joint"])
        self.assertTrue(high_innovation["points"][5]["joint"])
        self.assertTrue(high_production["points"][5]["joint"])
        self.assertLess(high_production["points"][5]["delta_d"], 0)
        (crossing,) = base["crossings"]
        self.assertEqual(crossing["metric"], "delta_W")
        self.assertAlmostEqual(crossing["estimate"], 0.600887691)
        self.assertLessEqual(crossing["width"], research.ROOT_WIDTH)
        for name in ("witness", "counterexample"):
            witness = result[name]
            self.assertTrue(all(c["valid"] for c in witness["checks"].values()))
            model = research.model_file(
                dc.parse_spec(witness["model"]), witness["rate"], result["assumptions"]
            )
            self.assertTrue(
                call_tool("verify_policy", {"model": model, "candidate": witness["policy"]})[
                    "valid"
                ]
            )
        self.assertEqual(
            replay(decode_json(encode_json(self.record).encode()))["status"], "reproduced"
        )

    def test_policy_model_is_portable(self):
        model = example("innovation_policy")
        args = {"model": model}
        self.assertTrue(call_tool("validate_model", args)["valid"])
        out = call_tool("export_experiment", args)
        self.assertEqual(out["result"]["compiled"], self.record["result"]["compiled"])
        self.assertEqual(replay(out)["status"], "reproduced")
        candidate = out["result"]["solution"]["candidate"]
        self.assertTrue(call_tool("verify_policy", {**args, "candidate": candidate})["valid"])
        candidate["tax"] *= 1.5
        self.assertFalse(call_tool("verify_policy", {**args, "candidate": candidate})["valid"])
        with self.assertRaises(SpecError):
            replay(out)

    def test_criterion_can_change_the_answer_without_changing_the_economy(self):
        plan = small_plan()
        plan["model"]["parameters"].update(eta1=0.9, eta2=0.1)
        first = research.run(plan)
        self.assertEqual(first["claim"]["status"], "no_counterexample_in_grid")
        plan["assumptions"]["sharing"] = "higher_quantity"
        second = research.run(plan)
        self.assertEqual(second["claim"]["status"], "counterexample")
        self.assertEqual(first["witness"]["policy"], second["counterexample"]["policy"])

    def test_preserve_failed_points_and_do_not_bridge_missing_evidence(self):
        plan = small_plan()
        plan.update(rates=[0, 0.25, 0.5, 0.9], focus_rate=0.5)
        solve = policy.solve

        def simulate(p, rate):
            if rate == 0.5:
                raise SpecError("numeric_range", "model", "Simulated failure.")
            return solve(p, rate)

        with patch.object(policy, "solve", side_effect=simulate):
            result = research.run(plan)
        self.assertEqual(result["summary"]["unsolved"], 1)
        self.assertEqual(result["series"][0]["crossings"], [])
        self.assertEqual(
            result["series"][0]["branch_checks"]["unresolved_intervals"],
            [{"lower": 0.25, "upper": 0.5}, {"lower": 0.5, "upper": 0.9}],
        )
        self.assertEqual(result["findings"][0]["evidence"], "undetermined")
        self.assertEqual(result["series"][0]["points"][2]["error"]["code"], "numeric_range")

    def test_reject_displaced_coordinates_and_tiny_cash_flow_tampering(self):
        plan = small_plan()
        plan["model"]["parameters"].update(eta2=0.05, chi_c=40, phi=Decimal("1e-70"))
        record = call_tool("export_research", {"plan": plan})
        self.assertEqual(replay(record)["status"], "reproduced")
        data = record["result"]
        z = data["series"][0]["points"][1]["solution"]
        for field in (
            "compute_bill",
            "entry_cost",
            "p_D2",
            "K_c2",
            "delta_N",
            "kappa",
            "tax",
            "subsidy",
        ):
            with (
                self.subTest(key=field),
                patch.dict(z, {field: z[field] * 1000}),
                self.assertRaises(SpecError),
            ):
                replay(record)
        for target, field in [(data, "focus_rate"), (z, "rate"), (z, "government_balance")]:
            with (
                self.subTest(key=field),
                patch.dict(target, {field: target[field] + 1e-15}),
                self.assertRaises(SpecError),
            ):
                replay(record)

    def test_prevent_silent_rounding_before_validation(self):
        with self.assertRaises(SpecError):
            dc.Parameters(theta=Decimal("1.00000000000000000001"))
        model = example("zero_privacy")
        model["parameters"].update(eta1="0.65", eta2="0.65000000000000000001")
        with self.assertRaises(SpecError) as context:
            call_tool("export_certificate", {"model": model})
        self.assertEqual(context.exception.code, "precision_loss")
        p = dc.Parameters(eta2=0.05, chi_c=40)
        candidate = dc.solve(p, "market")
        candidate["p_D2"] *= 10000
        self.assertFalse(dc.verify(p, "market", candidate)["valid"])
        model = example("production")
        model["households"][0]["source"] = Decimal("3.14")
        with self.assertRaises(SpecError):
            call_tool("export_experiment", {"model": model})
        self.assertEqual(
            cli("certificate", "-", data=json.dumps(model, default=float)).returncode, 2
        )


class BundleTests(unittest.TestCase):
    def test_cli_requires_review_and_new_output_directory(self):
        draft = cli("plan", research.QUESTION)
        self.assertEqual(draft.returncode, 0, draft.stderr)
        declined = cli("research", "-", data=draft.stdout)
        self.assertEqual(declined.returncode, 2)
        self.assertEqual(json.loads(declined.stderr)["error"]["code"], "confirmation_required")
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "study"
            run = cli("research", "-", "--confirm", "--output", str(dest), data=draft.stdout)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)["files"], 15)
            checked = cli("verify-study", str(dest))
            self.assertEqual(checked.returncode, 0, checked.stderr)
            self.assertEqual(json.loads(checked.stdout)["proof"], "unchecked")
            again = cli("research", "examples/innovation_study.json", "--output", str(dest))
            self.assertEqual(again.returncode, 2)
            self.assertEqual(json.loads(again.stderr)["error"]["path"], "--output")
            self.assertEqual(cli("replay", str(dest / "study.json")).returncode, 0)
            with (dest / "points.csv").open(encoding="utf-8") as handle:
                points = list(csv.DictReader(handle))
            self.assertEqual(len(points), 60)
            self.assertEqual(sum(p["joint"] == "True" for p in points), 14)
            self.assertTrue(all(p["tax"] == p["subsidy"] for p in points))
            rebuilt = Path(temp) / "rebuilt"
            restored = cli("research", str(dest / "study.json"), "--output", str(rebuilt))
            self.assertEqual(restored.returncode, 0, restored.stderr)
            self.assertEqual(
                (dest / "study.json").read_bytes(), (rebuilt / "study.json").read_bytes()
            )
            bad = json.loads((dest / "study.json").read_text())
            bad["result"]["summary"]["verified"] += 1
            self.assertEqual(cli("research", "-", "--confirm", data=json.dumps(bad)).returncode, 2)

    def test_regenerate_every_file_and_reject_content_edits(self):
        plan = small_plan()
        plan["question"] += "<script>alert(1)</script>"
        record = call_tool("export_research", {"plan": plan})
        with TemporaryDirectory() as temp:
            path = Path(temp) / "out"
            save_study(path, record, check=False)
            self.assertEqual(verify_study(path)["verified_files"], len(list(path.iterdir())))
            html = (path / "index.html").read_text()
            self.assertNotIn("<script>", html)
            self.assertIn("&lt;script&gt;", html)
            for item in path.iterdir():
                if item.name in ("study.json", "proof.json"):
                    raw = json.loads(item.read_text())
                    raw["result"]["source" if item.name == "proof.json" else "focus_rate"] = (
                        "changed"
                    )
                    altered = json.dumps(raw).encode()
                else:
                    altered = b"edited"
                original = item.read_bytes()
                item.write_bytes(altered)
                with self.subTest(file=item.name), self.assertRaises(SpecError):
                    verify_study(path)
                item.write_bytes(original)
            self.assertEqual(verify_study(path)["status"], "reproduced")

    def test_downloaded_zip_and_invalid_contents(self):
        args = {"plan": small_plan(), "check": False}
        with self.assertRaises(SpecError):
            study_zip({**args, "check": "true"})
        with self.assertRaises(SpecError):
            study_zip({**args, "plan": {**small_plan(), "confirmed": False}})
        with self.assertRaises(SpecError):
            study_zip({**args, "output": "/tmp"})
        with TemporaryDirectory() as temp:
            path = Path(temp) / "download.zip"
            path.write_bytes(study_zip(args))
            self.assertEqual(study_zip(args), path.read_bytes())
            self.assertEqual(verify_study(path)["verified_files"], 15)
            check = cli("verify-study", str(path))
            self.assertEqual(check.returncode, 0, check.stderr)
            with zipfile.ZipFile(path, "a") as zf:
                zf.writestr("../extra", "unexpected")
            with self.assertRaises(SpecError):
                verify_study(path)
            self.assertFalse((path.parent / "extra").exists())
            path.write_bytes(b"broken archive")
            with self.assertRaises(SpecError) as ctx:
                verify_study(path)
            self.assertEqual(ctx.exception.code, "invalid_archive")

    def test_unavailable_baseline_does_not_invalidate_other_scenarios(self):
        plan = small_plan()
        plan["model"]["parameters"].update(chi_c=40, eta2=0.001)
        out = call_tool("export_research", {"plan": plan})
        self.assertEqual(out["result"]["answer"]["status"], "undetermined")
        self.assertEqual(out["result"]["claim"]["status"], "undetermined")
        self.assertEqual(out["result"]["summary"]["verified"], 0)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "unresolved"
            save_study(path, out, check=False)
            self.assertEqual(verify_study(path)["summary"]["unsolved"], 2)
        plan["alternative_elasticities"] = [{"eta1": 0.65, "eta2": 0.65}]
        info = research.run(plan)["summary"]
        self.assertEqual((info["verified"], info["unsolved"]), (2, 2))

    def test_maximum_grid_is_replayable(self):
        plan = small_plan()
        plan.update(
            rates=[i / 52 for i in range(51)],
            alternative_elasticities=[{"eta1": i / 10, "eta2": 0.75} for i in range(1, 6)],
        )
        with TemporaryDirectory() as temp:
            path = Path(temp) / "study.zip"
            path.write_bytes(study_zip({"plan": plan, "check": False}))
            result = verify_study(path)
            self.assertEqual(result["summary"]["verified"], 306)
