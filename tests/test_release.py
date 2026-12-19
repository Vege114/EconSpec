"""Version and evidence contracts that should also hold in the source distribution."""

import json
import re
import tomllib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import econspec
from econspec.jsonio import decode_json
from econspec.proof import lean_executable
from econspec.research_report import verify_study

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence"
STUDY = EVIDENCE / "v1.0"


class PublishedEvidence(unittest.TestCase):
    def test_entry_guides_and_linked_local_resources_are_in_the_source_tree(self):
        for name in ("README.md", "README.en.md", "docs/guide.md"):
            path = ROOT / name
            text = path.read_text(encoding="utf-8")
            if name.startswith("README"):
                self.assertIn(econspec.__version__, text)
            for link in re.findall(r"\]\(([^)]+)\)", text):
                target = link.partition("#")[0]
                if target and "://" not in target:
                    with self.subTest(name=name, link=link):
                        self.assertTrue((path.parent / target).exists())

    def test_release_metadata(self):
        version = econspec.__version__
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        self.assertEqual(project["version"], version)
        self.assertIn(f"## v{version}", (ROOT / "CHANGELOG.md").read_text())
        for name in ("index.html", "paper.html"):
            self.assertIn(version, (ROOT / "econspec/static" / name).read_text())

    def test_archived_numerical_evidence(self):
        for rel in (
            "v0.3/heldout.json",
            "v0.3/heldout_change.json",
            "v0.7/benchmark.json",
            "v1.0/study.json",
            "v1.3/economic_system.json",
            "v1.3/cournot.json",
            "v1.3/production_network.json",
            "v1.3/factor_trade.json",
            "v1.3/compute_trade.json",
            "v1.3/varieties.json",
        ):
            with self.subTest(path=rel):
                record = decode_json((EVIDENCE / rel).read_bytes())
                self.assertEqual(econspec.replay(record)["status"], "reproduced")
        data = json.loads((STUDY / "study.json").read_text())["result"]
        self.assertEqual(data["summary"]["verified"], 60)
        self.assertEqual(
            [sum(p["joint"] is True for p in s["points"]) for s in data["series"]], [0, 8, 6]
        )
        for k in ("delta_d", "delta_W", "gap_gain"):
            svg = ET.parse(STUDY / (k + ".svg"))
            self.assertEqual(len(svg.findall(".//{http://www.w3.org/2000/svg}circle")), 60)

    def test_published_theorems_match_the_installed_sources(self):
        proof = json.loads((STUDY / "proof.json").read_text())["result"]
        self.assertEqual(proof["status"], "checked")
        original = econspec.call_tool("export_fiscal_lean", {})
        for field in ("source", "toolchain", "binding"):
            self.assertEqual(proof[field], original[field])
        self.assertEqual((STUDY / "Fiscal.lean").read_text(), original["source"])
        self.assertEqual((STUDY / "lean-toolchain").read_text().strip(), original["toolchain"])

    @unittest.skipUnless(lean_executable(), "Install Lean 4.24.0 for full published study replay.")
    def test_check_every_published_file(self):
        result = verify_study(STUDY)
        self.assertEqual(result["status"], "reproduced")
        self.assertEqual(result["proof"], "checked")
        self.assertEqual(result["verified_files"], 15)
