"""Optional end-to-end smoke test. Run python -m tests.browser with Playwright Chromium."""

import json
import re
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.proof import lean_executable
from econspec.server import make_server


class BrowserFlow(unittest.TestCase):
    def test_interactive_lab(self):
        with make_server(0) as server, sync_playwright() as playwright:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(locale="zh-CN")
                self.check_flow(page, f"http://127.0.0.1:{server.server_port}/")
                browser.close()
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def check_flow(self, page, url):
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        def element(key):
            return page.locator("#" + key)

        def click(key):
            element(key).click()

        def save(key):
            with page.expect_download() as info:
                click(key)
            record = json.loads(Path(info.value.path()).read_bytes())
            self.assertEqual(replay(record)["status"], "reproduced")
            return record["result"]

        page.goto(url)
        expect(element("price1")).to_have_text("1.1600")
        for width in (320, 375, 390, 590, 768, 840, 1024, 1280, 1440):
            page.set_viewport_size({"width": width, "height": 950})
            self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), width)
        self.assertEqual(save("save")["after"]["prices"]["x"], "29/25")
        click("exact")
        expect(element("allocations")).to_contain_text("224/29")
        click("derivation")
        expect(element("details")).to_contain_text("29/25")
        click("close")
        click("show-proof")
        expect(element("lean-source")).to_contain_text("model.Certificate 2 1 (29/25)")
        if lean_executable():
            click("check-proof")
            expect(element("proof-state")).to_contain_text("核验通过", timeout=90000)
            self.assertEqual(save("check-proof")["status"], "checked")
        click("close")

        element("alphaA").fill("30")
        expect(element("change")).to_have_text("0.00%")
        element("alphaB").fill("70")
        expect(element("change")).to_have_text("-16.00%")
        element("amount").fill("0")
        expect(element("change")).to_have_text("0.00%")
        click("box-mode")
        element("alphaA").fill("50")
        element("alphaB").fill("50")
        expect(element("chart")).to_contain_text("E = ω")
        element("amount").fill("1")
        expect(element("lab")).to_have_attribute("aria-busy", "false")
        expect(element("chart")).not_to_contain_text("E = ω")
        click("price-mode")
        # A change of just 1/49500 must not disappear in four-place rounding.
        element("alphaA").fill("51")
        for key, value in [("ax", "50"), ("bx", "50"), ("ay", "2"), ("by", "1")]:
            element(key).fill(value)
            element(key).blur()
        expect(element("price0")).to_have_text("0.03071")
        expect(element("price1")).to_have_text("0.03073")
        click("reset")
        expect(element("price1")).to_have_text("1.1600")

        page.locator('nav [href="#claims"]').click()
        expect(element("summary")).to_contain_text("找到反例")
        self.assertEqual(save("save-search")["checked"], 25)
        element("when").select_option("recipient_share_higher")
        click("search")
        expect(element("summary")).to_contain_text("当前网格未发现反例")
        element("when").select_option("any")
        element("grid").fill("1/2,0.5")
        click("search")
        expect(element("summary")).to_contain_text("互不重复")
        element("grid").fill("0.2,0.5,0.8")
        click("search")
        click("apply-witness")
        expect(element("price1")).to_have_text("0.7600")

        page.locator('nav [href="#claims"]').click()
        element("grid").fill("1/3,2/3")
        click("search")
        click("load-witness")
        expect(element("result")).to_contain_text("13/15")
        click("load-three")
        expect(element("spec")).to_have_value(re.compile("food"))
        click("solve")
        expect(element("result")).to_contain_text("528/593")
        self.assertTrue(save("save-editor")["checks"]["valid"])
        click("compile")
        expect(element("result")).to_contain_text("market_matrix")
        self.assertEqual(save("save-editor")["numeraire"], "cloth")
        element("spec").fill('{"goods":1,"goods":2}')
        click("solve")
        expect(element("result")).to_contain_text("Repeated key")
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
