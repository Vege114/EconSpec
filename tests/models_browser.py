"""Browser checks for model editing, compiled sources and independent verification."""

import json
import os
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.server import make_server


class ModelsBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = cls.enterClassContext(make_server(0))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, timeout=5)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/models"
        pw = cls.enterClassContext(sync_playwright())
        cls.browser = pw.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(locale="zh-CN", viewport={"width": 1360, "height": 980})
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.page.on(
            "console", lambda msg: self.errors.append(msg.text) if msg.type == "error" else None
        )
        self.q = self.page.locator

    def tearDown(self):
        self.assertFalse([e for e in self.errors if "400 (Bad Request)" not in e], self.errors)

    def widths(self):
        for width in (1100, 960, 791, 768, 641, 640, 390, 320, 1360):
            self.page.set_viewport_size({"width": width, "height": 980})
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)

    def shot(self, name):
        if target := os.getenv("ECONSPEC_SCREENSHOTS"):
            self.page.screenshot(path=str(Path(target) / (name + ".png")), full_page=True)

    def record(self, name):
        with self.page.expect_download() as save:
            self.q("#download").click()
        self.assertEqual(save.value.suggested_filename, name + "-run.json")
        record = json.loads(save.value.path().read_bytes())
        self.assertEqual(record["format_version"], "2")
        self.assertEqual(record["tool"], "run_model")
        self.assertEqual(replay(record)["status"], "reproduced")
        return record

    def unsuccessful_edit(self, checker):
        q = self.q
        with self.page.expect_response("**/api/" + checker) as verification:
            q("#tamper").click()
        self.assertFalse(verification.value.json()["valid"])
        expect(q("#audit-status")).to_have_text("当前候选未通过核验")
        expect(q("#residuals tr.down").first).to_be_visible()
        expect(q("#download")).to_be_visible()
        q("#residuals button").first.click()
        expect(q("#equations")).to_be_focused()
        expect(q("#eq-residual")).to_have_class("down")
        q("#restore").click()
        expect(q("#audit-status")).to_have_text("当前候选通过核验")
        expect(q("#residuals tr.down")).to_have_count(0)

    def test_production(self):
        q = self.q
        self.page.goto(self.url)
        expect(q("#status")).to_have_text("均衡通过核验")
        expect(q("#counts")).to_contain_text("18 个未知量")
        expect(q("#counts")).to_contain_text("5 条额外核验")
        expect(q("#finding")).to_contain_text("tools 的价格为 2")
        self.widths()
        q("#role").select_option("check")
        expect(q("#equation option")).to_have_count(5)
        q("#search").fill("market.grain")
        expect(q("#equation option")).to_have_count(1)
        expect(q("#used")).to_have_text("额外核验")
        expect(q("#expression")).to_contain_text("output.farm")
        expect(q("#source")).to_contain_text("Household grain demand")
        self.shot("models")
        q("#variables button").first.click()
        expect(q("#search")).to_have_value("input.workshop.grain")
        q("#search").fill("no_such_equation")
        expect(q("#condition")).to_be_hidden()
        q("#clear-search").click()
        expect(q("#equation option")).to_have_count(23)
        self.unsuccessful_edit("verify_network")
        q("#knob-0").fill("8")
        expect(q("#finding")).to_contain_text("3.622895")
        result = self.record("production_network")["result"]
        self.assertAlmostEqual(
            result["solution"]["candidate"]["prices"]["tools"], 3.622895, places=6
        )
        self.page.set_viewport_size({"width": 390, "height": 900})
        self.shot("models-phone")
        self.page.emulate_media(media="print")
        expect(q("#setup")).to_be_hidden()
        expect(q("#finding")).to_be_visible()
        expect(q("#expression")).to_be_visible()
        self.page.emulate_media(media="screen")

    def test_custom_input(self):
        q = self.q
        self.page.goto(self.url + "#production_network")
        expect(q("#download")).to_be_visible()
        original = q("#model").input_value()
        candidate = q("#candidate").input_value()
        q("#model").fill("{")
        expect(q("#download")).to_be_hidden()
        expect(q("#answer")).to_be_hidden()
        expect(q("#knobs")).to_be_hidden()
        q("#solve").click()
        expect(q("#error")).to_contain_text("JSON")
        source = original.replace('"value": 4', '"value": 4.000000000000000001')
        q("#model").fill(source)
        with self.page.expect_response("**/api/validate_model") as pending:
            q("#validate").click()
        self.assertIn("4.000000000000000001", pending.value.request.post_data)
        q("#model").fill(original + " ")
        q("#validate").click()
        expect(q("#progress")).to_contain_text("输入通过校验")
        expect(q("#answer")).to_be_hidden()
        q("#compile").click()
        expect(q("#equations")).to_be_visible()
        expect(q("#answer")).to_be_hidden()
        q("#candidate").fill(candidate)
        q("#verify").click()
        expect(q("#audit-status")).to_have_text("当前候选通过核验")
        expect(q("#download")).to_be_hidden()
        q("#candidate").fill("not JSON")
        q("#verify").click()
        expect(q("#audit-error")).to_contain_text("JSON")
        expect(q("#audit-table")).to_be_hidden()
        q("#solve").click()
        expect(q("#answer")).to_be_visible()
        with self.page.expect_download() as save:
            q("#save-model").click()
        self.assertEqual(save.value.path().read_text(), original + " ")
        q("#tabs a[href='#factor_trade']").click()
        expect(q("#kind")).to_have_text("trade.heckscher_ohlin")
        q("#tabs a[href='#production_network']").click()
        expect(q("#model")).to_have_value(original + " ")
        expect(q("#audit-status")).to_have_text("当前候选通过核验")
        q("#reset").click()
        expect(q("#knobs")).to_be_visible()

    def test_trade_models(self):
        q = self.q
        self.page.goto(self.url + "#factor_trade")
        expect(q("#finding")).to_contain_text("净出口资本密集品 machines")
        expect(q("#results")).to_contain_text("104.157091")
        self.assertTrue(self.record("factor_trade")["result"]["solution"]["proposition"]["holds"])
        self.widths()
        self.shot("models-factors")
        self.unsuccessful_edit("verify_factor_trade")
        q("#knob-1").fill("0.3")
        expect(q("#finding")).to_contain_text("贸易方向无法唯一确定")
        q("#tabs a[href='#compute_trade']").click()
        expect(q("#finding")).to_contain_text("+0.0367")
        expect(q("#counts")).to_contain_text("66 个未知量")
        q("#search").fill("license.North")
        expect(q("#eq-residual")).to_contain_text("license_kkt.North")
        q("#comparison").select_option("restricted")
        expect(q("#finding")).to_contain_text("禁止跨境读取")
        self.widths()
        self.shot("models-compute")
        self.unsuccessful_edit("verify_trade")
        self.assertEqual(self.record("compute_trade")["result"]["solution"]["status"], "verified")

    def test_varieties(self):
        q = self.q
        self.page.goto(self.url + "#varieties")
        expect(q("#finding")).to_contain_text("品种数变化 +5")
        expect(q("#results")).to_contain_text("家庭收到许可费返还 120")
        q("#search").fill("pricing")
        expect(q("#source")).to_contain_text("Dixit")
        self.widths()
        self.shot("models-varieties")
        self.unsuccessful_edit("verify_varieties")
        self.assertEqual(
            self.record("varieties")["result"]["solution"]["candidate"]["varieties"], 60
        )
        q("#knob-0").fill("0")
        expect(q("#finding")).to_contain_text("品种数变化 0")
        # An earlier response must never overwrite a newer draft.
        pending = []
        self.page.route("**/api/export_experiment", lambda route: pending.append(route))
        q("#solve").click()
        expect(q("#solve")).to_be_disabled()
        q("#model").fill("{}")
        expect(q("#solve")).to_be_enabled()
        self.assertTrue(pending)
        pending[0].fulfill(json={"result": {}})
        expect(q("#answer")).to_be_hidden()
        expect(q("#download")).to_be_hidden()
        expect(q("#error")).to_be_hidden()

    def test_economic_system(self):
        q = self.q
        self.page.goto(self.url + "#economic_system")
        expect(q("#status")).to_have_text("候选点通过核验")
        expect(q("#finding")).to_contain_text("上限的影子价格为 1.333333")
        expect(q("#results")).to_contain_text("mu_firm_cap")
        q("#search").fill("firm.cap")
        q("#equation").select_option("firm.cap")
        expect(q("#source")).to_contain_text("model.agents[1].constraints[0]")
        expect(q("#eq-residual")).to_contain_text("complementarity.firm.cap")
        self.widths()
        self.shot("models-system")
        self.unsuccessful_edit("verify_system")
        q("#knob-1").fill("0.8")
        expect(q("#finding")).to_contain_text("上限的影子价格为 0")
        record = self.record("economic_system")
        self.assertFalse(record["result"]["solution"]["solver"]["optimality_proved"])
        spec = {
            "kind": "economy.system",
            "agents": [{"id": "owner", "controls": ["x"], "objective": "-(x*x-1)*(x*x-1)"}],
            "variables": [{"id": "x", "domain": "real", "initial": 1}],
            "equations": [],
            "starts": [{"x": -1}],
        }
        q("#model").fill(json.dumps(spec))
        q("#solve").click()
        expect(q("#status")).to_have_text("多个候选点")
        expect(q("#candidate")).to_have_value("")
        expect(q("#results button")).to_have_count(2)
        q("#results button").first.click()
        expect(q("#audit-status")).to_have_text("当前候选通过核验")
        self.assertIsNone(self.record("economic_system")["result"]["solution"]["candidate"])
        expect(q("#results")).to_contain_text("逐主体最优性")
        expect(q("#results")).to_contain_text("尚未判定")
        spec["agents"][0]["objective"] = "x**2"
        spec["variables"][0]["initial"] = 0
        spec.pop("starts")
        q("#model").fill(json.dumps(spec))
        q("#solve").click()
        expect(q("#status")).to_have_text("存在可行偏离")
        expect(q("#results")).to_contain_text("可行偏离至 x = 1")
        expect(q("#results")).to_contain_text("目标增加 1")
        self.widths()
        spec["agents"][0]["objective"] = "x*x*x/3+x"
        q("#model").fill(json.dumps(spec))
        q("#solve").click()
        expect(q("#status")).to_have_text("未收敛")
        expect(q("#candidate")).to_have_value("")
        expect(q("#audit-status")).to_have_text("待核验")
        expect(q("#results")).to_contain_text("0 个不同的候选点")
