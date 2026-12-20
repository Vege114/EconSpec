"""Target-free paper translation and independently auditable Solow predictions."""

import json
from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from econspec import SpecError, call_tool, replay, solow
from tools import translate_shaaf as tr

ROOT = Path(__file__).resolve().parents[1]


def example():
    return json.loads((ROOT / "examples/solow.json").read_bytes())


class SavingAndConsumption(TestCase):
    def test_inputs_and_continuous_benchmark(self):
        spec = example()
        result = call_tool("solve_equilibrium", {"model": spec})
        self.assertTrue(result["checks"]["valid"])
        c = result["candidate"]
        self.assertEqual(c["steady"]["baseline"]["k_star"], 25)
        self.assertEqual(c["steady"]["policy"]["k_star"], 49)
        self.assertEqual(c["steady"]["baseline"]["k_golden"], 25)
        self.assertAlmostEqual(c["comparison"]["c_star"], -0.4)
        self.assertEqual(c["comparison"]["y_star"], 2)
        for i, case in [(25, "baseline"), (49, "policy")]:
            self.assertEqual(c["rows"][i][case]["growth"], 0)
            self.assertIsNone(c["rows"][0][case]["growth"])
        self.assertEqual(len(call_tool("compile_model", {"model": spec})["equations"]), 9)
        with patch.object(solow, "_allocate", side_effect=AssertionError):
            self.assertTrue(call_tool("verify_solow", {"model": spec, "candidate": c})["valid"])

    def test_known_dilution_and_iterated_steady(self):
        spec = example()
        spec.pop("sources")
        spec["parameters"].update(
            population_growth=".03",
            efficiency_growth=".02",
            productivity="1.1",
            alpha="1/3",
            depreciation=".17",
            baseline_saving_rate=".15",
            saving_rate=1,
        )
        spec["capital"] = [0, "1/5", 1, 3]
        r = call_tool("solve_equilibrium", {"model": spec})
        for case, rate in (("baseline", 0.15), ("policy", 1.0)):
            k = 1.0
            for _ in range(300):
                k = (0.83 * k + rate * 1.1 * k ** (1 / 3)) / (1.03 * 1.02)
            self.assertAlmostEqual(k, r["candidate"]["steady"][case]["k_star"], places=10)
            z = r["candidate"]["rows"][1][case]
            self.assertAlmostEqual(0.2 * (1 + z["growth"]), z["next_capital"])
        self.assertEqual(r["candidate"]["steady"]["policy"]["c_star"], 0.0)

    def test_mutations_and_record(self):
        spec = example()
        r = call_tool("export_experiment", {"model": spec})
        self.assertEqual(replay(r)["status"], "reproduced")
        for path in [
            ("comparison", "k_star"),
            ("rows", 3, "sustainable"),
            ("rows", 0, "policy", "growth"),
            ("rows", 8, "baseline", "next_capital"),
            ("steady", "policy", "k_golden"),
            ("steady", "baseline", "k_star"),
        ]:
            c = deepcopy(r["result"]["solution"]["candidate"])
            x = c
            for k in path[:-1]:
                x = x[k]
            x[path[-1]] = 0 if x[path[-1]] is None else x[path[-1]] + 1
            with self.subTest(path=path):
                self.assertFalse(solow.verify(solow.parse(spec), c)["valid"])
        r["result"]["solution"]["candidate"]["steady"]["policy"]["c_star"] += 1e-14
        with self.assertRaises(SpecError):
            replay(r)
        for name, bad in (
            ("alpha", 1),
            ("productivity", False),
            ("saving_rate", 0),
            ("population_growth", -1),
            ("baseline_saving_rate", 1.01),
            ("alpha", "0.99999999999999"),
        ):
            raw = example()
            raw["parameters"][name] = bad
            with self.subTest(name=name), self.assertRaises(SpecError):
                solow.solve(solow.parse(raw))
        for bad in ([], [0, 0], [1, 0], [0] * 202, [-1, 1]):
            with self.assertRaises(SpecError):
                solow.parse({**spec, "capital": bad})

    def test_frozen_translation_and_no_access_to_targets(self):
        data, criteria = tr.read_inputs()
        self.assertEqual(tr.translate(data), example())
        read = Path.read_bytes
        with patch.object(
            Path,
            "read_bytes",
            lambda p: (
                read(p)
                if p.name in ("freeze.json", "input-map.json")
                else self.fail(f"Unexpected read of {p.name}.")
            ),
        ):
            fresh = tr.prepare()
        for key, value in fresh.items():
            self.assertEqual(tr.encoded(value), (tr.EVIDENCE / "prepared" / key).read_bytes())
        self.assertLess(fresh["cross-check.json"]["control"]["max_absolute_error"], 1e-12)
        self.assertEqual(fresh["cross-check.json"]["choices"]["calibrated_to_targets"], [])
        variant = deepcopy(fresh["prediction.json"])
        variant["rows"][0]["Gk2"] = 0
        with self.assertRaises(ValueError):
            tr.compare_control(variant, fresh["independent.json"], criteria)
        data["equations"][0]["printed"] = "y=k"
        with self.assertRaises(ValueError):
            tr.translate(data)
