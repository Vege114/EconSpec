import json
import unittest
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, catalog, tool_definitions
from econspec.extensions import EXTENSIONS
from econspec.server import _ASSETS

ROOT = Path(__file__).resolve().parents[1]


def ids(**filters):
    return {row["id"] for row in catalog.search(filters)["items"]}


class CatalogTests(unittest.TestCase):
    def test_registry_has_sources_examples_and_published_tool_contracts(self):
        result = catalog.search({})
        self.assertEqual(result["total"], len(ids()))
        self.assertEqual(result["count"], result["total"])
        self.assertIsNone(result["example"])
        self.assertIsNone(result["arguments"])
        self.assertEqual(len(catalog.SCHEMA["properties"]["id"]["enum"]), len(ids()))
        self.assertEqual(catalog.SCHEMA["required"], [])
        self.assertFalse(catalog.SCHEMA["additionalProperties"])
        self.assertEqual(len(catalog._CATALOG["entries"]), len(ids()))
        tools = {row["name"]: row["inputSchema"] for row in tool_definitions()}
        for row in result["items"]:
            with self.subTest(id=row["id"]):
                self.assertRegex(row["id"], r"^[a-z][a-z0-9_]*$")
                self.assertNotIn("inline", row)
                self.assertTrue(row["source"] and row["numeric_scope"] and row["lean_scope"])
                self.assertTrue(row["keywords"] and row["mechanisms"])
                self.assertTrue((ROOT / row["docs"]).is_file(), row["docs"])
                self.assertTrue((ROOT / row["example_file"]).is_file(), row["example_file"])
                if row["web"] is not None:
                    self.assertRegex(row["web"], r"^/[a-z-]*(?:#[a-z0-9_-]+)?$")
                    self.assertIn(row["web"].split("#")[0], _ASSETS)
                self.assertTrue(row["command"].startswith("python3 -m econspec "))
                self.assertEqual(row["id"], catalog.search({"query": row["id"]})["items"][0]["id"])
                single = catalog.search({"id": row["id"]})
                self.assertEqual(single["items"], [row])
                self.assertIsInstance(single["example"], dict)
                if row["example_file"].startswith("examples/"):
                    raw = (ROOT / row["example_file"]).read_text(encoding="utf-8")
                    self.assertEqual(single["example"], json.loads(raw))
                args = single["arguments"]
                schema = tools[row["mcp"]]
                self.assertTrue(
                    set(schema["required"]) <= args.keys() <= schema["properties"].keys()
                )
                if row["category"] == "model":
                    self.assertEqual(row["kind"], single["example"]["kind"])
                    self.assertEqual(args, {"model": single["example"]})
                if row["category"] == "extension":
                    self.assertEqual(row["kind"], args["scenario"]["kind"])
                json.dumps(single, allow_nan=False)

    def test_all_paper_extensions_are_individually_executable(self):
        self.assertEqual(ids(category="extension", paper="xie_wei_li_2026"), set(EXTENSIONS))
        for kind in EXTENSIONS:
            with self.subTest(kind=kind):
                obj = catalog.search({"id": kind})
                self.assertEqual(obj["items"][0]["mcp"], "solve_extension")
                self.assertTrue(call_tool("solve_extension", obj["arguments"]))

    def test_models_including_trade_and_derived_first_order_conditions(self):
        required = {
            "production_network",
            "varieties",
            "factor_trade",
            "compute_trade",
            "economic_system",
            "innovation_policy",
            "households",
            "instrument_mix",
            "production",
            "data_compute",
        }
        self.assertTrue(required <= ids(category="model"))
        for key in ids(category="model"):
            with self.subTest(id=key):
                result = catalog.search({"id": key})
                self.assertTrue(call_tool(result["items"][0]["mcp"], result["arguments"]))

    def test_experiment_shapes_include_wrapped_and_direct_inputs(self):
        study = catalog.search({"id": "innovation_study"})
        self.assertEqual(study["arguments"], {"plan": study["example"]})
        for key in ("policy_portfolio", "income_financing", "policy_regions", "budget_choice"):
            data = catalog.search({"id": key})
            self.assertEqual(data["example"], data["arguments"])
        for key in (
            "transfer",
            "transfer_certificate",
            "privacy_certificate",
            "production_certificate",
        ):
            with self.subTest(id=key):
                obj = catalog.search({"id": key})
                self.assertTrue(call_tool(obj["items"][0]["mcp"], obj["arguments"]))

    def test_language_aliases_and_topic_intersections(self):
        self.assertIn("budget_choice", ids(query="创新补贴的预算约束"))
        self.assertIn("innovation_study", ids(query="我想找创新算力补贴对福利的影响"))
        self.assertIn("innovation_study", ids(query="How do computing subsidies affect welfare?"))
        self.assertIn("production_network", ids(query="投入产出"))
        self.assertIn("varieties", ids(query="ＤＩＸＩＴ–Stiglitz"))
        self.assertIn("factor_trade", ids(query="Heckscher–Ohlin"))
        self.assertIn("households", ids(query="heterogeneous households"))
        self.assertIn("compute_trade", ids(query="如何比较两国的算力贸易"))
        self.assertIn("income_financing", ids(query="data income taxes"))
        self.assertEqual(ids(query="无法识别的xyz123 数据"), set())
        self.assertEqual(ids(query=""), ids())
        self.assertEqual(ids(query="   "), ids())

    def test_paper_source_and_lean_scope_are_distinct(self):
        self.assertEqual(ids(paper="courtault_2014"), {"benchmark_holdout", "benchmark_change"})
        self.assertEqual(ids(paper="korpela_2019"), {"heldout", "heldout_change"})
        self.assertIn("varieties", ids(paper="dixit_stiglitz_1977"))
        self.assertNotIn("innovation_policy", ids(paper="xie_wei_li_2026"))
        selected = ids(proof="lean", mechanism="subsidy", category="model")
        self.assertIn("innovation_policy", selected)
        self.assertNotIn("innovation_policy", ids(proof="none"))
        self.assertIn("resale", ids(proof="lean", category="extension"))
        self.assertIn("舍入", catalog.search({"id": "resale"})["items"][0]["lean_scope"])
        self.assertIn("transfer", ids(solver="exact", mechanism="exchange"))

    def test_facets_count_only_current_intersection_including_zero_counts(self):
        for filters in (
            {},
            {"mechanism": "trade"},
            {"proof": "lean", "paper": "econspec"},
            {"id": "budget_choice", "category": "extension"},
        ):
            result = catalog.search(filters)
            for key, rows in result["facets"].items():
                self.assertEqual(
                    [r["value"] for r in rows], catalog.SCHEMA["properties"][key]["enum"]
                )
                for row in rows:
                    expected = sum(
                        row["value"] in (item["mechanisms"] if key == "mechanism" else [item[key]])
                        for item in result["items"]
                    )
                    self.assertEqual(row["count"], expected)
            self.assertIsNone(result["example"])
            self.assertIsNone(result["arguments"])

    def test_returned_models_and_metadata_do_not_mutate_the_library(self):
        for key in ("production", "resale", "transfer_scan"):
            before = catalog.search({"id": key})
            first = catalog.search({"id": key})
            first["example"].clear()
            first["items"][0]["mechanisms"].clear()
            first["facets"]["proof"].clear()
            self.assertEqual(first["arguments"], before["arguments"])
            first["arguments"].clear()
            self.assertEqual(catalog.search({"id": key}), before)

    def test_user_input_cannot_select_a_path_or_run_a_solver(self):
        with (
            patch.object(Path, "read_text", side_effect=AssertionError),
            patch.object(catalog, "bundled_dir", side_effect=AssertionError),
            patch("econspec.api.call_tool", side_effect=AssertionError),
            patch("econspec.extensions.run_extension", side_effect=AssertionError),
        ):
            self.assertTrue(catalog.search({})["items"])
            self.assertTrue(catalog.search({"query": "budget_choice"})["items"])
            self.assertTrue(catalog.search({"id": "resale"})["arguments"])
            self.assertIsNone(catalog.search({"query": "../examples/production.json"})["example"])
            for spec in (
                {"id": "../examples/production.json"},
                {"id": "/etc/passwd"},
                {"id": "missing"},
                {"path": "catalog.json"},
                {"query": "a\nb"},
                {"query": "X" * 201},
                {"query": 5},
                {"paper": False},
                {"category": "unknown"},
                {"proof": "proved"},
                {"mechanism": []},
                [],
            ):
                with self.subTest(spec=spec), self.assertRaises(SpecError):
                    catalog.search(spec)


