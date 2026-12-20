"""Only the hand-authored public syntax samples. No trial content is loaded."""

import hashlib
import json
import re
import unittest
from pathlib import PurePosixPath
from unittest.mock import patch

from econspec import call_tool, tool_definitions
from econspec.records import make_record
from tools.trial_manual import build_manual, manual_digest, manual_manifest

PINNED = {
    "A": "fab45eb5e1a5153889688acbe8a3051bb17627cb725cf97175e694ef76be5355",
    "B": "b27d318bde88ee67a0bbe78a9aa43e5b78613a4a13b047d95175f9cf99a73f78",
    "C": "4f7943bc94749dcb8ca7e40c273e172c2ae7733c78a431c706d977c7fd6057f9",
}


class TrialManualTests(unittest.TestCase):
    def test_arm_boundaries_and_fresh_snapshots(self):
        self.assertEqual(build_manual("A")[0], {})
        b, before = build_manual("B")
        c, _ = build_manual("C")
        self.assertEqual({k: v for k, v in c.items() if k in b}, b)
        self.assertEqual(c.keys() - b.keys(), {"checks/independent.md", "checks/lean.md"})
        self.assertNotIn("lean_request", "".join(b.values()))
        self.assertIn("lean_request", c["checks/lean.md"])
        self.assertIn("independent_method", c["checks/independent.md"])
        b["index.md"] += "\n"
        self.assertNotEqual(manual_digest(b), before)
        self.assertEqual(build_manual("B")[1], before)
        self.assertEqual(build_manual("B")[0]["index.md"], c["index.md"])
        for bad in ("", "a", "BC", "../B", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                build_manual(bad)

    def test_manifest_recomputed_from_delivered_bytes(self):
        for arm, expected in PINNED.items():
            docs, hashed = build_manual(arm)
            self.assertEqual(hashed, expected)
            backwards = dict(reversed(list(docs.items())))
            self.assertEqual(manual_digest(backwards), expected)
            rows = manual_manifest(backwards)["files"]
            self.assertEqual([r["path"] for r in rows], sorted(docs))
            for row in rows:
                encoded = docs[row["path"]].encode("utf-8")
                self.assertEqual(len(encoded), row["bytes"])
                self.assertEqual(hashlib.sha256(encoded).hexdigest(), row["sha256"])
            data = json.dumps(
                {"schema": "econspec.trial.manual.v1", "files": rows},
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            self.assertEqual(hashlib.sha256(data.encode()).hexdigest(), expected)

    def test_offline_build_and_single_page_text(self):
        def blocked(*args, **kwargs):
            raise AssertionError("The manual should not read the environment or fetch anything")

        with (
            patch("builtins.open", blocked),
            patch("io.open", blocked),
            patch("socket.socket", blocked),
        ):
            docs, _ = build_manual("C")
        for path, body in docs.items():
            with self.subTest(path=path):
                self.assertRegex(
                    path,
                    r"^(?:(?:commands|index)\.md|(?:syntax|checks)/[a-z]+\.md|examples/[a-z]+\.json)$",
                )
                self.assertFalse(PurePosixPath(path).is_absolute())
                self.assertIsInstance(body, str)
                self.assertTrue(body.endswith("\n"))
                self.assertNotIn("\r", body)
                self.assertLessEqual(len(body), 2200)
                self.assertNotRegex(body, r"(?i)https?://|file://|H[0-9a-f]{16}|/Users/|\.\./|\x00")
                self.assertNotRegex(
                    body, r"run_trials|score_trial|trial_brief|reproduce_paper|run_benchmarks"
                )
        self.assertIn("1 MiB", docs["commands.md"])

    def test_index_and_all_declared_inputs(self):
        docs, _ = build_manual("B")
        examples = [p for p in docs if p.startswith("examples/")]
        self.assertEqual(len(examples), 24)
        methods = {t["name"] for t in tool_definitions()}
        kinds = set()
        for path in examples:
            with self.subTest(path=path):
                model = json.loads(docs[path])
                self.assertNotRegex(
                    docs[path],
                    r'"(?:answer|claims|candidate|solution|record|source|checks|result)"\s*:',
                )
                stem = PurePosixPath(path).stem
                kind = model["kind"]
                kinds.add(kind)
                starts = f"{stem} {kind} "
                (line,) = (v for v in docs["index.md"].splitlines() if v.startswith(starts))
                verifier = line.rsplit(" ", 1)[-1]
                self.assertIn(verifier, methods)
                self.assertTrue(re.fullmatch("verify_[a-z_]+", verifier))
                args = {"model": model}
                self.assertTrue(call_tool("validate_model", args)["valid"])
                record = call_tool("export_experiment", args)
                self.assertEqual(record["tool"], "run_model")
                payload = json.dumps(record, allow_nan=False, separators=(",", ":"))
                self.assertLess(len(payload.encode("utf-8")), 1024 * 1024)
                replay = call_tool("replay_experiment", {"record": json.loads(payload)})
                self.assertEqual(replay["status"], "reproduced")
                solution = record["result"]["solution"]
                if verifier == "verify_equilibrium":
                    keys = ("prices", "allocations", "firms")
                    args.update({k: solution[k] for k in keys if k in solution})
                elif verifier == "verify_data_compute":
                    args.update(regime="market", candidate=solution["market"])
                else:
                    args.update(candidate=solution["candidate"])
                self.assertTrue(call_tool(verifier, args)["valid"])
        self.assertEqual(len(kinds), len(examples))

    def test_exchange_and_grid_commands_return_portable_records(self):
        docs, _ = build_manual("B")
        model = json.loads(docs["examples/exchange.json"])
        route = {"from": "west", "to": "east", "good": "paper"}
        transfer = {**route, "amount": "2/7"}
        test = {
            "model": model,
            "transfer": transfer,
            "domain": {"parameter": "amount", "values": [1, 2], "precision": 0.03},
            "comparison": {
                "left": "after",
                "right": "baseline",
                "metric": "ink",
                "quantifier": "exists",
                "relation": "eq",
            },
        }
        for name, args in (
            ("solve_equilibrium", {"model": model}),
            ("compile_model", {"model": model}),
            ("counterfactual", {"model": model, "transfer": transfer}),
            ("comparative_statics", {"model": model, "transfer": route, "amounts": [1, 2]}),
            (
                "search_counterexample",
                {
                    "model": model,
                    "transfer": transfer,
                    "grid": [0.2, 0.6],
                    "claim": {"effect": "unchanged", "when": "any"},
                },
            ),
            ("test_proposition", test),
        ):
            with self.subTest(name=name):
                record = make_record(name, args, call_tool(name, args))
                self.assertEqual(record["tool"], name)
                self.assertEqual(
                    call_tool("replay_experiment", {"record": record})["status"], "reproduced"
                )
                if name == "test_proposition":
                    self.assertEqual(call_tool("export_proposition", test), record)
