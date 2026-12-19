"""Browser acceptance of the local policy workspace and the offline bundle."""

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.proof import lean_executable
from econspec.research_report import save_study, verify_study
from econspec.server import make_server


class ResearchBrowser(unittest.TestCase):
    def test_research_flow(self):
        with (
            make_server(0) as server,
            sync_playwright() as pw,
            tempfile.TemporaryDirectory() as tmp,
        ):
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(locale="zh-CN", viewport={"width": 1360, "height": 980})
                issues = []
                page.on("pageerror", lambda exc: issues.append(str(exc)))
                page.on(
                    "console", lambda msg: issues.append(msg.text) if msg.type == "error" else None
                )
                origin = f"http://127.0.0.1:{server.server_port}"

                def shot(name):
                    if target := os.getenv("ECONSPEC_SCREENSHOTS"):
                        page.screenshot(path=str(Path(target) / (name + ".png")), full_page=True)

                def widths():
                    for width in (960, 768, 390, 320, 1360):
                        page.set_viewport_size({"width": width, "height": 980})
                        page.evaluate(
                            "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"
                        )
                        self.assertLessEqual(
                            page.evaluate("document.documentElement.scrollWidth"), width
                        )

                page.goto(origin + "/")
                widths()
                page.locator("nav a[href='/research']").click()
                expect(page.locator("#study")).to_be_visible()
                expect(page.locator("#report")).to_be_hidden()
                expect(page.locator("#source-eta1")).to_have_text("默认值")
                expect(page.locator("#source-focus")).to_have_text("默认值")
                shot("research")
                widths()
                page.locator("#focus").fill("26")
                expect(page.locator("#source-focus")).to_contain_text("已修改")
                page.locator("#reset").click()
                expect(page.locator("#source-focus")).to_have_text("默认值")
                page.locator("#eta1").press("Enter")
                expect(page.locator("#report")).to_be_hidden()
                page.locator("#run").click()
                expect(page.locator("#summary")).to_contain_text("60 / 60")
                expect(page.locator("#primary-answer")).to_contain_text("未同时改善")
                expect(page.locator("#scenario-answer")).to_contain_text("2 组同时改善")
                expect(page.locator("#grid-answer")).to_contain_text("14 个同时改善")
                expect(page.locator("#findings")).to_contain_text("60.0888%")
                expect(page.locator("#ledger")).to_contain_text("0.188578")
                expect(page.locator("#point-rows tr")).to_have_count(20)
                shot("result")
                page.locator("#zoom").click()
                expect(page.locator("#zoom")).to_have_attribute("aria-pressed", "true")
                page.locator("#metric").select_option("sharing_slope")
                expect(page.locator("#slope-note")).to_be_visible()
                page.locator("#metric").select_option("gap_gain")
                expect(page.locator("#slope-note")).to_be_hidden()
                page.locator("#scenario").select_option("1")
                expect(page.locator("#current")).to_contain_text("同时改善")
                page.locator("#cursor").press("Home")
                expect(page.locator("#zoom")).to_have_attribute("aria-pressed", "false")
                expect(page.locator("#rate")).to_have_text("0%")
                page.locator("#go-focus").click()
                expect(page.locator("#rate")).to_have_text("25%")
                widths()
                page.set_viewport_size({"width": 390, "height": 850})
                shot("result-phone")
                with page.expect_download() as save:
                    page.locator("#download").click()
                record = json.loads(save.value.path().read_text())
                self.assertEqual(record["format_version"], "2")
                self.assertEqual(record["template_version"], "2")
                self.assertEqual(replay(record)["status"], "reproduced")
                with page.expect_download() as bundle:
                    page.locator("#bundle").click()
                self.assertEqual(bundle.value.suggested_filename, "econspec-study.zip")
                report = verify_study(bundle.value.path())
                self.assertEqual(report["proof"], "unchecked")
                self.assertEqual(report["summary"], record["result"]["summary"])
                page.locator("#edit").click()
                page.locator("#question").fill("支持动态资本吗？")
                page.locator("#prepare").click()
                expect(page.locator("#error")).to_be_visible()
                self.check_intent(page, widths)
                page.locator("#question").fill("政府对创新部门算力补贴 23%，能否增加数据共享量？")
                page.locator("#prepare").click()
                expect(page.locator("#focus")).to_have_value("23")
                expect(page.locator("#sharing")).to_have_value("higher_quantity")
                page.locator("#sharing").select_option("closer_to_planner")
                expect(page.locator("#source-sharing")).to_contain_text("不符")
                page.locator("#reset").click()
                expect(page.locator("#source-sharing")).to_have_text("问题指定")
                page.locator("#run").click()
                expect(page.locator("#summary")).to_contain_text("63 / 63")
                expect(page.locator("#rate")).to_have_text("23%")
                if lean_executable():
                    page.locator("#verify-lean").check()
                    with page.expect_download(timeout=90000) as checked:
                        page.locator("#bundle").click()
                    report = verify_study(checked.value.path())
                    self.assertEqual(report["proof"], "checked")
                    self.assertEqual(report["summary"]["verified"], 63)
                path = Path(tmp) / "bundle"
                save_study(path, record, check=False)
                page.context.set_offline(True)
                page.goto((path / "index.html").as_uri())
                expect(page.locator("figure svg")).to_have_count(3)
                expect(page.locator("body")).to_contain_text("14 个点")
                widths()
                shot("offline")
                self.assertFalse([e for e in issues if "400 (Bad Request)" not in e], issues)
            finally:
                browser.close()
                server.shutdown()
                thread.join(timeout=5)

    def check_intent(self, page, widths):
        def prepare(question):
            page.locator("#question").fill(question)
            expect(page.locator("#study")).to_be_hidden()
            page.locator("#prepare").click()

        for question, hint in (
            ("创新算力补贴能让福利提高20%吗？", "补贴率"),
            ("政府对创新部门的算力补贴采用发行国债融资，能否提高福利？", "定额税"),
        ):
            prepare(question)
            expect(page.locator("#error")).to_contain_text(hint)
            expect(page.locator("#question")).to_have_attribute("aria-invalid", "true")
            expect(page.locator("#study")).to_be_hidden()
        prepare("生产数据弹性20%，政府只补贴创新部门的算力")
        expect(page.locator("#study")).to_be_visible()
        expect(page.locator("#question")).to_have_attribute("aria-invalid", "false")
        expect(page.locator("#eta1")).to_have_value("0.2")
        expect(page.locator("#focus")).to_have_value("25")
        expect(page.locator("#source-eta1")).to_have_text("问题指定")
        expect(page.locator("#source-focus")).to_have_text("默认值")
        page.locator("#origin-title").click()
        expect(page.locator("#provenance")).to_contain_text("生产数据弹性20%")
        widths()
        page.locator("#eta1").fill("0.4")
        expect(page.locator("#source-eta1")).to_contain_text("不符")
        self.assertFalse(page.locator("#study").evaluate("form => form.checkValidity()"))
        page.locator("#origin-title").click()
        prepare("政府只补贴创新部门95%的算力支出，能否同时改善数据共享并提高福利？")
        expect(page.locator("#study")).to_be_visible()
        expect(page.locator("#source-focus")).to_have_text("问题指定")
        page.locator("#run").click()
        expect(page.locator("#primary-answer")).to_contain_text("95%")
        expect(page.locator("#primary-answer")).to_contain_text("未同时改善")
        expect(page.locator("#scenario-answer")).to_contain_text("3 组未同时改善")
        expect(page.locator("#grid-answer")).to_contain_text("14 个同时改善")
        page.emulate_media(media="print")
        expect(page.locator("#primary-answer")).to_be_visible()
        expect(page.locator("#scenario-answer")).to_be_visible()
        expect(page.locator("#grid-answer")).to_be_visible()
        page.emulate_media(media="screen")
        page.locator("#edit").click()
