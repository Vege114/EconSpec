"""Browser acceptance for proposal, confirmation, release and model edits."""

import json
import os
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.server import make_server


class AskBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = cls.enterClassContext(make_server(0))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, timeout=5)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/ask"
        pw = cls.enterClassContext(sync_playwright())
        cls.browser = pw.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(locale="zh-CN", viewport={"width": 1320, "height": 980})
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.calls = []
        self.page.on("request", lambda req: self.calls.append(req.url))
        self.q = self.page.locator
        self.page.set_default_timeout(8000)
        with self.page.expect_response("**/api/ask") as draft:
            self.page.goto(self.url)
        self.original = draft.value.body()
        expect(self.q("#review")).to_be_visible()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def download(self, key, name):
        with self.page.expect_download() as saved:
            self.q("#" + key).click()
        self.assertEqual(saved.value.suggested_filename, name)
        return saved.value.path().read_bytes()

    def shot(self, name):
        if target := os.getenv("ECONSPEC_SCREENSHOTS"):
            self.page.screenshot(path=str(Path(target) / (name + ".png")), full_page=True)

    def widths(self):
        for width in (960, 840, 790, 650, 640, 480, 390, 320, 1320):
            self.page.set_viewport_size({"width": width, "height": 980})
            self.page.evaluate(
                "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"
            )
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)

    def ask(self, text):
        self.q("#question").fill(text)
        expect(self.q("#draft")).to_be_hidden()
        expect(self.q("#outcome")).to_be_hidden()
        self.q("#prepare").click()
        expect(self.q("#draft")).to_be_visible()

    def confirm(self):
        for key in ("financing", "start", "permanent", "welfare"):
            expect(self.q("#run")).to_be_disabled()
            self.q("#" + key).check()

    def solve(self):
        self.confirm()
        with self.page.expect_response("**/api/export_ask") as response:
            self.q("#run").click()
        expect(self.q("#outcome")).to_be_visible()
        self.assertNotRegex(
            self.q("#outcome").text_content(), r"NaN|Infinity|undefined|\[object Object\]"
        )
        return response.value.body()

    def test_proposal_and_verified_record(self):
        q = self.q
        self.assertFalse(any(url.endswith("/export_ask") for url in self.calls))
        self.assertEqual(self.download("draft-download", "ask-draft.json"), self.original)
        expect(q("#title")).to_contain_text("Diamond")
        expect(q("#base-note")).to_contain_text("10%")
        expect(q("#policy-note")).to_contain_text("15%")
        expect(q("#outcome")).to_be_hidden()
        self.shot("ask")
        self.widths()
        original = self.solve()
        expect(q("#rows tr")).to_have_count(10)
        expect(q("#interpretation")).to_contain_text("初代退休者受益")
        expect(q("#interpretation")).to_contain_text("第 0 期出生受损")
        expect(q("#interpretation")).to_contain_text("稳态代表代受损")
        expect(q("#equations")).to_contain_text("lifetime_budget")
        saved = self.download("download", "ask-record.json")
        self.assertEqual(saved, original)
        r = json.loads(saved)
        self.assertTrue(r["result"]["lifetime_check"]["valid"])
        self.assertEqual(replay(r)["status"], "reproduced")
        q("#replay").click()
        expect(q("#replay-status")).to_contain_text("复算结果一致")
        self.widths()
        self.shot("ask-results")
        q("#alpha").fill("1/5")
        expect(q("#outcome")).to_be_hidden()
        expect(q("#run")).to_be_disabled()
        expect(q("#financing")).not_to_be_checked()
        expect(q("#alpha-note")).to_contain_text("已修改")
        r = json.loads(self.solve())["result"]
        expect(q("#interpretation")).to_contain_text("第 0 期出生受益")
        expect(q("#interpretation")).to_contain_text("稳态代表代受损")
        self.assertIn("parameters.alpha", {e["field"] for e in r["edits"]})
        q("#start").uncheck()
        expect(q("#outcome")).to_be_hidden()
        expect(q("#run")).to_be_disabled()
        expect(q("#financing")).to_be_checked()

    def test_missing_inputs_manual_editor_and_validation(self):
        q = self.q
        self.ask("养老金改革，哪一代受益？")
        expect(q("#baseline_tax")).to_have_value("")
        expect(q("#pending li")).to_have_count(2)
        expect(q("#download-model")).to_be_disabled()
        self.confirm()
        expect(q("#run")).to_be_disabled()
        q("#baseline_tax").fill("10%")
        q("#payroll_tax").fill("15％")
        expect(q("#followup")).to_be_hidden()
        q("#editor summary").click()
        q("#model").fill("{")
        expect(q("#model-error")).to_contain_text("JSON")
        expect(q("#baseline_tax")).to_be_disabled()
        q("#reset").click()
        q("#baseline_tax").fill("10%")
        q("#payroll_tax").fill("15％")
        q("#editor summary").click()
        m = json.loads(q("#model").input_value())
        self.assertEqual(m["parameters"]["baseline_tax"], "0.10")
        self.assertEqual(m["parameters"]["payroll_tax"], "0.15")
        m["periods"] = 3
        m["parameters"]["alpha"] = "1/5"
        q("#model").fill(json.dumps(m))
        expect(q("#periods")).to_have_value("3")
        expect(q("#alpha")).to_have_value("1/5")
        self.assertEqual(json.loads(self.download("download-model", "ask-model.json")), m)
        self.widths()
        self.solve()
        expect(q("#rows tr")).to_have_count(5)
        q("#periods").fill("81")
        expect(q("#model-error")).to_contain_text("80")
        expect(q("#outcome")).to_be_hidden()
        q("#periods").fill("1")
        q("#payroll_tax").fill("15")
        expect(q("#model-error")).to_contain_text("百分号")
        q("#payroll_tax").fill("10%")
        self.solve()
        expect(q("#interpretation")).to_contain_text("未见变化")
        self.page.set_viewport_size({"width": 390, "height": 840})
        self.shot("ask-mobile")

    def test_unsupported_and_handoff(self):
        q = self.q
        for change, label in (("分阶段实施", "分阶段"), ("发债筹资", "发债")):
            self.ask("养老金缴费率从 10% 提高到 15%，" + change + "，哪一代受益？")
            expect(q("#limitations")).to_contain_text(label)
            expect(q("#review")).to_be_hidden()
            expect(q("#run")).to_be_hidden()
        self.ask("最大化 -(x-2)**2，约束 x <= 1")
        expect(q("#review")).to_be_hidden()
        q("#handoff summary").click()
        expect(q("#candidate")).to_contain_text("economy.system")
        self.assertFalse(any(url.endswith("/export_ask") for url in self.calls))
        q("#example").click()
        expect(q("#review")).to_be_visible()
        expect(q("#run")).to_be_disabled()

    def test_exact_rate_bounds_and_edit_provenance(self):
        q = self.q
        for value in ("100%", "5/5", "1e0", "-1%", "one", "1/0"):
            q("#payroll_tax").fill(value)
            expect(q("#model-error")).to_be_visible()
            expect(q("#download-model")).to_be_disabled()
        q("#payroll_tax").fill("0.99999999999999999")
        expect(q("#model-error")).to_be_hidden()
        expect(q("#policy-note")).to_contain_text("0.99999999999999999")
        q("#baseline_tax").fill("0")
        q("#alpha").fill("0")
        expect(q("#model-error")).to_be_visible()
        q("#alpha").fill("1/5")
        model = json.loads(self.download("download-model", "ask-model.json"))
        self.assertEqual(model["parameters"]["payroll_tax"], "0.99999999999999999")
        q("#reset").click()
        q("#payroll_tax").fill("14.25%")
        record = json.loads(self.solve())["result"]
        self.assertEqual(record["model"]["parameters"]["payroll_tax"], "57/400")
        self.assertEqual(record["edits"][0]["field"], "parameters.payroll_tax")
        expect(q("#edits")).to_contain_text("57/400")

    def test_canceled_solve_and_error_recovery(self):
        q = self.q
        self.confirm()
        pending = []
        self.page.route("**/api/export_ask", lambda route: pending.append(route), times=1)
        with self.page.expect_request("**/api/export_ask"):
            q("#run").click()
        expect(q("#computing")).to_contain_text("求解")
        q("#alpha").fill("0.2")
        pending.pop().fulfill(status=200, json={"result": {"status": "verified"}})
        expect(q("#outcome")).to_be_hidden()
        expect(q("#run")).to_be_disabled()
        self.page.route(
            "**/api/export_ask",
            lambda r: r.fulfill(
                status=400,
                json={"error": {"path": "model.parameters.beta", "code": "invalid_parameter"}},
            ),
            times=1,
        )
        self.confirm()
        q("#run").click()
        expect(q("#run-error")).to_contain_text("beta")
        expect(q("#outcome")).to_be_hidden()
        q("#run").click()
        expect(q("#outcome")).to_be_visible()
        self.page.route("**/api/replay_experiment", lambda r: r.abort(), times=1)
        q("#replay").click()
        expect(q("#replay-status")).to_contain_text("复算失败")
        q("#replay").click()
        expect(q("#replay-status")).to_contain_text("复算结果一致")
