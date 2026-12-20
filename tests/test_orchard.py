"""Post-freeze savings exercise against a separately authored budget solution."""

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

from econspec import __version__, call_tool, replay
from econspec.jsonio import decode_json
from econspec.static_model import portable

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/evidence/v2.4/orchard"


class SavingsExercise(unittest.TestCase):
    def test_provenance(self):
        registration = json.loads((HERE.parent / "freeze.json").read_bytes())
        self.assertEqual(registration["criteria"]["absolute_tolerance"], 1e-8)
        if __version__ == "2.4.0":
            for f, sha in registration["files"].items():
                self.assertEqual(hashlib.sha256((ROOT / f).read_bytes()).hexdigest(), sha, f)
        manifest = json.loads((HERE / "manifest.json").read_bytes())
        for name, sha in manifest["files"].items():
            self.assertEqual(hashlib.sha256((HERE / name).read_bytes()).hexdigest(), sha, name)

    def test_regimes_and_switch(self):
        ref = json.loads(subprocess.check_output([sys.executable, "-I", "-B", HERE / "control.py"]))
        self.assertEqual(ref, json.loads((HERE / "reference.json").read_bytes()))
        self.assertEqual(
            ref["question_sha256"], hashlib.sha256((HERE / "question.md").read_bytes()).hexdigest()
        )
        models = []
        changes = []
        for key, stem in (("A", "baseline"), ("B", "policy")):
            m = decode_json((HERE / (stem + ".json")).read_bytes())
            r = decode_json((HERE / (stem + "-record.json")).read_bytes())
            self.assertEqual(portable(m), r["arguments"]["model"])
            self.assertEqual(replay(r)["status"], "reproduced")
            solved = call_tool("solve_equilibrium", {"model": m})
            self.assertTrue(solved["checks"]["valid"])
            self.assertFalse(solved["checks"]["optimality_proved"])
            candidate = solved["candidate"]
            oracle = ref["contracts"][key]
            self.assertAlmostEqual(
                float(m["parameters"]["payment"]["value"]), oracle["contract_amount"]
            )
            for n, y in zip(candidate["nodes"], oracle["path"], strict=True):
                self.assertEqual(n["id"], y["year"])
                for a, b in [
                    (n["states"]["deposit"], y["opening_principal"]),
                    (n["values"]["c"], y["consumption"]),
                    (n["values"]["next_deposit"], y["saving"]),
                    (n["multipliers"]["mu_family_floor"], y["multiplier"]),
                    (-n["multipliers"]["mu_family_budget"], y["marginal_utility"]),
                ]:
                    self.assertAlmostEqual(a, b, delta=1e-8)
            welfare = candidate["utilities"]["family"]
            self.assertAlmostEqual(welfare, oracle["welfare"], delta=1e-8)
            self.assertAlmostEqual(
                candidate["nodes"][-1]["values"]["next_deposit"] + 0.35,
                oracle["retirement_consumption"],
                delta=1e-8,
            )
            self.assertEqual(
                [x["node"] for x in solved["checks"]["binding"] if x["multiplier"] > 1e-8],
                oracle["strictly_binding_years"],
            )
            m["parameters"].pop("payment")
            models.append(m)
            changes.append((candidate["nodes"][0]["values"]["c"], welfare))
        self.assertEqual(*models)
        self.assertEqual(ref["B_minus_A"]["slack_to_positive_multiplier_years"], [2])
        for i, field in enumerate(("initial_consumption", "welfare")):
            self.assertAlmostEqual(
                changes[1][i] - changes[0][i], ref["B_minus_A"][field], delta=1e-8
            )