class LibraryTools(unittest.TestCase):
    def test_all_bundled_entries_produce_replayable_records(self):
        from econspec.jsonio import decode_json, encode_json
        from econspec.replay import replay

        library = call_tool("search_library", {})
        self.assertEqual({row["id"] for row in library["items"]}, ids())
        for row in library["items"]:
            with self.subTest(example=row["id"]):
                record = call_tool("export_library", {"id": row["id"]})
                self.assertEqual(record["tool"], row["mcp"])
                copy = decode_json(encode_json(record, pretty=True).encode("utf-8"))
                self.assertEqual(replay(copy)["status"], "reproduced")

    def test_search_cannot_supply_tool_or_path(self):
        for payload in [
            {"id": "../examples/production.json"},
            {"id": "cournot", "mcp": "run_research"},
            {"id": "cournot", "model": {}},
            {},
        ]:
            with self.subTest(payload=payload), self.assertRaises(SpecError):
                call_tool("export_library", payload)

    def test_cli_can_filter_extract_and_replay(self):
        import subprocess
        import sys

        from econspec import replay

        def cli(*args):
            return subprocess.run(
                [sys.executable, "-m", "econspec", "library", *args],
                cwd=ROOT,
                check=False,
                capture_output=True,
            )

        hits = json.loads(cli("trade", "--category", "model").stdout)
        self.assertIn("compute_trade", [v["id"] for v in hits["items"]])
        self.assertEqual(
            json.loads(cli("--id", "cournot", "--arguments").stdout)["model"]["kind"],
            "economy.system",
        )
        r = cli("--id", "cournot", "--record")
        self.assertEqual(replay(json.loads(r.stdout))["status"], "reproduced")
        for args in (["--arguments"], ["--record", "--id", "cournot", "--category", "extension"]):
            self.assertNotEqual(cli(*args).returncode, 0)
