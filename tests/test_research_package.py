"""Package existing public model examples. No new study is needed for these tests."""

import csv
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import econspec
from econspec import research_package as package
from econspec.model import SpecError

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def load(path):
    return json.loads(path.read_bytes())


def scenario(stem, name=None):
    return {
        "id": name or stem,
        "label": "已发布算例 " + stem,
        "assumptions": ["example"],
        "model": load(EXAMPLES / f"{stem}.json"),
    }


def claim(key, name="cournot", path=None, equation="stationarity.A.x", value="3"):
    return {
        "id": key,
        "statement": "核对公开算例中的给定数值",
        "left": {"scenario": name, "path": path or ["values", "x"]},
        "op": "eq",
        "right": {"value": value},
        "tolerance": "1e-9",
        "assumptions": ["example"],
        "equations": {name: [equation]},
    }


def fixture():
    return {
        "title": "回归测试",
        "question": "已有公开算例的结果能否从输入文件复算？",
        "roles": {"tester": "自动测试"},
        "sources": [
            {"id": "public", "citation": "EconSpec examples", "text": "使用仓库内给定的算例。"}
        ],
        "assumptions": [
            {"id": "example", "statement": "沿用公开模型假设。", "sources": ["public"]}
        ],
        "confirmations": [
            {
                "by": "tester",
                "status": "confirmed",
                "assumptions": ["example"],
                "note": "仅限测试。",
            }
        ],
        "interventions": [],
        "extra_programming": [],
        "limitations": ["算例核对不能证明唯一性。"],
        "scenarios": [scenario("cournot")],
        "claims": [claim("quantity")],
    }


class ResearchPackageTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.base = Path(self.work.name)
        self.study = self.base / "study.json"
        self.bundle = self.base / "bundle"
        self.spec = fixture()

    def write(self):
        self.study.write_text(json.dumps(self.spec, ensure_ascii=False, indent=2), encoding="utf-8")

    def build(self):
        self.write()
        return package.build(self.study, self.bundle)

    def report(self):
        return load(self.bundle / "results.json")

    def refresh_manifest(self):
        (self.bundle / "manifest.json").write_bytes(package._manifest(self.bundle))

    def test_cross_scenario_trace_and_independent_replay(self):
        self.spec["scenarios"].extend(
            [scenario("cournot", "duplicate"), scenario("dynamic_ramsey")]
        )
        paired = self.spec["claims"][0]
        paired["right"] = {"scenario": "duplicate", "path": ["values", "x"]}
        paired["equations"]["duplicate"] = ["stationarity.A.x", "system.price"]
        path = claim(
            "path",
            "dynamic_ramsey",
            ["nodes", 0, "values", "c"],
            {"id": "stationarity.family.c", "node": 0},
            "1.1910318128024897",
        )
        path["equations"]["dynamic_ramsey"].append("stationarity.family.next_k")
        self.spec["claims"].append(path)
        created = self.build()
        self.assertEqual((self.bundle / "study.json").read_bytes(), self.study.read_bytes())
        self.assertEqual(
            load(self.bundle / "models/dynamic_ramsey.json"), self.spec["scenarios"][2]["model"]
        )
        self.assertEqual(created["records"], 3)
        report = self.report()
        self.assertEqual(report["scenarios"][0]["optimality"], "sufficient_if_exact")
        self.assertFalse(report["formal_proof"])
        both, dynamic = report["claims"]
        self.assertEqual(both["status"], "candidate_supported")
        self.assertEqual(both["difference"], "0")
        self.assertEqual(both["right"]["scenario"], "duplicate")
        self.assertEqual(dynamic["evidence"], "first_order_candidate")
        self.assertEqual(dynamic["status"], "candidate_supported")
        self.assertEqual(len(dynamic["equations"][0]["locations"]), 1)
        self.assertEqual(len(dynamic["equations"][1]["locations"]), 12)
        self.assertEqual(dynamic["left"]["root"], "solution.candidate")
        # Verification must use only the package's embedded original.
        self.study.write_text("{}", encoding="utf-8")
        with patch.object(econspec, "replay", wraps=econspec.replay) as replay:
            checked = package.verify(self.bundle, manifest_sha256=created["manifest_sha256"])
            self.assertEqual(replay.call_count, 3)
            self.assertEqual(checked["records_replayed"], 3)
            self.assertEqual(checked["status"], "reproduced")

    def test_declined_or_missing_assumptions_cannot_be_hidden_by_claim(self):
        self.spec["assumptions"].append(
            {"id": "more", "statement": "附加条件", "sources": ["public"]}
        )
        self.spec["scenarios"][0]["assumptions"].append("more")
        self.spec["confirmations"].append(
            {"by": "tester", "assumptions": ["example"], "status": "declined", "note": "更新决定"}
        )
        report = self.build()
        self.assertEqual(report["undetermined"], ["quantity"])
        result = self.report()
        self.assertEqual(result["decisions"], {"example": "declined", "more": "pending"})
        item = result["claims"][0]
        self.assertEqual(item["numeric_status"], "supported")
        self.assertEqual(item["status"], "undetermined")
        self.assertEqual(item["assumptions"], ["example", "more"])
        self.assertEqual(len(item["reasons"]), 2)

    def test_no_selection_when_several_candidates_or_profitable_deviation(self):
        self.spec["scenarios"] = [scenario("multiple"), scenario("deviation")]
        self.spec["claims"] = [
            claim(x, x, equation="stationarity.owner.x", value=0) for x in ("multiple", "deviation")
        ]
        self.build()
        many, deviation = self.report()["scenarios"]
        self.assertEqual(many["evidence"], "multiple_candidates")
        self.assertEqual(len(many["candidates"]), 3)
        self.assertEqual(deviation["evidence"], "profitable_deviation")
        first, second = self.report()["claims"]
        self.assertIsNone(first["left"]["value"])
        self.assertEqual(second["numeric_status"], "supported")
        self.assertEqual([first["status"], second["status"]], ["undetermined"] * 2)
        self.assertEqual(package.verify(self.bundle)["records_replayed"], 2)

    def test_bad_model_and_unresolved_coordinates_are_retained(self):
        broken = scenario("cournot", "broken")
        del broken["model"]["variables"]
        self.spec["scenarios"].append(broken)
        self.spec["claims"] += [
            claim("unavailable", "broken"),
            claim("path", path=["values", "missing"]),
            claim("no_id", equation="missing.equation"),
            claim("object", path=["values"]),
        ]
        outcome = self.build()
        self.assertEqual(outcome["failed_scenarios"], ["broken"])
        self.assertEqual(outcome["undetermined"], ["unavailable", "path", "no_id", "object"])
        broken = self.report()["scenarios"][1]
        self.assertEqual(broken["status"], "error")
        self.assertIsNone(broken["record"])
        self.assertIn("variables", broken["error"]["path"])
        self.assertEqual(package.verify(self.bundle)["records_replayed"], 1)

    def test_nonconverged_system_keeps_replayable_failure_record(self):
        # Existing inconsistent goods-market fixture from test_system.
        trial = scenario("economic_system")
        trial["model"]["equations"][2]["expression"] = "c = A * sqrt(h) + 0.2"
        self.spec["scenarios"] = [trial]
        self.spec["claims"] = [
            claim("failed", "economic_system", ["values", "c"], "stationarity.household.c", 1)
        ]
        self.build()
        report = self.report()
        self.assertEqual(report["scenarios"][0]["status"], "not_converged")
        self.assertEqual(report["claims"][0]["status"], "undetermined")
        self.assertIsNone(report["claims"][0]["left"]["value"])
        self.assertEqual(package.verify(self.bundle)["records_replayed"], 1)

    def test_legacy_exact_solution_and_named_block(self):
        self.spec["scenarios"] = [scenario("three_goods")]
        name = self.spec["scenarios"][0]["model"]["numeraire"]
        self.spec["claims"] = [claim("normalization", "three_goods", ["prices", name], "matrix", 1)]
        self.build()
        item = self.report()["claims"][0]
        self.assertEqual(item["status"], "supported")
        self.assertEqual(item["left"]["root"], "solution")
        self.assertEqual(item["equations"][0]["locations"], [["matrix"]])
        self.assertEqual(package.verify(self.bundle)["records_replayed"], 1)

    def test_numeric_scope_tolerance_and_strict_inequality(self):
        self.spec["scenarios"] = [scenario("generations")]
        checks = []
        for key, op, reference in (
            ("equal", "eq", "12"),
            ("boundary", "gt", "11.999999999"),
            ("less", "lt", "11"),
            ("greater", "gt", "23/2"),
        ):
            item = claim(key, "generations", ["baseline", "path", 0, "output"], "output", reference)
            item["op"] = op
            checks.append(item)
        self.spec["claims"] = checks
        self.build()
        values = self.report()["claims"]
        self.assertEqual(
            [v["status"] for v in values], ["supported", "undetermined", "refuted", "supported"]
        )
        self.assertTrue(all(v["evidence"] == "numerically_verified" for v in values))
        self.assertFalse(any(v["formal_proof"] for v in values))
        self.assertEqual(values[-1]["difference"], "1/2")

    def test_html_escaping_csv_and_original_source(self):
        attack = '</title><script>alert("html")</script>'
        self.spec["title"] = attack
        self.spec["sources"][0]["text"] = attack
        self.spec["claims"][0]["statement"] = "\t=SUM(1,2)"
        self.spec["interventions"].append(attack)
        self.build()
        html = (self.bundle / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<script", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("Content-Security-Policy", html)
        self.assertIn('href="records/cournot.json"', html)
        with (self.bundle / "claims.csv").open(encoding="utf-8", newline="") as stream:
            exported = next(csv.DictReader(stream))
        self.assertEqual(exported["statement"], "'\t=SUM(1,2)")
        self.assertEqual(load(self.bundle / "study.json"), self.spec)

    def test_schema_blocks_traversal_unknown_refs_and_invalid_operands(self):
        original = self.spec
        for where, value in [
            (("scenarios", 0, "id"), "../escape"),
            (("scenarios", 0, "id"), "/tmp/absolute"),
            (("assumptions", 0, "sources"), ["unknown"]),
            (("confirmations", 0, "by"), "absent"),
            (("claims", 0, "left", "path"), [True]),
            (("claims", 0, "left", "path"), [-1, "x"]),
            (("claims", 0, "left"), {"value": 1}),
            (("claims", 0, "op"), "eval"),
            (("claims", 0, "tolerance"), -1),
            (("claims", 0, "right", "value"), True),
            (("claims", 0, "right", "value"), "NaN"),
            (("claims", 0, "equations"), {}),
            (("claims", 0, "equations"), {"cournot": [{"id": "price", "node": True}]}),
            (("claims", 0, "formal_proof"), True),
            (("scenarios",), [original["scenarios"][0]] * 2),
        ]:
            self.spec = deepcopy(original)
            obj = self.spec
            for part in where[:-1]:
                obj = obj[part]
            obj[where[-1]] = value
            with self.subTest(where=where), self.assertRaises(SpecError):
                self.build()
            self.assertFalse(self.bundle.exists())

    def test_archive_ingress_rejects_duplicate_fields_and_nonfinite_values(self):
        for literal in (
            b'{"title":"first","title":"second"}',
            b'{"value":NaN}',
            b'{"value":Infinity}',
        ):
            with self.assertRaises(SpecError):
                package._decode(literal)

    def test_refuse_overwrite_and_unsafe_members(self):
        self.build()
        original = (self.bundle / "manifest.json").read_bytes()
        with self.assertRaises(SpecError):
            self.build()
        self.assertEqual((self.bundle / "manifest.json").read_bytes(), original)
        with self.assertRaises(SpecError):
            package.verify(self.base / "unused" / ".." / "bundle")
        (self.bundle / "untrusted.py").write_text("raise AssertionError", encoding="utf-8")
        with self.assertRaises(SpecError):
            package.verify(self.bundle)

    def test_refuse_symlinks(self):
        self.build()
        member = self.bundle / "models/cournot.json"
        original = self.base / "external.json"
        member.rename(original)
        try:
            member.symlink_to(original)
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaises(SpecError):
            package.verify(self.bundle)
        alias = self.base / "alias"
        alias.symlink_to(self.bundle, target_is_directory=True)
        with self.assertRaises(SpecError):
            package.verify(alias)

    def test_manifests_are_never_used_as_file_paths(self):
        self.build()
        target = self.bundle / "manifest.json"
        data = load(target)
        data["files"]["../../escape"] = {"bytes": 0, "sha256": "0" * 64}
        target.write_bytes(package._json(data))
        with self.assertRaises(SpecError):
            package.verify(self.bundle)
        with self.assertRaises(SpecError):
            package.verify(self.bundle, manifest_sha256="0" * 64)

    def test_tampered_evidence_even_with_recomputed_hashes(self):
        self.build()
        for name in (
            "claims.csv",
            "results.json",
            "index.html",
            "models/cournot.json",
            "records/cournot.json",
            "study.json",
        ):
            with self.subTest(name=name):
                target = self.bundle / name
                saved = target.read_bytes()
                target.write_bytes(saved + b" ")
                with self.assertRaises(SpecError):
                    package.verify(self.bundle)
                self.refresh_manifest()
                with self.assertRaises(SpecError):
                    package.verify(self.bundle)
                target.write_bytes(saved)
                self.refresh_manifest()

    def test_untrusted_record_cannot_choose_tool(self):
        self.build()
        path = self.bundle / "records/cournot.json"
        record = load(path)
        record["tool"] = "check_lean"
        path.write_bytes(package._json(record))
        self.refresh_manifest()
        with (
            patch.object(econspec, "replay", side_effect=AssertionError),
            self.assertRaises(SpecError),
        ):
            package.verify(self.bundle)

    def test_cli_digest_version_and_replay_failure(self):
        self.write()
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(
                package.main(["build", str(self.study), "--output", str(self.bundle)]), 0
            )
        digest = hashlib.sha256((self.bundle / "manifest.json").read_bytes()).hexdigest()
        self.assertEqual(json.loads(out.getvalue())["manifest_sha256"], digest)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(
                package.main(["verify", str(self.bundle), "--manifest-sha256", digest]), 0
            )
        with patch.object(econspec, "__version__", "changed"), self.assertRaises(SpecError):
            package.verify(self.bundle)
        with (
            patch.object(econspec, "replay", return_value={"status": "failed"}),
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(package.main(["verify", str(self.bundle)]), 2)
