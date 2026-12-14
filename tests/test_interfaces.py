"""The command line, local HTTP handler and SDK must agree on identical inputs."""

import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

from econspec import SpecError, call_tool, example_model, replay, tool_definitions
from econspec.server import _Handler

ROOT = Path(__file__).resolve().parents[1]


def cli(*args, data=None):
    return subprocess.run(
        [sys.executable, "-m", "econspec", *args],
        cwd=ROOT,
        input=data,
        text=True,
        capture_output=True,
        check=False,
        timeout=15,
    )


class InterfaceTests(unittest.TestCase):
    def test_json_cli_matches_sdk(self):
        args = example_model()
        for command, tool, payload in [
            (
                ["validate", "examples/redistribution.json"],
                "validate_model",
                {"model": args["model"]},
            ),
            (["solve", "-"], "solve_equilibrium", {"model": args["model"]}),
            (["compile", "-"], "compile_model", {"model": args["model"]}),
            (["transfer"], "counterfactual", args),
            (["call", "example_model"], "example_model", {}),
            (["call", "counterfactual"], "counterfactual", args),
        ]:
            with self.subTest(command=command):
                proc = cli(
                    *command, data=json.dumps(payload if command[0] == "call" else args["model"])
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(json.loads(proc.stdout), call_tool(tool, payload))
        self.assertIn("29/25", cli("demo").stdout)
        self.assertIn("model.Certificate 2 1 (29/25)", cli("lean").stdout)
        self.assertEqual(json.loads(cli("tools").stdout), tool_definitions())

    def test_cli_experiment_flags(self):
        search = cli("search", "--when", "recipient_share_higher", "--grid", "1/4", "3/4")
        self.assertEqual(json.loads(search.stdout)["checked"], 1)
        scan = cli("scan", "--amounts", "0", "2/3", "3")
        self.assertEqual(json.loads(scan.stdout)["points"][1]["prices"]["x"], "79/75")
        inverse = cli("transfer", "--from", "A", "--to", "B", "--amount", "2")
        self.assertEqual(json.loads(inverse.stdout)["after"]["prices"]["x"], "21/25")

    def test_cli_invalid_inputs_are_machine_readable(self):
        for command, code in [
            (["solve", "-"], "invalid_json"),
            (["transfer", "--amount", "6"], "infeasible_transfer"),
            (["lean", "--check", "--lean-bin", "no-such-econspec-test-executable"], "missing_lean"),
            (["validate", "examples/missing.json"], "io_error"),
        ]:
            with self.subTest(command=command):
                proc = cli(*command, data="{bad")
                self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
                self.assertEqual(proc.stdout, "")
                self.assertEqual(json.loads(proc.stderr)["error"]["code"], code)

    def test_contracts_are_fresh_and_extra_inputs_are_not_ignored(self):
        definitions = tool_definitions()
        definitions[0]["name"] = "other"
        definitions[1]["inputSchema"]["properties"]["model"].clear()
        self.assertEqual(tool_definitions()[0]["name"], "example_model")
        self.assertTrue(tool_definitions()[1]["inputSchema"]["properties"]["model"])
        with self.assertRaisesRegex(SpecError, "unsupported field"):
            call_tool("example_model", {"unused": True})
        with self.assertRaisesRegex(SpecError, "Select a tool"):
            call_tool("arbitrary", {})
        result = call_tool("solve_equilibrium", {"model": example_model()["model"]})
        args = {
            "model": example_model()["model"],
            "prices": result["prices"],
            "allocations": result["allocations"],
        }
        args["allocations"]["A"].pop("x")
        with self.assertRaises(SpecError) as ctx:
            call_tool("verify_equilibrium", args)
        self.assertEqual(ctx.exception.path, "allocations.A.x")

    def test_replay_and_mismatch_paths(self):
        args = example_model()
        scan = {
            "model": args["model"],
            "transfer": {k: v for k, v in args["transfer"].items() if k != "amount"},
            "amounts": [0, 1, 2],
        }
        record = {
            "tool": "counterfactual",
            "arguments": args,
            "result": call_tool("counterfactual", args),
            "comparative_statics": call_tool("comparative_statics", scan),
        }
        proc = cli("replay", "-", data=json.dumps(record))
        self.assertEqual(
            json.loads(proc.stdout), {"status": "reproduced", "tool": "counterfactual", "points": 3}
        )
        record["comparative_statics"]["points"][1]["prices"]["x"] = "99"
        with self.assertRaises(SpecError) as ctx:
            replay(record)
        self.assertEqual(ctx.exception.path, "record.comparative_statics.points[1].prices.x")
        record["result"]["after"]["checks"]["valid"] = 1
        with self.assertRaises(SpecError) as ctx:
            replay(record)
        self.assertEqual(ctx.exception.path, "record.result.after.checks.valid")
        record["tool"] = "not_allowed"
        with self.assertRaises(SpecError):
            replay(record)


def request(path, body=None, host="127.0.0.1:8765", origin=None, mime="application/json"):
    """Use the real HTTP parser with a memory transport so tests need no sockets."""
    method = "POST" if body is not None else "GET"
    heads = [f"{method} {path} HTTP/1.0", f"Host: {host}", f"Content-Type: {mime}"]
    if origin is not None:
        heads.append("Origin: " + origin)
    b = body or b""
    heads.append(f"Content-Length: {len(b)}")
    incoming = io.BytesIO(("\r\n".join(heads) + "\r\n\r\n").encode() + b)
    outgoing = io.BytesIO()
    sock = SimpleNamespace(
        settimeout=lambda t: None, makefile=lambda *a: incoming, sendall=outgoing.write
    )
    _Handler(sock, ("127.0.0.1", 1234), SimpleNamespace(server_address=("127.0.0.1", 8765)))
    header, data = outgoing.getvalue().split(b"\r\n\r\n", 1)
    return int(header.split()[1]), data


class HttpTests(unittest.TestCase):
    def test_static_and_tool_contracts(self):
        for path in (
            "/",
            "/styles.css",
            "/app.js",
            "/charts.js",
            "/mark.svg",
            "/three_goods.json",
            "/EconSpec.lean",
        ):
            status, data = request(path)
            self.assertEqual(status, 200, path)
            self.assertGreater(len(data), 100)
        self.assertEqual(json.loads(request("/api/tools")[1]), tool_definitions())
        args = example_model()
        status, data = request(
            "/api/counterfactual", json.dumps(args).encode(), origin="http://127.0.0.1:8765"
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data), call_tool("counterfactual", args))

    def test_rejects_nonlocal_requests_unknown_assets_and_invalid_json(self):
        self.assertEqual(request("/", host="other.example")[0], 403)
        self.assertEqual(
            request("/api/example_model", b"{}", origin="http://other.example")[0], 403
        )
        self.assertEqual(request("/README.md")[0], 404)
        self.assertEqual(request("/api/example_model", b"{}", mime="text/plain")[0], 415)
        status, data = request("/api/validate_model", b'{"model":1,"model":2}')
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(data)["error"]["code"], "duplicate_key")
