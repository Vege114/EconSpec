"""Synthetic multi-record proof requests. No external proof or network calls."""

import hashlib
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from econspec import call_tool
from econspec.delivery import build_delivery
from tools import compact_proof as proofs
from tools import trial_manual

ENGINE = {"engine_root": "registered", "engine_sha256": "7" * 64}


def example(kind):
    pages = trial_manual.build_manual("C")[0]
    return json.loads(pages[f"examples/{kind}.json"])


def production(names=("base", "alt")):
    models = {}
    for i, key in enumerate(names):
        model = example("static")
        model["households"][0]["preferences"]["shares"] = {"hours": 0, "tea": 1}
        model["firms"][0]["technology"]["productivity"] = 1.25 + i
        models[key] = model
    sources = {k + "_wage": k + ".solution.prices.hours" for k in models}
    d = build_delivery(models, sources)
    d["lean_request"] = {k: {"model": deepcopy(m)} for k, m in models.items()}
    return d


def exchange():
    models, requests = {}, {}
    for name, amount in [("base", "1/2"), ("alt", "1/4")]:
        transfer = {"good": "paper", "from": "east", "to": "west", "amount": amount}
        req = {"model": example("exchange"), "transfer": transfer}
        requests[name] = req
        models[name] = call_tool("counterfactual", req)["model_after"]
    sources = {k + "_p": k + ".solution.prices.ink" for k in models}
    d = build_delivery(models, sources)
    d["lean_request"] = requests
    return d


def verify(d, raw=None, **kwargs):
    return proofs.verify(d, raw=json.dumps(d) if raw is None else raw, **ENGINE, **kwargs)


def kernel(request, *, engine_root, engine_sha256):
    raw = json.dumps(request, sort_keys=True, separators=(",", ":")).encode()
    return {
        "status": "checked",
        "verified": True,
        "theorem": "EconSpec.certify" if "transfer" in request else "EconSpec.Production.certify",
        "engine_sha256": engine_sha256,
        "request_sha256": hashlib.sha256(raw).hexdigest(),
        "kernel_seconds": 0.25,
    }


class CompactProofTests(unittest.TestCase):
    def setUp(self):
        self.check = self.enterContext(patch.object(proofs.proof, "check_certificate"))
        self.check.side_effect = kernel

    def test_manual_and_complete_named_production_binding(self):
        self.assertLessEqual(len(proofs.manual()), 2400)
        d = production(("base_a", "base_b", "alt_a", "alt_b"))
        original = deepcopy(d)
        result = verify(d, eligible=True)
        self.assertEqual(d, original)
        self.assertEqual(result["status"], "checked")
        self.assertTrue(result["verified"])
        self.assertEqual(result["theorem"], "EconSpec.Production.certify")
        self.assertEqual(result["kernel_seconds"], 1.0)
        self.assertEqual(result["scenarios"].keys(), d["record"].keys())
        self.assertEqual(self.check.call_count, 4)
        for call in self.check.call_args_list:
            self.assertEqual(call.kwargs, ENGINE)

    def test_exchange_binds_post_transfer_and_rejects_wrong_direction_or_amount(self):
        d = exchange()
        result = verify(d)
        self.assertEqual(result["theorem"], "EconSpec.certify")
        self.assertEqual(self.check.call_count, 2)
        self.check.reset_mock()
        for edit in (
            {"amount": 0},
            {"good": "ink"},
            {"amount": "1/5"},
            {"from": "west", "to": "east"},
        ):
            bad = deepcopy(d)
            bad["lean_request"]["alt"]["transfer"].update(edit)
            with self.subTest(change=edit):
                self.assertEqual(verify(bad)["status"], "rejected")
        self.check.assert_not_called()

    def test_absent_ineligible_and_malformed_requests_are_distinct(self):
        self.assertEqual(verify({})["status"], "rejected")
        for eligible in (None, False, True):
            report = verify({"lean_request": None}, eligible=eligible)
            self.assertEqual(report["status"], "missing")
            self.assertIsNone(report["kernel_seconds"])
            self.assertFalse(report["verified"])
        d = production()
        with self.assertRaises(ValueError):
            verify(d, eligible=1)
        self.assertEqual(verify(d, eligible=False)["reason"], "eligibility_mismatch")
        requests = d["lean_request"]
        for req in (
            {},
            requests["base"],
            {"base": requests["base"]},
            {**requests, "extra": requests["base"]},
            {"base": requests["alt"], "alt": requests["base"]},
            {**requests, "alt": requests["alt"] | {"script": "not executed"}},
        ):
            self.assertEqual(verify(d | {"lean_request": req})["status"], "rejected")
        self.check.assert_not_called()

    def test_lost_precision_changed_stdout_and_tampered_result(self):
        d = production()
        raw = json.dumps(d)
        needle = '"productivity": 1.25'
        first, last = raw.index(needle), raw.rindex(needle)
        self.assertLess(first, last)
        for i, code in (
            (first, "record_input_precision_loss"),
            (last, "certificate_input_precision_loss"),
        ):
            changed = raw[:i] + raw[i:].replace(needle, needle + "000000000000000001", 1)
            self.assertEqual(verify(d, raw=changed)["reason"], code)
        self.assertEqual(verify(d, raw=raw.replace("1.25", "1.27"))["status"], "rejected")
        self.assertEqual(verify(d, raw=raw[:-1] + ',"record":{}}')["status"], "rejected")
        d["record"]["alt"]["result"]["solution"]["prices"]["hours"] = "9"
        self.assertEqual(verify(d)["status"], "rejected")
        self.check.assert_not_called()

    def test_partial_timeout_or_mismatched_kernel_evidence_cannot_pass(self):
        d = production()
        first, last = (kernel(r, **ENGINE) for r in d["lean_request"].values())
        for edit, status in (
            ({"status": "timeout", "reason": "deadline_exceeded"}, "error"),
            ({"status": "rejected"}, "rejected"),
            ({"engine_sha256": "a" * 64}, "error"),
            ({"request_sha256": first["request_sha256"]}, "error"),
            ({"verified": False}, "error"),
            ({"theorem": "EconSpec.certify"}, "error"),
        ):
            with self.subTest(change=edit):
                self.check.side_effect = [first, last | edit]
                result = verify(d)
                self.assertFalse(result["verified"])
                self.assertIsNone(result["theorem"])
                self.assertIsNone(result["kernel_seconds"])
                self.assertEqual(result["status"], status)
                self.assertEqual(result["scenarios"]["base"], first)


if __name__ == "__main__":
    unittest.main()
