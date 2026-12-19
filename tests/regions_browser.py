"""Browser acceptance for multi-parameter scans, including replay of unaltered downloads."""

import csv
import json
import os
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.server import make_server


class RegionsBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = cls.enterClassContext(make_server(0))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, timeout=5)
        cls.addClassCleanup(server.shutdown)
        cls.origin = f"http://127.0.0.1:{server.server_port}"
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
        self.locate = self.page.locator

    def tearDown(self):
        self.assertFalse(self.errors)

    def widths(self):
        for width in (960, 791, 768, 641, 640, 390, 320, 1360):
            self.page.set_viewport_size({"width": width, "height": 980})
            self.page.evaluate(
                "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"
            )
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)
            self.assertTrue(
                self.page.evaluate(
                    "Array.from(document.querySelectorAll('nav a')).every(a=>a.scrollHeight<=a.clientHeight)"
                ),
                width,
            )

    def shot(self, name):
        if target := os.getenv("ECONSPEC_SCREENSHOTS"):
            self.page.screenshot(path=str(Path(target) / (name + ".png")), full_page=True)

    def record(self):
        with self.page.expect_download() as save:
            self.locate("#json").click()
        self.assertEqual(save.value.suggested_filename, "regions.json")
        record = json.loads(save.value.path().read_bytes())
        self.assertEqual(record["format_version"], "2")
        self.assertEqual(record["tool"], "scan_regions")
        self.assertEqual(replay(record)["status"], "reproduced")
        return record

    def test_grid(self):
        q = self.locate
        self.page.goto(self.origin + "/research")
        self.widths()
        q("nav a[href='/regions']").click()
        expect(q("#headline")).to_contain_text("361 组设定中，42 组同时改善", timeout=60000)
        expect(q("#verified")).to_contain_text("361 / 361")
        expect(q("#slice")).to_be_hidden()
        expect(q("rect.cell")).to_have_count(361)
        expect(q("rect.rise")).to_have_count(33)
        expect(q("rect.fall")).to_have_count(9)
        expect(q("#claim")).to_contain_text("24 个网格样本")
        expect(q("#numbers")).to_contain_text("-0.026766")
        expect(q("#coverage")).to_contain_text("684 对")
        expect(q("#coverage")).to_contain_text("已定位 55 个")
        expect(q("a[href='/choose']")).to_be_visible()
        self.widths()
        self.shot("regions")
        q("#contour").select_option("delta_W")
        expect(q("line.segment")).to_have_count(24)
        self.shot("contours")
        q("#contour").select_option("sharing_gain")
        expect(q("line.segment")).to_have_count(27)
        expect(q('#contour [value="budget_slack"]')).to_have_js_property("disabled", True)
        q('rect.cell[data-x="17"][data-y="1"]').click()
        expect(q("#x")).to_have_value("17")
        expect(q("#y")).to_have_value("1")
        expect(q("#selected-status")).to_contain_text("同时改善，量减")
        for value in ("+0.026957", "-0.097476", "+0.040092"):
            expect(q("#numbers")).to_contain_text(value)
        q("#zoom").click()
        expect(q("rect.cell")).to_have_count(49)
        q("#region-map").press("ArrowLeft")
        expect(q("#x")).to_have_value("16")
        q("#metric").select_option("delta_W")
        expect(q("#slice-count")).to_contain_text("共用线性色阶")
        q("#counterexample").click()
        expect(q("#selected-status")).to_contain_text("福利下降")
        q("#witness").click()
        expect(q("#selected-status")).to_contain_text("同时改善")
        q("#edge-metric").select_option("delta_W")
        expect(q("#range")).to_contain_text("共 26 项")
        q("#next").click()
        expect(q("#range")).to_contain_text("第 9–16 项")
        q("#edge-axis").select_option("eta1")
        expect(q("#range")).to_contain_text("第 1–")
        q("#intervals button").first.click()
        expect(q("#region-map")).to_be_focused()
        with self.page.expect_download() as download:
            q("#csv").click()
        with download.value.path().open() as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows), 361)
        self.assertEqual(sum(p["joint"].lower() == "true" for p in rows), 42)
        self.assertEqual(rows[0]["within_budget"], "")
        self.assertEqual(self.record()["result"]["summary"]["joint_improvements"], 42)
        self.page.emulate_media(media="print")
        expect(q("#settings")).to_be_hidden()
        expect(q("#point-status")).to_be_visible()
        expect(q("#region-map")).to_be_visible()
        self.page.emulate_media(media="screen")
        q("#sharing").select_option("higher_quantity")
        expect(q("#outcome")).to_be_hidden()
        expect(q("#exports")).to_be_hidden()
        q("#run").click()
        expect(q("#headline")).to_contain_text("33 组同时改善", timeout=60000)
        expect(q("rect.fall")).to_have_count(0)

    def test_slices_and_limits(self):
        q = self.locate
        self.page.goto(self.origin + "/regions")
        expect(q("#headline")).to_contain_text("42 组同时改善", timeout=60000)
        q("#axes summary").click()
        q("#values-0").fill("0.65, 0.2")
        q("#run").click()
        expect(q("#error")).to_contain_text("严格递增")
        q("#values-0").fill("0.2，0.65")
        q("#values-1").fill("0.65 0.8")
        q("#axis-2").select_option("eta1")
        q("#run").click()
        expect(q("#error")).to_contain_text("不同的参数")
        q("#axis-2").select_option("rate")
        expect(q("#rate")).to_be_hidden()
        q("#values-2").fill("5,25,70")
        q("#budget").fill("0.07")
        q("#run").click()
        expect(q("#headline")).to_contain_text("12 组设定中，4 组同时改善，其中 3 组在预算内")
        q("#contour").select_option("budget_slack")
        expect(q("#contour-note")).to_be_visible()
        expect(q("rect.cell")).to_have_count(4)
        expect(q("#slice")).to_have_value("1")
        expect(q("#zoom")).to_be_hidden()
        q("#slice").select_option("2")
        expect(q("#numbers")).to_contain_text("70%")
        expect(q("#numbers")).to_contain_text("预算余额")
        q("#edge-metric").select_option("budget_slack")
        expect(q("#intervals")).to_contain_text("预算余额")
        q("#witness").click()
        expect(q("#slice")).to_have_value("0")
        self.widths()
        self.page.set_viewport_size({"width": 390, "height": 900})
        self.shot("regions-phone")
        record = self.record()
        self.assertNotIn("rate", record["arguments"])
        self.assertEqual(record["result"]["axes"][2]["values"], [0.05, 0.25, 0.7])
        self.assertEqual(record["result"]["summary"]["feasible_improvements"], 3)

        q("#budget").fill("")
        q("#axis-2").select_option("")
        q("#axis-0").select_option("eta2")
        q("#axis-1").select_option("chi_c")
        q("#values-0").fill("0.001 0.65")
        q("#values-1").fill("40,41")
        q("#run").click()
        expect(q("#verified")).to_contain_text("2 / 4")
        expect(q("rect.failed")).to_have_count(2)
        q("#x").select_option("0")
        expect(q("#explanation")).to_contain_text("numeric_range")
        expect(q("#incomplete")).to_contain_text("因端点未求解而跳过")
        q("#axis-0").select_option("phi")
        q("#axis-1").select_option("rate")
        q("#values-0").fill("0.10 0.11")
        q("#values-1").fill("1e-12 1e-11")
        q("#run").click()
        expect(q("#context")).to_contain_text("4 组接近容差")
        expect(q("rect.uncertain")).to_have_count(4)
        expect(q("#counterexample")).to_be_hidden()
        expect(q("#witness")).to_be_hidden()
        expect(q("#claim")).to_contain_text("暂不提出")
        self.widths()
        # Hold the response until an edit invalidates the pending scan.
        requests = []
        self.page.route("**/api/export_regions", lambda route: requests.append(route))
        q("#reset").click()
        expect(q("#run")).to_be_disabled()
        q("#rate").fill("32")
        expect(q("#run")).to_be_enabled()
        expect(q("#exports")).to_be_hidden()
        expect(q("#outcome")).to_be_hidden()
        self.assertTrue(requests)
        requests[0].fulfill(json=record)
        expect(q("#progress")).to_contain_text("已修改")
        expect(q("#outcome")).to_be_hidden()
