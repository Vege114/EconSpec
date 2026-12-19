"""Browser acceptance for policy portfolios, reviewed drafts and household incidence."""

import csv
import json
import os
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.server import make_server


class PoliciesBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = cls.enterClassContext(make_server(0))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, timeout=5)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/policies"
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
        for width in (1100, 1001, 960, 791, 768, 641, 640, 390, 320, 1360):
            self.page.set_viewport_size({"width": width, "height": 980})
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)

    def shot(self, name):
        if target := os.getenv("ECONSPEC_SCREENSHOTS"):
            self.page.screenshot(path=str(Path(target) / (name + ".png")), full_page=True)

    def record(self, name):
        with self.page.expect_download() as save:
            self.q("#download").click()
        self.assertEqual(save.value.suggested_filename, name + ".json")
        record = json.loads(save.value.path().read_bytes())
        self.assertEqual(record["format_version"], "2")
        self.assertEqual(replay(record)["status"], "reproduced")
        return record

    def rows(self):
        with self.page.expect_download() as download:
            self.q("#csv").click()
        with download.value.path().open() as file:
            return list(csv.DictReader(file))

    def test_portfolio(self):
        q = self.q
        self.page.goto(self.url)
        expect(q("#verified")).to_contain_text("60 / 60")
        expect(q("#winner")).to_contain_text("data")
        expect(q("#winner")).to_contain_text("+0.005456")
        expect(q("#rank-note")).to_contain_text("3 个方案")
        expect(q("#summary")).to_contain_text("20 个同时改善")
        expect(q("#switch-count")).to_contain_text("8 个")
        expect(q("#matrix .cell")).to_have_count(20)
        expect(q("#matrix tfoot")).to_contain_text("innovation")
        self.widths()
        self.shot("policies")
        self.page.set_viewport_size({"width": 390, "height": 900})
        self.shot("policies-phone")
        self.page.set_viewport_size({"width": 1360, "height": 980})
        q("#scope").select_option("3")
        expect(q("#winner")).to_contain_text("上限为 0.9")
        q("#matrix [data-index='48']").click()
        expect(q("#cap")).to_have_value("3")
        expect(q("#policy")).to_have_value("mix")
        expect(q("#contrasts")).to_contain_text("+0.031776")
        expect(q("#contrasts")).to_contain_text("-0.064105")
        expect(q("#point-status")).to_contain_text("超出预算")
        q("#accounts summary").click()
        expect(q("#cash")).to_contain_text("0.540929")
        expect(q("#cash")).to_contain_text("-0.459856")
        expect(q("#real")).to_contain_text("1.000000")
        q("#thresholds summary").click()
        expect(q("#switches tr")).to_have_count(8)
        q("#switches button").first.click()
        expect(q("#inspector")).to_be_focused()
        q("#metric").select_option("rent")
        q("#shock").select_option("cost")
        expect(q("#inspect-shock")).to_have_value("cost")
        q("#inspect-shock").select_option("elasticity")
        expect(q("#shock")).to_have_value("elasticity")
        q("#positive").click()
        expect(q("#contrasts>div").last.locator(".badge")).to_have_text("同时改善")
        q("#negative").click()
        expect(q("#contrasts>div").last.locator(".badge")).to_have_text("未同时改善")
        q("#reversal").click()
        expect(q("#interpretation")).to_contain_text("降低福利")
        q("#menu summary").click()
        self.widths()
        self.page.emulate_media(media="print")
        expect(q("#portfolio-form")).to_be_hidden()
        expect(q("#contrasts")).to_be_visible()
        self.page.emulate_media(media="screen")
        self.assertEqual(len(self.rows()), 60)
        record = self.record("portfolio")
        self.assertEqual(record["tool"], "compare_portfolio")
        q("#budget-basis").select_option("net")
        expect(q("#portfolio-results")).to_be_hidden()
        expect(q("#download")).to_be_hidden()
        q("#compare").click()
        expect(q("#rank-note")).to_contain_text("4 个方案")
        q("#matrix [data-index='48']").click()
        expect(q("#point-status")).to_contain_text("预算内")
        q("#capacities").fill("1, 不限")
        q("#compare").click()
        expect(q("#portfolio-error")).to_contain_text("第一档")
        q("#add-policy").click()
        expect(q("#policies .entry")).to_have_count(5)
        q("#policies button").last.click()
        q("#add-shock").click()
        expect(q("#shocks .entry")).to_have_count(4)
        q("#shocks button").last.click()

    def test_review(self):
        q = self.q
        self.page.goto(self.url)
        expect(q("#winner")).to_be_visible()
        q("#planner summary").click()
        q("#question").fill("发行国债为创新算力补贴25%融资")
        q("#prepare").click()
        expect(q("#issues")).to_contain_text("国债")
        expect(q("#draft")).to_be_hidden()
        expect(q("#portfolio-results")).to_be_visible()
        q("#example-question").click()
        q("#prepare").click()
        expect(q("#draft")).to_be_visible()
        expect(q("#provenance")).to_contain_text("创新算力补贴25%")
        expect(q("#apply-plan")).to_be_disabled()
        q("#confirmed").check()
        expect(q("#apply-plan")).to_be_enabled()
        q("#question").fill("创新算力补贴25%")
        expect(q("#draft")).to_be_hidden()
        q("#example-question").click()
        q("#prepare").click()
        expect(q("#draft")).to_be_visible()
        expect(q("#confirmed")).not_to_be_checked()
        self.widths()
        self.shot("policies-plan")
        q("#confirmed").check()
        q("#apply-plan").click()
        expect(q("#portfolio-progress")).to_contain_text("尚未计算")
        expect(q("#portfolio-results")).to_be_hidden()
        expect(q("#download")).to_be_hidden()
        expect(q("#budget")).to_have_value("0.6")
        expect(q("#capacities")).to_have_value("0.9")
        expect(q("#policies .entry")).to_have_count(5)
        q("#compare").click()
        expect(q("#verified")).to_contain_text("5 / 5")
        self.widths()
        self.page.set_viewport_size({"width": 390, "height": 900})
        self.shot("policies-plan-phone")
        # A stale response must not overwrite a newer edit.
        requests = []
        self.page.route("**/api/export_portfolio", lambda route: requests.append(route))
        q("#compare").click()
        expect(q("#compare")).to_be_disabled()
        q("#budget").fill("0")
        expect(q("#compare")).to_be_enabled()
        self.assertTrue(requests)
        requests[0].fulfill(json={"result": {}})
        expect(q("#portfolio-results")).to_be_hidden()
        expect(q("#portfolio-error")).to_be_hidden()
        expect(q("#download")).to_be_hidden()

    def test_failed_scenario_is_not_dropped(self):
        q = self.q
        self.page.goto(self.url)
        expect(q("#winner")).to_be_visible()
        q("#menu summary").click()
        q("#capacities").fill("不限")
        q("#add-shock").click()
        entry = q("#shocks .entry").last
        entry.locator("input[name=id]").fill("极端情景")
        entry.locator("input[name=eta2]").fill("0.001")
        entry.locator("input[name=chi_c]").fill("40")
        q("#compare").click()
        expect(q("#winner")).to_contain_text("没有通过全部检验的方案")
        expect(q("#ranking")).to_contain_text("待定")
        q("#policy").select_option("innovation")
        q("#shock").select_option("极端情景")
        expect(q("#point-status")).to_have_text("未求解")
        expect(q("#point-details")).to_be_hidden()
        expect(q("#matrix tfoot")).to_contain_text("无合格方案")
        self.assertIsNone(self.record("portfolio")["result"]["recommendation"])

    def test_households(self):
        q = self.q
        self.page.goto(self.url + "#households")
        expect(q("#hh-title")).to_contain_text("+0.010410")
        expect(q("#hh-summary")).to_contain_text("受损组为 A")
        expect(q("#income")).to_contain_text("-0.027175")
        expect(q("#effects")).to_contain_text("+0.035467")
        q("#bars button").last.click()
        expect(q("#group")).to_have_value("B")
        expect(q("#income")).to_contain_text("+0.035467")
        q("#technology summary").click()
        self.widths()
        self.shot("households")
        self.page.set_viewport_size({"width": 390, "height": 890})
        self.shot("households-phone")
        self.page.emulate_media(media="print")
        expect(q("#households-inputs")).to_be_hidden()
        expect(q("#bars")).to_be_visible()
        self.page.emulate_media(media="screen")
        self.assertEqual(len(self.rows()), 2)
        self.assertEqual(self.record("households")["tool"], "run_model")
        q("#equal-tax").click()
        expect(q("#download")).to_be_hidden()
        expect(q("#groups [name=tax_share]").first).to_have_value("0.4")
        q("#solve").click()
        expect(q("#households-results")).to_be_visible()
        expect(q("#hh-title")).to_contain_text("+0.018298")
        expect(q("#effects")).to_contain_text("+0.019235")
        expect(q("#effects")).to_contain_text("+0.017673")
        q("#groups [name=tax_share]").first.fill("1/3")
        q("#solve").click()
        expect(q("#households-error")).to_contain_text("精确加总")
        q("#groups [name=tax_share]").last.fill("2/3")
        q("#solve").click()
        expect(q("#distribution")).to_be_visible()
        q("#add-group").click()
        expect(q("#groups .entry")).to_have_count(3)
        q("#groups button").last.click()
        for column, a, b in (
            ("population", "0.1", "0.9"),
            ("labor_share", "0", "1"),
            ("profit_share", "0", "1"),
            ("tax_share", "0.9", "0.1"),
            ("phi", "0.05", "0.1"),
        ):
            q(f"#groups [name={column}]").first.fill(a)
            q(f"#groups [name={column}]").last.fill(b)
        q("#solve").click()
        expect(q("#hh-status")).to_have_text("多个均衡")
        expect(q("#diagnostics")).to_contain_text("找到 2 个根")
        expect(q("#distribution")).to_be_hidden()
        expect(q("#hh-inspector")).to_be_hidden()
        expect(q("#csv")).to_be_hidden()
        self.assertIsNone(self.record("households")["result"]["solution"]["comparison"])
        q("#show-portfolio").click()
        expect(q("#winner")).to_be_visible()
        q("#show-households").click()
        expect(q("#hh-status")).to_have_text("多个均衡")
        expect(q("#csv")).to_be_hidden()
        q("#reset").click()
        expect(q("#hh-title")).to_contain_text("+0.010410")

    def test_financing_link(self):
        for width in (1360, 320):
            self.page.set_viewport_size({"width": width, "height": 900})
            self.page.goto(self.url)
            self.q("footer a[href='/finance']").click()
            expect(self.q("#headline")).to_be_visible()
            self.q("nav a[href='/policies']").click()
            expect(self.q("#winner")).to_be_visible()
