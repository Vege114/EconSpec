"""Optional Chromium checks for the live solver and offline paper reader."""

import json
import tempfile
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.proof import lean_executable
from econspec.report import lab_data, offline_html
from econspec.server import make_server


class PaperBrowser(unittest.TestCase):
    def test_live_and_offline(self):
        with (
            make_server(0) as server,
            sync_playwright() as pw,
            tempfile.TemporaryDirectory() as tmp,
        ):
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(locale="zh-CN", viewport={"width": 1360, "height": 960})
                issues = []
                page.on("pageerror", lambda err: issues.append(str(err)))
                page.on(
                    "console", lambda msg: issues.append(msg.text) if msg.type == "error" else None
                )
                origin = f"http://127.0.0.1:{server.server_port}"
                page.goto(origin + "/#editor")
                page.locator("#load-data").click()
                expect(page.locator("#result")).to_contain_text("1.69738389")
                page.locator("#compile").click()
                expect(page.locator("#result")).to_contain_text("15_or_17")
                page.locator("nav a[href='/data-compute']").click()
                expect(page.locator("body")).to_have_attribute("data-ready", "true")
                expect(page.locator("#overview")).to_contain_text("17.98")
                page.locator("#tune").click()
                page.locator("#no-privacy").click()
                expect(page.locator("#overview-body")).to_have_attribute("aria-busy", "false")
                at_zero = self.export(page)
                self.assertEqual(at_zero["result"]["market"]["d"], 3.25)
                self.assertEqual(at_zero["result"]["planner"]["d"], 3.25)
                page.locator("#low-privacy").click()
                page.locator("#p-eta1").fill("0.9")
                expect(page.locator("#overview-body")).to_have_attribute("aria-busy", "false")
                record = self.export(page)
                self.assertEqual(record["arguments"]["model"]["parameters"]["phi"], 0.01)
                self.assertGreater(
                    record["result"]["market"]["d"], record["result"]["planner"]["d"]
                )
                page.locator("#reset").click()
                expect(page.locator("#overview")).to_contain_text("表 1 基准")
                page.goto(origin + "/data-compute#figures-5")
                page.locator("#range-eta1").fill("85")
                page.locator("#range-eta2").fill("25")
                page.locator("#refs").uncheck()
                expect(page.locator("#range-eta1")).to_have_attribute("aria-valuetext", "0.90")
                page.locator("#refs").check()
                page.locator("#apply-eta1").click()
                expect(page.locator("#overview-body")).to_have_attribute("aria-busy", "false")
                record = self.export(page)
                params = record["arguments"]["model"]["parameters"]
                self.assertEqual((params["eta1"], params["eta2"], params["phi"]), (0.9, 0.65, 0.01))
                self.assertGreater(
                    record["result"]["market"]["d"], record["result"]["planner"]["d"]
                )
                page.locator("#reset").click()
                expect(page.locator("#overview")).to_contain_text("表 1 基准")
                self.inspect(page)
                if lean_executable():
                    page.locator("#lean-run").click()
                    expect(page.locator("#lean-status")).to_contain_text(
                        "已通过四项核验", timeout=90000
                    )

                report = Path(tmp) / "index.html"
                report.write_text(offline_html(lab_data()), encoding="utf-8")
                page.context.set_offline(True)
                page.goto(report.as_uri())
                expect(page.locator("body")).to_have_attribute("data-ready", "true")
                expect(page.locator("#tune")).not_to_be_visible()
                self.export(page)
                self.inspect(page)
                page.emulate_media(media="print")
                page.evaluate("printPages()")
                expect(page.locator(".sheet")).to_have_count(14)
                expect(page.locator(".sheet .chart svg")).to_have_count(38)
                self.assertTrue(
                    page.evaluate("""Array.from(document.querySelectorAll('.sheet')).every(
                    s=>s.querySelector('.print-content').getBoundingClientRect().bottom
                    <s.querySelector('.folio').getBoundingClientRect().top)""")
                )
                self.assertEqual(issues, [])
            finally:
                browser.close()
                server.shutdown()
                thread.join(timeout=5)

    def export(self, page):
        with page.expect_download() as event:
            page.locator("#export-result").click()
        record = json.loads(Path(event.value.path()).read_bytes())
        self.assertEqual(replay(record)["status"], "reproduced")
        return record

    def inspect(self, page):
        page.locator("nav a[href='#tables']").click()
        expect(page.locator(".detail-table tbody tr")).to_have_count(14)
        page.locator("#differences").check()
        expect(page.locator(".detail-table tbody tr")).to_have_count(1)
        page.locator("#tables a[href='#tables-3']").click()
        expect(page.locator(".detail-table tbody tr")).to_have_count(28)
        page.locator("#tables a[href='#tables-A1']").click()
        page.locator("#cost").select_option("1")
        expect(page.locator("#tables")).to_contain_text("12 / 16")
        page.locator("nav a[href='#figures']").click()
        for n, count in [(2, 4), (3, 6), (4, 6), (5, 2), (6, 4), (7, 4), (9, 6), (10, 6)]:
            page.locator(f"#figures a[href='#figures-{n}']").click()
            expect(page.locator("#figures h2").first).to_contain_text(f"图 {n}")
            expect(page.locator("#figures .chart svg")).to_have_count(count)
            if n == 5:
                page.locator("#range-eta1").fill("90")
                expect(page.locator("#x-eta1")).to_have_text("0.95")
                expect(page.locator(".chart[data-parameter='eta1']")).to_contain_text("4.1068")
            if n in (9, 10):
                page.locator("#mode").select_option("figure")
                expect(page.locator("#figures h2").first).to_contain_text(
                    "34 / 34" if n == 9 else "33 / 36"
                )
        page.locator("#refs").uncheck()
        expect(page.locator("#figures .chart circle title")).to_have_count(0)
        with page.expect_download() as event:
            page.locator("#download-curve").click()
        self.assertIn("W_plotted", Path(event.value.path()).read_text())
        for width in (320, 390, 590, 680, 900, 1280):
            page.set_viewport_size({"width": width, "height": 920})
            for section in ("overview", "tables", "figures", "extensions", "methods"):
                page.locator(f"nav a[href='#{section}']").click()
                expect(page.locator("#" + section)).to_be_visible()
                self.assertEqual(
                    page.evaluate("document.documentElement.scrollWidth"), width, (width, section)
                )


if __name__ == "__main__":
    unittest.main()
