"""Contract and negative tests for source-traceable static models."""

import json
import unittest
from copy import deepcopy
from pathlib import Path

from econspec import SpecError, call_tool, replay
from tests.test_interfaces import cli

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def load(name):
    return json.loads((EXAMPLES / (name + ".json")).read_text(encoding="utf-8"))


def as_static(old):
    goods = old["goods"]
    return {
        "kind": "static.competitive",
        "goods": goods,
        "numeraire": old["numeraire"],
        "resources": {g: sum(a["endowment"][g] for a in old["agents"]) for g in goods},
        "households": [
            {
                "id": a["id"],
                "preferences": {"kind": "cobb_douglas", "shares": a["shares"]},
                "endowment": a["endowment"],
            }
            for a in old["agents"]
        ],
        "firms": [],
        "markets": list(goods),
    }


class StaticContracts(unittest.TestCase):
    def test_old_exchange_reused_exactly(self):
        for name in ("redistribution", "three_goods"):
            old = load(name)
            inputs = {"model": as_static(old)}
            record = call_tool("export_experiment", inputs)
            self.assertEqual(replay(record)["status"], "reproduced")
            response = record["result"]
            solution = response["solution"]
            self.assertEqual(solution, call_tool("solve_equilibrium", {"model": old}))
            self.assertEqual(
                response["compiled"]["reduced_system"], call_tool("compile_model", {"model": old})
            )
            self.assertTrue(
                call_tool(
                    "verify_equilibrium",
                    {
                        **inputs,
                        "prices": solution["prices"],
                        "allocations": solution["allocations"],
                    },
                )["valid"]
            )

    def test_production_and_old_experiments_cli(self):
        for name in ("production", "two_sectors", "data_compute", "three_goods"):
            command = cli("export", f"examples/{name}.json")
            self.assertEqual(command.returncode, 0, command.stderr)
            check = cli("replay", "-", data=command.stdout)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertEqual(json.loads(check.stdout)["status"], "reproduced")
        model = load("production")
        record = call_tool("export_experiment", {"model": model})
        result = record["result"]["solution"]
        candidate = {k: result[k] for k in ("prices", "allocations", "firms")}
        self.assertTrue(call_tool("verify_equilibrium", {"model": model, **candidate})["valid"])
        candidate["allocations"]["worker"]["food"] = "1"
        self.assertFalse(call_tool("verify_equilibrium", {"model": model, **candidate})["valid"])
        with self.assertRaises(SpecError) as ctx:
            call_tool("replay_experiment", {"record": record})
        self.assertEqual(ctx.exception.path, "record.result.solution.allocations.worker.food")

    def test_closure_diagnostics_and_sources(self):
        for model in (load("production"), load("two_sectors"), as_static(load("three_goods"))):
            model["market_sources"] = {model["goods"][0]: "Appendix A"}
            result = call_tool("compile_model", {"model": model})
            d = result["diagnostics"]
            self.assertEqual(d["active_equations"], d["unknowns"])
            self.assertEqual(d["structural_rank"], d["unknowns"])
            equations = {e["id"]: e for e in result["equations"]}
            self.assertEqual(len(equations), len(result["equations"]))
            self.assertFalse(equations[f"market.{d['dropped_market']}"]["used_for_closure"])
            self.assertEqual(equations["market." + model["goods"][0]]["source"], "Appendix A")
            for eq in equations.values():
                self.assertTrue(eq["source"])
                self.assertTrue(set(eq["variables"]) <= result["variables"].keys())

    def test_diagnostics_do_not_assume_existence(self):
        model = load("two_sectors")
        a, b = model["households"]
        a["endowment"]["time"], b["endowment"]["time"] = 10, 0
        a["preferences"]["shares"], b["preferences"]["shares"] = {"food": 1}, {"cloth": 1}
        model["firms"][0]["owners"] = {"a": 1}
        d = call_tool("compile_model", {"model": model})["diagnostics"]
        self.assertEqual(d["structural_rank"], d["unknowns"])
        with self.assertRaisesRegex(SpecError, "sales"):
            call_tool("solve_equilibrium", {"model": model})

    def test_bad_models_pinpointed(self):
        for mutate, path in [
            (lambda m: m.pop("numeraire"), "numeraire"),
            (lambda m: m["firms"][0].pop("owners"), "firms[0].owners"),
            (lambda m: m["firms"][0].update(owners={"worker": "1/2"}), "firms[0].owners"),
            (lambda m: m["firms"][0].update(owners={"stranger": 1}), "firms[0].owners.stranger"),
            (
                lambda m: m["firms"][0]["technology"].update(productivity="$B"),
                "firms[0].technology.productivity",
            ),
            (lambda m: m["firms"][0]["technology"].update(kind="ces"), "firms[0].technology.kind"),
            (
                lambda m: m["firms"][0]["technology"].update(input="unknown"),
                "firms[0].technology.input",
            ),
            (lambda m: m["parameters"]["A"].update(value=-1), "parameters.A.value"),
            (
                lambda m: m["parameters"].update(unused={"domain": "real", "value": 1}),
                "parameters.unused",
            ),
            (
                lambda m: m["households"].append({**deepcopy(m["households"][0]), "id": "b"}),
                "resources.labor",
            ),
            (
                lambda m: m["households"][0]["endowment"].update(extra=1),
                "households[0].endowment.extra",
            ),
            (lambda m: m["markets"].pop(), "markets"),
            (lambda m: m["markets"].append("food"), "markets[2]"),
            (lambda m: m["firms"][0].update(id="worker"), "firms[0].id"),
        ]:
            with self.subTest(path=path):
                model = load("production")
                mutate(model)
                with self.assertRaises(SpecError) as ctx:
                    call_tool("validate_model", {"model": model})
                self.assertEqual(ctx.exception.path, "model." + path)

    def test_parameter_references_survive_export(self):
        model = load("production")
        model["parameters"]["time"] = {"domain": "nonnegative", "value": "4"}
        model["resources"]["labor"] = "$time"
        model["households"][0]["endowment"]["labor"] = "$time"
        response = call_tool("export_experiment", {"model": model})
        self.assertEqual(response["arguments"]["model"], model)
        self.assertEqual(response["result"]["solution"]["prices"]["labor"], "1/2")
        response["arguments"]["model"]["parameters"]["time"]["value"] = "9"
        with self.assertRaises(SpecError):
            replay(response)
