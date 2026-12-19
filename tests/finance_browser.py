"""Funding choices and portable evidence in the local browser."""

import os
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.jsonio import decode_json
from econspec.server import make_server


class FinanceBrowser(unittest.TestCase):
    def test_funding_and_empty_search(self):
        with make_server(0) as server, sync_playwright() as pw:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(headless=True)
            try:
                p = browser.new_page(locale="zh-CN", viewport={"width": 1360, "height": 960})
                p.set_default_timeout(8000)
                errors = []
                p.on("pageerror", lambda e: errors.append(str(e)))
                p.on("console", lambda e: errors.append(e.text) if e.type == "error" else None)
                p.goto(f"http://127.0.0.1:{server.server_port}/choose")
                p.locator("a[href='/finance']").click()
                q = p.locator
                expect(q("#headline")).to_contain_text("5 个税率候选")
                expect(q("#choices tr")).to_have_count(5)
                expect(q("#choices tr").first).to_contain_text("15.853")
                expect(q("#choices tr").first).to_contain_text("-0.008485")
                expect(q("#graph circle")).to_have_count(1)
                expect(q("#points tr")).to_have_count(37)
                for width in (1360, 961, 768, 642, 390, 320):
                    p.set_viewport_size({"width": width, "height": 960})
                    p.evaluate(
                        "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"
                    )
                    self.assertLessEqual(p.evaluate("document.documentElement.scrollWidth"), width)
                    if width in (1360, 390) and (folder := os.getenv("ECONSPEC_SCREENSHOTS")):
                        p.screenshot(path=Path(folder) / f"finance-{width}.png", full_page=True)
                q("#choices button").last.click()
                expect(q("#case")).to_have_value("4")
                expect(q("#reading")).to_contain_text("4.279")
                with p.expect_download() as saved:
                    q("#save").click()
                record = decode_json(saved.value.path().read_bytes())
                self.assertEqual(replay(record)["status"], "reproduced")
                q("#upper").fill("1")
                expect(q("#save")).to_be_hidden()
                q("#run").click()
                expect(q("#choices tr").first).to_contain_text("未发现平衡点")
                expect(q("#graph circle")).to_have_count(0)
                q("#innovation_compute").fill("0")
                q("#run").click()
                expect(q("#choices tr").first).to_contain_text("零税已平衡")
                q("#more summary").click()
                q("#caps").fill("1, 2")
                q("#run").click()
                expect(q("#error")).to_contain_text("逐档降低")
                expect(q("#results")).to_be_hidden()
                q("#reset").click()
                expect(q("#headline")).to_contain_text("4 档出现福利由升转降")
                self.assertEqual(errors, [])
            finally:
                browser.close()
                server.shutdown()
                thread.join()
