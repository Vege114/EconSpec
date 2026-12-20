"""Browser acceptance for continuous policy boxes, partial results and proof scope."""

import json
import os
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.proof import lean_executable
from econspec.server import make_server


class BoxesBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = cls.enterClassContext(make_server(0))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, timeout=5)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/boxes"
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
        self.calls = []
        self.page.on(
            "request", lambda req: self.calls.append(req.url) if req.method == "POST" else None
        )
        with self.page.expect_response("**/api/export_box", timeout=60000) as response:
            self.page.goto(self.url)
        self.original = response.value.body()
        expect(self.q("#outcome")).to_be_visible(timeout=30000)

    def tearDown(self):
        self.assertFalse([e for e in self.errors if "400 (Bad Request)" not in e], self.errors)

    def shot(self, name):
        if target := os.getenv("ECONSPEC_SCREENSHOTS"):
            self.page.screenshot(path=str(Path(target) / (name + ".png")), full_page=True)

    def download(self, button, name):
        with self.page.expect_download() as save:
            self.q("#" + button).click()
        self.assertEqual(save.value.suggested_filename, name)
        return save.value.path().read_bytes()

    def widths(self):
        for width in (1111, 960, 911, 910, 791, 641, 640, 480, 390, 320, 1360):
            self.page.set_viewport_size({"width": width, "height": 980})
            self.page.evaluate(
                "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"
            )
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)

    def test_certification(self):
        q = self.q
        expect(q("#headline")).to_contain_text("4 个区域共划分为 66")
        expect(q("#conclusion")).to_contain_text("0.000001407983638556846")
        expect(q("#context")).to_contain_text("65 个")
        self.assertEqual(len(self.calls), 1)
        self.shot("boxes")
        original = self.download("record-download", "box-record.json")
        self.assertEqual(original, self.original)
        record = json.loads(original)
        self.assertEqual(record["format_version"], "2")
        self.assertEqual(record["tool"], "certify_box")
        self.assertEqual(replay(record)["status"], "reproduced")
        self.assertEqual(
            json.loads(self.download("spec-download", "policy-box.json")), record["arguments"]
        )
        q("#region-bounds summary").click()
        expect(q("#regional")).to_contain_text(
            record["result"]["regions"][-1]["bounds"]["delta_W"][1]
        )
        q("#verify").click()
        expect(q("#verify-status")).to_contain_text("复验通过", timeout=30000)
        q("#audit").click()
        expect(q("#audit-status")).to_contain_text("独立复核通过", timeout=60000)
        q("#replay").click()
        expect(q("#replay-status")).to_contain_text("一致", timeout=30000)
        q("#regions button").first.click()
        expect(q("#region-name")).to_contain_text("未同时改善")
        q("#regions button").nth(2).click()
        expect(q("#conclusion")).to_contain_text("共享量虽下降")
        q("#sharing").select_option("higher_quantity")
        expect(q("#outcome")).to_be_hidden()
        q("#run").click()
        q("#regions button").nth(2).click()
        expect(q("#region-name")).to_contain_text("未同时改善")
        expect(q("#conclusion")).to_contain_text("差距缩小")
        expect(q("#audit-status")).to_be_empty()

    def test_map_keyboard_and_slices(self):
        q = self.q
        expect(q("#map .block")).to_have_count(63)
        q("#map").press("End")
        expect(q("#piece")).to_have_value("62")
        q("#map").press("Home")
        expect(q("#piece")).to_have_value("0")
        q("#map").press("ArrowUp")
        self.assertNotEqual(q("#piece").input_value(), "0")
        q("#map").press("+")
        expect(q("#magnification")).to_have_text("2×")
        q("#larger").click()
        expect(q("#magnification")).to_have_text("4×")
        q("#map").press("Escape")
        expect(q("#magnification")).to_have_text("1×")
        q("#map .block").first.hover()
        expect(q("#which")).to_contain_text("预览")
        q("#map .block").first.click()
        expect(q("#piece")).to_have_value("0")
        q("#next").click()
        expect(q("#which")).to_contain_text("第 2 块")
        q("#coloring").select_option("delta_W")
        expect(q("#key")).to_contain_text("符号未定")
        q("#witness summary").click()
        expect(q("#leaf-json")).to_contain_text("storage_signs")
        q("#four-example").click()
        expect(q("#slice-rate")).to_be_visible(timeout=30000)
        expect(q("#slice-phi")).to_be_visible()
        q("#slice-rate").select_option(index=0)
        q("#slice-phi").select_option(index=1)
        expect(q("#slice-note")).to_be_visible()
        self.assertGreater(q("#map .block").count(), 1)
        q("#editor summary").click()
        q("#region-bounds summary").click()
        self.widths()
        self.page.set_viewport_size({"width": 320, "height": 840})
        self.shot("boxes-mobile")

    def test_mixed_and_zero(self):
        q = self.q
        q("#mixed-example").click()
        expect(q("#conclusion")).to_contain_text("两种相反判定", timeout=30000)
        expect(q("#volume")).to_contain_text("213/256")
        expect(q("#reason")).to_contain_text("最大切分深度")
        expect(q("#verify")).to_be_disabled()
        expect(q("#audit")).to_be_disabled()
        expect(q("#export-lean")).to_be_disabled()
        self.shot("boxes-mixed")
        for value, label in [
            ("joint_improvement", "同时改善"),
            ("joint_failure", "未同时改善"),
            ("undetermined", "未决"),
        ]:
            q("#filter").select_option(value)
            expect(q("#leaf-status")).to_have_text(label)
        q("#replay").click()
        expect(q("#replay-status")).to_contain_text("一致", timeout=30000)
        q("#rate").fill("0")
        expect(q("#record-download")).to_be_hidden()
        q("#run").click()
        expect(q("#reason")).to_contain_text("zero_policy")
        expect(q("#leaf-status")).to_have_text("未决")

    def test_edit_and_lean(self):
        q = self.q
        q("#editor summary").click()
        for _ in range(3):
            q("#inputs button").last.click()
        q("#add").click()
        q("#id-1").fill("baseline")
        q("#run").click()
        expect(q("#error")).to_contain_text("名称重复")
        expect(q("#id-1")).to_be_focused()
        q("#inputs button").last.click()
        q("#eta1-0-1").fill("0.6400000000000000000001")
        q("#run").click()
        expect(q("#region-name")).to_contain_text("未同时改善")
        expect(q("#map")).to_contain_text("区间位置")
        # The previous map can still have matching captions while the new
        # solution is being drawn. Only measure a visible region.
        expect(q("#outcome")).to_be_visible(timeout=30000)
        expect(q("#map .block").first).to_be_visible(timeout=30000)
        self.assertGreater(q("#map .block").first.bounding_box()["width"], 50)
        q("#eta1-0-1").fill("0.66")
        q("#run").click()
        q("#export-lean").click()
        expect(q("#lean-status")).to_contain_text("尚未通过 Lean 检查", timeout=30000)
        proof = json.loads(self.download("lean-record", "cover-record.json"))
        self.assertEqual(proof["tool"], "export_cover")
        self.assertEqual(replay(proof)["status"], "reproduced")
        self.assertEqual(
            self.download("instance-source", "Instance.lean").decode(), proof["result"]["source"]
        )
        if lean_executable():
            q("#check-lean").click()
            expect(q("#lean-status")).to_contain_text("条件定理", timeout=100000)
        q("#rate-0-0").fill("0.999999999999999999999999")
        q("#rate-0-1").fill("0.99999999999999999999999999")
        q("#depth").fill("0")
        expect(q("#lean-files")).to_be_hidden()
        q("#run").click()
        expect(q("#local")).to_contain_text("无法给出完整上下界")
        expect(q("#reason")).to_contain_text("numeric_range")
        expect(q("#leaf-status")).to_have_text("未决")

    def test_stale_results(self):
        q = self.q
        pending = []
        self.page.route("**/api/verify_box", lambda route: pending.append(route), times=1)
        with self.page.expect_request("**/api/verify_box"):
            q("#verify").click()
        q("#depth").fill("0")
        q("#run").click()
        expect(q("#overall")).to_contain_text("未决")
        pending.pop().fulfill(json={"valid": True, "leaves": 999})
        expect(q("#verify-status")).not_to_contain_text("999")
        self.page.route("**/api/export_box", lambda route: pending.append(route), times=1)
        with self.page.expect_request("**/api/export_box"):
            q("#reset").click()
        expect(q("#record-download")).to_be_hidden()
        q("#rate").fill("0")
        q("#run").click()
        expect(q("#reason")).to_contain_text("zero_policy")
        pending.pop().fulfill(body=self.original, content_type="application/json")
        expect(q("#reason")).to_contain_text("zero_policy")
        saved = json.loads(self.download("record-download", "box-record.json"))
        self.assertEqual(saved["arguments"]["rate"], "0")
