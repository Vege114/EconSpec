"""Exercise the installed SDK and the real stdio entry point, without network or API keys."""

import asyncio
import json
import subprocess
import sys
import unittest
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from econspec.api import call_tool, tool_definitions
from econspec.proof import lean_executable

ROOT = Path(__file__).resolve().parents[1]
try:
    HAS_MCP = version("mcp").startswith("2.")
except PackageNotFoundError:
    HAS_MCP = False

if HAS_MCP:
    from mcp import Client, MCPError, StdioServerParameters

    SERVER = StdioServerParameters(
        command=sys.executable, args=["-m", "econspec.mcp_server"], cwd=ROOT
    )


class OptionalDependencyTests(unittest.TestCase):
    def test_without_extra(self):
        run = subprocess.run(
            [sys.executable, "-E", "-S", "-m", "econspec.mcp_server"],
            cwd=ROOT,
            check=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(run.stdout, "")
        self.assertIn(".[mcp]", run.stderr)


@unittest.skipUnless(HAS_MCP, "Install .[mcp] to run the stdio integration tests.")
class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_multi_scenario_delivery(self):
        def sample(name):
            return json.loads((ROOT / "docs/delivery" / f"{name}.json").read_bytes())

        async with asyncio.timeout(30), Client(SERVER) as client:
            task = sample("task")
            guide = await client.call_tool("delivery_instructions", {"task": task})
            self.assertIn(task["prompt"], guide.structured_content["instructions"])
            result = await client.call_tool("build_delivery", sample("plan"))
            check = await client.call_tool(
                "verify_delivery",
                {
                    "delivery": result.structured_content,
                    "task": task,
                    "expected": sample("receipt"),
                },
            )
            self.assertFalse(check.is_error)
            self.assertTrue(check.structured_content["receipt_checked"])
            self.assertEqual(set(check.structured_content["records"]), {"base", "alt"})

    async def test_reviewed_ask_round_trip(self):
        async with asyncio.timeout(45), Client(SERVER) as client:
            question = "养老金缴费率从 10% 提高到 15%，哪一代受益？"
            draft = (await client.call_tool("ask", {"question": question})).structured_content
            self.assertEqual(draft["status"], "needs_confirmation")
            review = {k: draft[k] for k in ("model", "assumptions")}
            review["confirmed"] = True
            args = {"question": question, "review": review}
            record = (await client.call_tool("export_ask", args)).structured_content
            self.assertTrue(record["result"]["lifetime_check"]["valid"])
            check = await client.call_tool("replay_experiment", {"record": record})
            self.assertEqual(check.structured_content["status"], "reproduced")

    async def test_review_timed_subsidy_before_solving(self):
        async with asyncio.timeout(45), Client(SERVER) as client:

            async def draft(q):
                result = await client.call_tool("plan_growth", {"question": q})
                return result.structured_content

            self.assertFalse((await draft("创新算力补贴，能否提高增长率10%？"))["ready"])
            result = await draft("从第3期开始，创新算力补贴率25%，持续4期")
            self.assertTrue(result["ready"])
            solution = (
                await client.call_tool("solve_equilibrium", {"model": result["model"]})
            ).structured_content
            self.assertEqual(solution["candidate"]["tail"]["start"], 7)
            self.assertEqual(
                solution["candidate"]["long_run_growth"], solution["baseline"]["long_run_growth"]
            )

    async def test_uniform_boxes_and_fiscal_lean_exports(self):
        spec = json.loads((ROOT / "examples/policy_box.json").read_bytes())
        spec["boxes"] = spec["boxes"][:1]
        async with asyncio.timeout(60), Client(SERVER) as client:
            record = (await client.call_tool("export_box", spec)).structured_content
            self.assertEqual(record["result"]["regions"][0]["status"], "joint_failure")
            for check in ("verify_box", "audit_box"):
                report = (
                    await client.call_tool(check, {"spec": spec, "certificate": record["result"]})
                ).structured_content
                self.assertTrue(report["valid"])
            replayed = (
                await client.call_tool("replay_experiment", {"record": record})
            ).structured_content
            self.assertEqual(replayed["status"], "reproduced")
            mix = json.loads((ROOT / "examples/instrument_mix.json").read_bytes())
            for tool, args, library in (
                ("export_cover", {"spec": spec}, "PolicyCover"),
                ("export_certificate", {"model": mix}, "InstrumentMix"),
                (
                    "export_certificate",
                    {"model": json.loads((ROOT / "examples/knowledge_growth.json").read_bytes())},
                    "KnowledgeGrowth",
                ),
            ):
                result = (await client.call_tool(tool, args)).structured_content
                self.assertEqual(result["library"], library)
                self.assertEqual(result["status"], "unchecked")

    async def test_archived_trials_and_scoring(self):
        async with asyncio.timeout(45), Client(SERVER) as client:
            question = await client.call_tool("trial_brief", {})
            self.assertIn("Six economics problems", question.structured_content["questions"])
            blank = await client.call_tool("score_trial", {"submission": {}})
            self.assertEqual(blank.structured_content["totals"]["abstentions"], 12)
            result = await client.call_tool("run_trials", {})
            self.assertEqual(result.structured_content["totals"]["tasks"], 36)

    async def test_library_with_live_example_and_proof_scope(self):
        async with asyncio.timeout(45), Client(SERVER) as client:
            result = await client.call_tool(
                "search_library", {"query": "Dixit Stiglitz", "category": "model"}
            )
            self.assertIn("varieties", [r["id"] for r in result.structured_content["items"]])
            record = (
                await client.call_tool("export_library", {"id": "cournot"})
            ).structured_content
            result = await client.call_tool("replay_experiment", {"record": record})
            self.assertEqual(result.structured_content["status"], "reproduced")

    async def test_dynamic_proposition(self):
        spec = json.loads((ROOT / "examples/pension_claim.json").read_text())
        async with asyncio.timeout(45), Client(SERVER) as client:
            outcome = await client.call_tool("export_proposition", spec)
            self.assertFalse(outcome.is_error)
            record = outcome.structured_content
            self.assertEqual(record["result"]["status"], "counterexample")
            checked = await client.call_tool("replay_experiment", {"record": record})
            self.assertEqual(checked.structured_content["status"], "reproduced")

    async def test_custom_and_template_equilibria(self):
        async with asyncio.timeout(45), Client(SERVER) as client:
            for stem, verifier in (
                ("knowledge_growth", "verify_knowledge_growth"),
                ("generations", "verify_olg"),
                ("automation", "verify_automation"),
                ("new_keynesian", "verify_new_keynesian"),
                ("melitz", "verify_melitz"),
                ("dynamic_ramsey", "verify_dynamic"),
                ("rbc", "verify_dynamic"),
                ("fiscal_growth", "verify_dynamic"),
                ("aiyagari", "verify_aiyagari"),
                ("solow", "verify_solow"),
                ("romer", "verify_romer"),
                ("climate", "verify_climate"),
                ("ramsey", "verify_ramsey"),
                ("economic_system", "verify_system"),
                ("cournot", "verify_system"),
                ("production_network", "verify_network"),
                ("factor_trade", "verify_factor_trade"),
                ("compute_trade", "verify_trade"),
                ("varieties", "verify_varieties"),
            ):
                model = json.loads((ROOT / f"examples/{stem}.json").read_text())
                record = (
                    await client.call_tool("export_experiment", {"model": model})
                ).structured_content
                solution = record["result"]["solution"]
                check = await client.call_tool(
                    verifier, {"model": model, "candidate": solution["candidate"]}
                )
                self.assertTrue(check.structured_content["valid"])
                replay = await client.call_tool("replay_experiment", {"record": record})
                self.assertEqual(replay.structured_content["status"], "reproduced")
            bad = json.loads((ROOT / "examples/cournot.json").read_text())
            bad["agents"][0]["objective"] = "sys.exit()"
            error = await client.call_tool("compile_model", {"model": bad})
            self.assertTrue(error.is_error)
            self.assertEqual(error.structured_content["error"]["code"], "invalid_expression")

    async def test_policy_mix_and_distribution(self):
        async with asyncio.timeout(45), Client(SERVER) as client:
            draft = (
                await client.call_tool(
                    "plan_policies",
                    {"question": "创新算力补贴25%，数据采购补贴5%，比较组合与分别实施和无政策。"},
                )
            ).structured_content
            self.assertTrue(draft["ready"])
            result = await client.call_tool("compare_portfolio", draft["spec"])
            self.assertEqual(result.structured_content["summary"]["verified"], 4)
            for example, verifier in (
                ("instrument_mix", "verify_instruments"),
                ("households", "verify_incidence"),
            ):
                model = json.loads((ROOT / f"examples/{example}.json").read_text())
                record = (
                    await client.call_tool("export_experiment", {"model": model})
                ).structured_content
                solution = record["result"]["solution"]
                check = await client.call_tool(
                    verifier, {"model": model, "candidate": solution["candidate"]}
                )
                self.assertTrue(check.structured_content["valid"])
                if example == "instrument_mix":
                    plan = await client.call_tool(
                        "verify_constrained_planner",
                        {"model": model, "candidate": solution["planner"]},
                    )
                    self.assertTrue(plan.structured_content["valid"])
                    model["data_income_tax"] = 0
                    outcome = await client.call_tool("finance_policy", {"model": model, "steps": 6})
                    self.assertEqual(outcome.structured_content["summary"]["schedules"], 1)

    async def test_grid_and_budget_analyses(self):
        async with asyncio.timeout(45), Client(SERVER) as client:
            for tool, path in (
                ("export_regions", "policy_regions"),
                ("export_choice", "budget_choice"),
                ("export_estimation", "estimation"),
            ):
                spec = json.loads((ROOT / f"examples/{path}.json").read_text())
                if "axes" in spec:
                    for axis in spec["axes"]:
                        axis["values"] = [0.2, 0.8]
                expected = call_tool(tool, spec)
                record = (await client.call_tool(tool, spec)).structured_content
                self.assertEqual(record, expected)
                check = await client.call_tool("replay_experiment", {"record": record})
                self.assertEqual(check.structured_content["status"], "reproduced")

    async def test_research_requires_consent_and_exports_verified_evidence(self):
        async with asyncio.timeout(45), Client(SERVER) as client:
            draft = await client.call_tool(
                "plan_research", {"question": "创新部门的算力补贴为 25%，能否改善共享和福利？"}
            )
            self.assertFalse(draft.is_error, draft.content)
            plan = draft.structured_content["plan"]
            rejected = await client.call_tool("export_research", {"plan": plan})
            self.assertTrue(rejected.is_error)
            self.assertEqual(rejected.structured_content["error"]["code"], "confirmation_required")
            plan.update(confirmed=True, rates=[0, 0.25, 0.9])
            exported = await client.call_tool("export_research", {"plan": plan})
            self.assertFalse(exported.is_error, exported.content)
            record = exported.structured_content
            summary = record["result"]["summary"]
            self.assertEqual((summary["verified"], summary["unsolved"]), (9, 0))
            self.assertEqual(record["result"]["claim"]["status"], "counterexample")
            model = record["result"]["model"]
            row = record["result"]["series"][0]["points"][1]["solution"]
            checked = await client.call_tool("verify_policy", {"model": model, "candidate": row})
            self.assertTrue(checked.structured_content["valid"])
            replayed = await client.call_tool("replay_experiment", {"record": record})
            self.assertEqual(replayed.structured_content["status"], "reproduced")
            proof = await client.call_tool("export_fiscal_lean", {})
            self.assertEqual(proof.structured_content["status"], "unchecked")

    async def test_declarative_experiment(self):
        async with asyncio.timeout(30), Client(SERVER) as client:
            model = json.loads((ROOT / "examples/production.json").read_text())
            exported = await client.call_tool("export_experiment", {"model": model})
            record = exported.structured_content
            self.assertEqual(record["result"]["solution"]["firms"]["farm"]["profit"], "1")
            checked = await client.call_tool("replay_experiment", {"record": record})
            self.assertEqual(checked.structured_content["status"], "reproduced")
            model["firms"][0].pop("owners")
            invalid = await client.call_tool("validate_model", {"model": model})
            self.assertTrue(invalid.is_error)
            self.assertEqual(invalid.structured_content["error"]["path"], "model.firms[0].owners")

    async def test_paper_workflow(self):
        async with asyncio.timeout(120), Client(SERVER) as client:

            async def run(name, args):
                response = await client.call_tool(name, args)
                self.assertFalse(response.is_error, response.content)
                self.assertEqual(json.loads(response.content[0].text), response.structured_content)
                return response.structured_content

            inputs = await run("data_compute_example", {})
            result = await run("solve_equilibrium", inputs)
            self.assertEqual(result, call_tool("solve_equilibrium", inputs))
            self.assertAlmostEqual(result["market"]["W"], 1.697383891146366)
            checked = await run(
                "verify_data_compute", {**inputs, "regime": "market", "candidate": result["market"]}
            )
            self.assertTrue(checked["valid"])
            grid = await run(
                "scan_data_compute", {**inputs, "parameter": "eta1", "values": ["1/2", "13/20"]}
            )
            self.assertAlmostEqual(grid["points"][1]["planner"]["W"], result["planner"]["W"])
            extra = await run(
                "solve_extension", {"scenario": {**inputs, "kind": "resale", "settings": {}}}
            )
            self.assertAlmostEqual(extra["mixed"]["W"], 1.18707778)
            tables = await run("reproduce_paper", {"section": "tables"})
            self.assertEqual(tables["tables"]["3"]["matched"], 20)
            if lean_executable():
                proof = await run("check_paper_lean", {})
                self.assertEqual(proof["status"], "checked")
                self.assertIn("EconSpec.DataCompute.mixed_incompatible", proof["axioms"])
                self.assertIn("EconSpec.DataCompute.zero_privacy", proof["axioms"])
            rejected = await client.call_tool("check_paper_lean", {"source": "#eval 2"})
            self.assertTrue(rejected.is_error)

    async def test_discovery_and_exact_solution(self):
        async with asyncio.timeout(30), Client(SERVER) as client:
            listed = (await client.list_tools()).tools
            expected = tool_definitions()
            self.assertEqual([t.name for t in listed], [t["name"] for t in expected])
            for tool, spec in zip(listed, expected, strict=True):
                self.assertEqual(tool.input_schema, spec["inputSchema"])
                self.assertEqual(tool.description, spec["description"])
                self.assertTrue(tool.annotations.read_only_hint)
                self.assertFalse(tool.annotations.open_world_hint)

            model = {
                "goods": ["x", "y"],
                "numeraire": "y",
                "agents": [
                    {
                        "id": "甲",
                        "shares": {"x": "7/10", "y": "0.3"},
                        "endowment": {"x": 5, "y": 7},
                    },
                    {
                        "id": "乙",
                        "shares": {"x": "0.3", "y": "0.7"},
                        "endowment": {"x": 5, "y": 3},
                    },
                ],
            }
            result = await client.call_tool("solve_equilibrium", {"model": model})
            self.assertFalse(result.is_error)
            solution = result.structured_content
            self.assertEqual(solution, json.loads(result.content[0].text))
            self.assertEqual(solution, call_tool("solve_equilibrium", {"model": model}))
            self.assertEqual(solution["prices"], {"x": "29/25", "y": "1"})

            candidate = {
                "model": model,
                "prices": solution["prices"],
                "allocations": solution["allocations"],
            }
            verified = await client.call_tool("verify_equilibrium", candidate)
            self.assertFalse(verified.is_error)
            self.assertTrue(verified.structured_content["valid"])
            # A check that rejects a candidate still counts as a successful tool call.
            candidate["prices"]["x"] = "1"
            rejected = await client.call_tool("verify_equilibrium", candidate)
            self.assertFalse(rejected.is_error)
            self.assertFalse(rejected.structured_content["valid"])

    async def test_legacy_client_recovers_from_invalid_calls(self):
        async with asyncio.timeout(30), Client(SERVER, mode="legacy") as client:
            with self.assertRaises(MCPError) as err:
                await client.call_tool("not_an_econspec_tool", {})
            self.assertEqual(err.exception.code, -32602)
            invalid = await client.call_tool("solve_equilibrium", {"model": "model.json"})
            self.assertTrue(invalid.is_error)
            self.assertEqual(json.loads(invalid.content[0].text), invalid.structured_content)
            error = invalid.structured_content["error"]
            self.assertEqual(error["code"], "expected_object")
            self.assertEqual(error["path"], "model")
            self.assertTrue(error["message"])
            example = await client.call_tool("example_model", {})
            self.assertFalse(example.is_error)
            self.assertEqual(example.structured_content, call_tool("example_model", {}))

    async def test_research_workflow(self):
        async with asyncio.timeout(30), Client(SERVER) as client:

            async def run(name, arguments):
                result = await client.call_tool(name, arguments)
                self.assertFalse(result.is_error, result.content)
                self.assertEqual(result.structured_content, json.loads(result.content[0].text))
                return result.structured_content

            scenario = await run("example_model", {})
            model = {"model": scenario["model"]}
            self.assertTrue((await run("validate_model", model))["valid"])
            compiled = await run("compile_model", model)
            self.assertEqual(compiled["numeraire"], "y")
            experiment = await run("counterfactual", scenario)
            self.assertEqual(experiment["after"]["prices"]["x"], "29/25")
            route = {k: v for k, v in scenario["transfer"].items() if k != "amount"}
            sweep = await run(
                "comparative_statics", {**model, "transfer": route, "amounts": [0, 1, 2]}
            )
            self.assertEqual(sweep["points"][-1]["prices"], experiment["after"]["prices"])
            search = {
                **scenario,
                "claim": {"effect": "increases", "when": "any"},
                "grid": ["0.2", "0.5", "0.8"],
            }
            counterexample = await run("search_counterexample", search)
            self.assertEqual(counterexample["witness"]["after"]["prices"]["x"], "19/25")
            search["claim"]["when"] = "recipient_share_higher"
            conditional = await run("search_counterexample", search)
            self.assertEqual(conditional["status"], "no_counterexample_in_grid")
            self.assertIsNone(conditional["witness"])
            proof = await run("export_lean", scenario)
            self.assertEqual(proof["status"], "unchecked")
            self.assertIn("29/25", proof["source"])

    @unittest.skipUnless(lean_executable(), "Install Lean 4.24.0 to exercise the MCP checker.")
    async def test_lean_checks_trusted_numeric_instance_only(self):
        async with asyncio.timeout(90), Client(SERVER) as client:
            args = call_tool("example_model", {})
            invalid = await client.call_tool("check_lean", {**args, "source": "arbitrary"})
            self.assertTrue(invalid.is_error)
            self.assertEqual(invalid.structured_content["error"]["code"], "unexpected_field")
            proof = await client.call_tool("check_lean", args)
            self.assertFalse(proof.is_error, proof.content)
            self.assertEqual(proof.structured_content["status"], "checked")
            self.assertEqual(
                proof.structured_content["source"], call_tool("export_lean", args)["source"]
            )
