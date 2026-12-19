"""Browser acceptance of robust choice, including stale input and empty domains."""

import os
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.jsonio import decode_json
from econspec.server import make_server


class ChoiceBrowser(unittest.TestCase):
    def test_choices(self):
        with make_server(0) as server, sync_playwright() as pw:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(locale="zh-CN", viewport={"width": 1360, "height": 970})
                page.set_default_timeout(7000)
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.on(
                    "console",
                    lambda msg: (
                        errors.append(msg.text)
                        if msg.type == "error" and "status of 400" not in msg.text
                        else None
                    ),
                )
                page.goto(f"http://127.0.0.1:{server.server_port}/research")
                page.locator('a[href="/choose"]').click()
                expect(page.locator("#nominal .choice")).to_contain_text("26.09")
                expect(page.locator("#nominal .takeaway")).to_contain_text("超支")
                expect(page.locator("#robust .choice")).to_contain_text("15.346")
                expect(page.locator("#cases tr")).to_have_count(3)
                expect(page.locator("#points tr")).to_have_count(17)
                expect(page.locator("#plot path")).to_have_count(2)
                for width in (1360, 961, 790, 641, 390, 320):
                    page.set_viewport_size({"width": width, "height": 970})
                    page.evaluate(
                        "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"
                    )
                    self.assertLessEqual(
                        page.evaluate("document.documentElement.scrollWidth"), width
                    )
                    if width in (1360, 390) and (folder := os.getenv("ECONSPEC_SCREENSHOTS")):
                        page.screenshot(path=Path(folder) / f"choice-{width}.png", full_page=True)
                page.locator("#inspect").select_option("robust")
                expect(page.locator("#cases .down")).to_have_count(0)
                page.locator("#metric").select_option("objective")
                expect(page.locator("#worst")).to_contain_text("最小增益")
                page.locator("#plot").click()
                expect(page.locator("#inspect")).to_have_value("grid")
                page.locator("#rate").press("End")
                expect(page.locator("#position")).to_have_text("80%")
                with page.expect_download() as exported:
                    page.locator("#download").click()
                record = decode_json(exported.value.path().read_bytes())
                self.assertEqual(replay(record)["status"], "reproduced")
                page.locator("#constraint").select_option("closer_to_planner")
                expect(page.locator("#results")).to_be_hidden()
                expect(page.locator("#download")).to_be_hidden()
                page.locator("#run").click()
                expect(page.locator("#robust .choice")).to_have_text("0%")
                page.locator("#advanced summary").click()
                page.locator("#add").click()
                page.locator("#run").click()
                expect(page.locator("#error")).to_contain_text("至少一个")
                page.locator("#scenarios button").last.click()
                page.locator("#budget").fill("0")
                page.locator("#lower").fill("10")
                page.locator("#run").click()
                expect(page.locator("#nominal .badge")).to_have_text("未找到可行样本")
                expect(page.locator("#inspect")).to_have_value("reference")
                page.locator("#upper").fill("5")
                page.locator("#run").click()
                expect(page.locator("#error")).to_contain_text("下限")
                expect(page.locator("#download")).to_be_hidden()
                page.locator("#reset").click()
                expect(page.locator("#robust .choice")).to_contain_text("15.346")
                self.assertFalse(errors)
            finally:
                browser.close()
                server.shutdown()
                thread.join()
