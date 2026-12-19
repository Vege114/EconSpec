"""Local model discovery, evidence labels, on-demand runs and downloadable records."""

import json
import os
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import call_tool, replay
from econspec.server import make_server


class LibraryBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = cls.enterClassContext(make_server(0))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, timeout=5)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/library"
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

    def item(self, key):
        return self.q(f'#entries [data-id="{key}"]')

    def select(self, key):
        self.item(key).click()
        expect(self.q("#identifier")).to_have_text(key)

    def download(self, button, expected):
        with self.page.expect_download() as handle:
            self.q("#" + button).click()
        self.assertEqual(handle.value.suggested_filename, expected)
        return handle.value.path().read_bytes()

    def shot(self, name):
        if target := os.getenv("ECONSPEC_SCREENSHOTS"):
            self.page.screenshot(path=str(Path(target) / (name + ".png")), full_page=True)

    def test_find_filter_read(self):
        q = self.q
        calls = []
        self.page.on("request", lambda req: calls.append(req.url) if req.method == "POST" else None)
        self.page.goto(self.url)
        expect(q("#identifier")).to_have_text("redistribution")
        expect(q("#proof-label")).to_contain_text("有对应的 Lean")
        expect(q("#proof-note")).to_be_visible()
        self.shot("library")
        q("#query").fill("international trade")
        expect(q("#identifier")).to_have_text("factor_trade")
        trade = {"query": "international trade"}
        expect(q("#entries [role=option]")).to_have_count(
            call_tool("search_library", trade)["count"]
        )
        self.item("factor_trade").press("ArrowDown")
        expect(q("#identifier")).to_have_text("compute_trade")
        expect(q("#web")).to_have_attribute("href", "/models#compute_trade")
        expect(q("#numeric")).not_to_be_empty()
        expect(q("#source")).not_to_be_empty()
        expect(q("#proof-label")).to_contain_text("无直接对应")
        q("#mechanism").select_option("compute")
        trade["mechanism"] = "compute"
        expect(q("#entries [role=option]")).to_have_count(
            call_tool("search_library", trade)["count"]
        )
        q("#proof").select_option("lean")
        expect(q("#empty")).to_be_visible()
        expect(q("#detail")).to_be_hidden()
        q("#show-all").click()
        expect(q("#identifier")).to_have_text("redistribution")
        self.item("redistribution").press("End")
        expect(q("#entries [role=option]").last).to_be_focused()
        q("#finder").get_by_text("创新补贴的预算约束").click()
        self.select("budget_choice")
        expect(q("#numeric")).to_contain_text("全局最优")
        expect(q("#settings")).to_contain_text("补贴率范围 0% 至 80%")
        q("#tags").get_by_text("财政预算").click()
        expect(q("#query")).to_have_value("")
        expect(q("#mechanism")).to_have_value("budget")
        expect(q("#identifier")).to_have_text("budget_choice")
        q("#reset").click()
        q("#paper").select_option("xie_wei_li_2026")
        q("#category").select_option("extension")
        q("#solver").select_option("closed_form")
        expect(q("#identifier")).to_have_text("growth")
        self.assertTrue(calls and all(url.endswith("/search_library") for url in calls))

    def test_download_and_replay(self):
        q = self.q
        key = "economic_system"
        self.page.goto(self.url + "#" + key)
        expect(q("#identifier")).to_have_text(key)
        expect(q("#outcome")).to_be_hidden()
        detail = call_tool("search_library", {"id": key})
        sample = self.download("example-download", key + ".json")
        self.assertEqual(json.loads(sample), detail["example"])
        q("#input summary").click()
        args = self.download("arguments-download", key + "-arguments.json")
        self.assertEqual(json.loads(args), detail["arguments"])
        expect(q("#command")).to_contain_text("solve")
        q("#input summary").click()
        with self.page.expect_response("**/api/export_library") as response:
            q("#execute").click()
        expect(q("#run-status")).to_have_text("候选点已核验")
        expect(q("#takeaway")).to_contain_text("全局最优性尚未证明")
        record = self.download("record-download", key + "-run.json")
        self.assertEqual(record, response.value.body())
        parsed = json.loads(record)
        self.assertEqual(parsed["format_version"], "2")
        self.assertEqual(parsed["tool"], detail["items"][0]["mcp"])
        self.assertEqual(replay(parsed)["status"], "reproduced")
        q("#replay").click()
        expect(q("#replay-status")).to_have_text("复算结果一致")
        self.shot("library-candidate")
        q("#output summary").click()
        expect(q("#result-json")).to_contain_text("optimality_proved")
        self.select("privacy_certificate")
        expect(q("#outcome")).to_be_hidden()
        expect(q("#result-json")).to_be_empty()
        q("#execute").click()
        expect(q("#run-status")).to_have_text("证书未核验")
        expect(q("#takeaway")).to_contain_text("单独运行 Lean")
        self.select("production_certificate")
        expect(q("#web")).to_be_hidden()

    def test_recovery_and_out_of_order_responses(self):
        q = self.q
        self.page.goto(self.url + "#missing_case")
        expect(q("#error")).to_contain_text("重新选择")
        expect(q("#detail")).to_be_hidden()
        self.select("redistribution")
        failure = {"error": {"code": "invalid_query", "path": "query", "message": "模拟错误"}}
        self.page.route(
            "**/api/search_library", lambda route: route.fulfill(status=400, json=failure), times=1
        )
        q("#search").click()
        expect(q("#error")).to_contain_text("模拟错误")
        expect(q("#web")).to_be_hidden()
        q("#search").click()
        expect(q("#identifier")).to_have_text("redistribution")
        pending = []
        self.page.route("**/api/search_library", lambda route: pending.append(route), times=1)
        with self.page.expect_request("**/api/search_library"):
            q("#query").fill("international trade")
        q("#reset").click()
        expect(q("#identifier")).to_have_text("redistribution")
        pending.pop().fulfill(json=call_tool("search_library", {"query": "international trade"}))
        expect(q("#identifier")).to_have_text("redistribution")
        self.page.route("**/api/search_library", lambda route: pending.append(route), times=1)
        with self.page.expect_request("**/api/search_library"):
            self.item("optimization_consumer").click()
        expect(q("#reading")).to_contain_text("读取示例")
        self.select("optimization_firm")
        pending.pop().fulfill(json={"items": []})
        expect(q("#identifier")).to_have_text("optimization_firm")
        self.page.route("**/api/export_library", lambda route: pending.append(route), times=1)
        with self.page.expect_request("**/api/export_library"):
            q("#execute").click()
        expect(q("#execute")).to_be_disabled()
        self.select("innovation_study")
        pending.pop().fulfill(json={"result": {}})
        expect(q("#outcome")).to_be_hidden()
        expect(q("#run-error")).to_be_hidden()
        self.page.route(
            "**/api/export_library", lambda route: route.fulfill(status=400, json=failure), times=1
        )
        q("#execute").click()
        expect(q("#run-error")).to_contain_text("模拟错误")
        expect(q("#record-download")).to_be_hidden()
        q("#execute").click()
        expect(q("#takeaway")).to_contain_text("主设定")
        expect(q("#run-error")).to_be_hidden()
        q("#query").fill("unknown test")
        expect(q("#record-download")).to_be_hidden()
        expect(q("#empty")).to_be_visible()

    def test_responsive_and_workbench(self):
        q = self.q
        self.page.goto(self.url + "#factor_trade")
        expect(q("#identifier")).to_have_text("factor_trade")
        q("#execute").click()
        q("#output summary").click()
        q("#input summary").click()
        for width in (1100, 960, 801, 800, 768, 641, 640, 390, 320):
            self.page.set_viewport_size({"width": width, "height": 840})
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)
        expect(q("#filters")).to_be_hidden()
        q("#toggle").click()
        expect(q("#filters")).to_be_visible()
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 320)
        q("#toggle").click()
        q("#back").click()
        expect(self.item("factor_trade")).to_be_focused()
        self.select("production_network")
        expect(q("#detail")).to_be_in_viewport()
        q("#execute").click()
        expect(q("#metrics")).to_contain_text("grain")
        self.shot("library-mobile")
        q("#web").click()
        expect(self.page).to_have_url(self.url.replace("/library", "/models#production_network"))
        expect(q("#status")).to_contain_text("均衡通过核验")

    def test_bundled_examples(self):
        q = self.q
        self.page.goto(self.url)
        entries = call_tool("search_library", {})["items"]
        expect(q("#entries [role=option]")).to_have_count(len(entries))
        for item in entries:
            with self.subTest(example=item["id"]):
                self.select(item["id"])
                expect(q("#numeric")).to_have_text(item["numeric_scope"])
                if item["proof"] == "lean":
                    expect(q("#lean")).to_have_text(item["lean_scope"])
                # A full 361-point scan can outlast Playwright's default
                # five-second UI assertion on a shared CI runner.
                with self.page.expect_response("**/api/export_library", timeout=60000) as request:
                    q("#execute").click()
                response = request.value
                self.assertTrue(response.ok, f"{item['id']} returned HTTP {response.status}")
                result = response.json()
                self.assertEqual(result["tool"], item["mcp"])
                if item["id"] == "policy_regions":
                    summary = result["result"]["summary"]
                    self.assertEqual(summary["attempted"], 361)
                    self.assertEqual(summary["verified"], 361)
                    self.assertEqual(summary["joint_improvements"], 42)
                expect(q("#outcome")).to_be_visible()
                expect(q("#metrics")).not_to_be_empty()
                self.assertNotRegex(
                    q("#metrics").inner_text(), r"NaN|undefined|\[object Object\]|—"
                )
                if item["id"] == "policy_portfolio":
                    q("#replay").click()
                    expect(q("#replay-status")).to_have_text("复算结果一致")
                    self.shot("library-portfolio")
                if item["id"] == "cournot":
                    expect(q("#run-status")).to_have_text("候选点已核验")
                    self.assertEqual(
                        dict(
                            zip(
                                q("#metrics dt").all_text_contents(),
                                q("#metrics dd").all_text_contents(),
                                strict=True,
                            )
                        ),
                        {"x": "3", "y": "3", "P": "8"},
                    )
