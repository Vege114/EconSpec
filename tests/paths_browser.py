"""Checks for time-indexed paths, model boundaries and distinct candidate formats."""

import csv
import io
import json
import os
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from econspec import replay
from econspec.server import make_server


class PathsBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = cls.enterClassContext(make_server(0))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, timeout=5)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/paths"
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
        self.page.set_default_timeout(8000)

    def tearDown(self):
        self.assertFalse([e for e in self.errors if "400 (Bad Request)" not in e], self.errors)

    def open(self, key):
        with self.page.expect_response("**/api/export_experiment") as response:
            self.page.goto(self.url + ("#" + key if key else ""))
        expect(self.q("#outcome")).to_be_visible()
        self.original = response.value.body()
        expect(self.q("#equations tr").first).to_be_attached()
        self.assertNotRegex(
            self.q("#outcome").text_content(), r"NaN|Infinity|undefined|\[object Object\]"
        )

    def widths(self):
        for width in (1024, 960, 836, 835, 791, 641, 640, 480, 390, 320, 1360):
            self.page.set_viewport_size({"width": width, "height": 980})
            self.page.evaluate(
                "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))"
            )
            self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), width)

    def shot(self, name):
        if target := os.getenv("ECONSPEC_SCREENSHOTS"):
            self.page.screenshot(path=str(Path(target) / (name + ".png")), full_page=True)

    def file(self, button, name):
        with self.page.expect_download() as save:
            self.q("#" + button).click()
        self.assertEqual(save.value.suggested_filename, name)
        return save.value.path().read_bytes()

    def check_candidate(self, key, checker):
        q = self.q
        q("#audit summary").click()
        with self.page.expect_response("**/api/" + checker) as result:
            q("#perturb").click()
        self.assertFalse(result.value.json()["valid"])
        expect(q("#audit-status")).to_contain_text("未通过核验")
        expect(q("#residuals tr.down").first).to_be_visible()
        saved = self.file("download", key + "-run.json")
        self.assertEqual(saved, self.original)
        record = json.loads(saved)
        self.assertEqual(record["format_version"], "2")
        self.assertEqual(replay(record)["status"], "reproduced")
        self.assertEqual(
            json.loads(self.file("download-model", key + ".json")), record["arguments"]["model"]
        )
        q("#restore").click()
        expect(q("#audit-status")).to_contain_text("核验通过")
        q("#replay").click()
        expect(q("#replay-status")).to_contain_text("一致")
        q("#audit summary").click()
        return record["result"]["solution"]

    def test_growth(self):
        self.open("")
        q = self.q
        expect(q("#answer-title")).to_contain_text("第 3 至 6 期")
        expect(q("#answer")).to_contain_text("第 7 期")
        expect(q("#facts")).to_contain_text("+5.24%")
        expect(q("#path-chart .line")).to_have_count(2)
        expect(q("#horizons tbody tr")).to_have_count(6)
        self.shot("paths-growth")
        if target := os.getenv("ECONSPEC_SCREENSHOTS"):
            q("#outcome > section").first.screenshot(path=str(Path(target) / "paths-preview.png"))
        q("#path-chart").press("ArrowRight")
        expect(q("#date")).to_have_text("第 1 期")
        q("#path-chart").press("End")
        expect(q("#date")).to_have_text("第 15 期")
        expect(q("#page")).to_have_text("2 / 2")
        q("#milestones").get_by_text("补贴生效").click()
        expect(q("#date")).to_have_text("第 3 期")
        expect(q("#period-note")).to_contain_text("25%")
        q("#measure").select_option("knowledge")
        q("#observations button").nth(7).click()
        expect(q("#date")).to_have_text("第 7 期")
        expect(q("#values")).to_contain_text("1.244")
        q("#display").select_option("difference")
        expect(q("#path-chart .line")).to_have_count(1)
        q("#scenario").select_option("permanent")
        expect(q("#values")).to_contain_text("1.329")
        expect(q("#answer-title")).to_contain_text("第 3 至 6 期")
        solution = self.check_candidate("knowledge_growth", "verify_knowledge_growth")
        contents = self.file("download-data", "knowledge_growth-permanent.csv").decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(contents)))
        self.assertEqual(len(rows), 16)
        self.assertEqual(
            float(rows[7]["立即永久期初知识"]), solution["permanent"]["path"][7]["knowledge"]
        )
        q("#variation").click()
        expect(q("#answer")).to_contain_text("3 期暂停研发")
        expect(q("#stage")).to_have_text("暂停研发")
        q("#parameters summary").click()
        self.widths()

    def test_infeasible_and_unavailable_references(self):
        self.open("knowledge_growth")
        q = self.q
        q("#p-rate").fill("4/5")
        expect(q("#download")).to_be_hidden()
        q("#run").click()
        expect(q("#warning")).to_contain_text("立即永久不可用")
        expect(q('#scenario option[value="permanent"]')).to_have_count(0)
        expect(q("#download")).to_be_visible()
        q("#p-timing").select_option("permanent")
        q("#run").click()
        expect(q("#error")).to_contain_text("正消费")
        expect(q("#outcome")).to_be_hidden()
        q("#p-rate").fill("1/4")
        q("#p-periods").fill("3")
        q("#run").click()
        expect(q("#error")).to_contain_text("最后一次政策切换")
        q("#reset").click()
        expect(q("#warning")).to_be_hidden()
        expect(q("#path-chart")).to_be_visible()

    def test_tiny_permanent_subsidy_is_not_exact_growth_equality(self):
        self.open("knowledge_growth")
        q = self.q
        expect(q("#answer")).to_contain_text("长期增长率相同")
        q("#p-timing").select_option("permanent")
        q("#p-rate").fill("1e-35")
        q("#run").click()
        expect(q("#answer")).to_contain_text("当前数值精度下无法分辨")
        expect(q("#period-note")).to_contain_text("1e-33%")
        q("#measure").select_option("rate")
        expect(q("#values dd").first).to_have_text("1e-33%")
        expect(q("#values dd").last).to_have_text("+1e-33 个百分点")

    def test_ramsey_and_custom_horizon(self):
        self.open("ramsey")
        q = self.q
        expect(q("#answer-title")).to_contain_text("第 4 期")
        expect(q("#answer")).to_contain_text("1.166556")
        expect(q("#answer")).to_contain_text("1.191032")
        expect(q("#boundary")).to_contain_text("负")
        q("#milestones").get_by_text("生产率变化").click()
        expect(q("#date")).to_have_text("第 4 期")
        self.shot("paths-ramsey")
        self.check_candidate("ramsey", "verify_ramsey")
        q("#variation").click()
        expect(q("#boundary")).to_contain_text("终端资本也为零")
        q("#measure").select_option("next_capital")
        q("#path-chart").press("End")
        expect(q("#values dd").first).to_have_text("0")
        q("#p-start").fill("10")
        q("#run").click()
        expect(q("#error")).to_contain_text("超出总期数")
        q("#manual").check()
        q("#productivity").fill("1，1 1.1")
        q("#baseline_productivity").fill("1")
        q("#run").click()
        expect(q("#error")).to_contain_text("同长")
        q("#productivity").fill("1")
        q("#run").click()
        expect(q("#answer-title")).to_contain_text("相同")
        expect(q("#period")).to_be_disabled()
        expect(q("#observations tbody tr")).to_have_count(1)
        q("#productivity").fill("1 " * 25 + "11/10")
        q("#baseline_productivity").fill("1 " * 26)
        q("#run").click()
        expect(q("#answer-title")).to_contain_text("第 25 期")
        q("#next-page").click()
        expect(q("#date")).to_have_text("第 12 期")
        q("#path-chart").press("End")
        expect(q("#page")).to_have_text("3 / 3")
        expect(q("#observations tbody tr")).to_have_count(2)
        self.widths()

    def test_ramsey_chart_and_csv_use_compiled_productivity(self):
        self.open("ramsey")
        q = self.q
        # Both fractions reduce to 3. Parsing the two integers separately
        # would produce a false one-ULP shock, then Infinity / Infinity.
        ratios = ["27021597764222979/9007199254740993", "9" * 310 + "/" + "3" * 310]
        q("#manual").check()
        q("#productivity").fill(" ".join(ratios))
        q("#baseline_productivity").fill("3 3")
        q("#run").click()
        expect(q("#answer-title")).to_contain_text("两条生产率路径相同")
        q("#measure").select_option("productivity")
        expect(q("#path-chart .shade")).to_have_count(0)
        expect(q("#values dd")).to_have_text(["3", "3", "0"])
        q("#later").click()
        expect(q("#values dd")).to_have_text(["3", "3", "0"])
        csv_data = self.file("download-data", "ramsey-candidate.csv").decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(csv_data)))
        self.assertEqual([r["冲击生产率"] for r in rows], ["3", "3"])
        self.assertEqual([r["生产率差值"] for r in rows], ["0", "0"])
        self.assertEqual(
            json.loads(self.file("download-model", "ramsey.json"))["productivity"], ratios
        )

    def test_ramsey_stationary_path_does_not_magnify_solver_noise(self):
        self.open("ramsey")
        q = self.q
        # At k=c=A=1 and zero depreciation, beta*R=1. With the matching
        # bequest weight the exact path has zero saving at every date.
        q("#p-horizon").fill("80")
        q("#p-shock").fill("1")
        q("#parameters summary").click()
        for field, value in {
            "alpha": "1/4",
            "beta": "4/5",
            "delta": "0",
            "sigma": "1",
            "initial_capital": "1",
            "bequest_weight": "5/4",
        }.items():
            q("#p-" + field).fill(value)
        q("#run").click()
        expect(q("#answer-title")).to_contain_text("两条生产率路径相同")
        for metric in ("saving_rate", "investment", "capital"):
            q("#measure").select_option(metric)
            points = q("#path-chart .line").first.get_attribute("points")
            heights = [float(point.split(",")[1]) for point in points.split()]
            self.assertLess(max(heights) - min(heights), 1, metric)
        q("#measure").select_option("saving_rate")
        q("#display").select_option("difference")
        expect(q("#values dd").last).to_have_text("0 个百分点")

    def test_generation_welfare(self):
        self.open("generations")
        q = self.q
        expect(q("#facts")).to_contain_text("+25%")
        expect(q("#facts")).to_contain_text("-4.3164%")
        expect(q("#answer")).to_contain_text("12.5")
        expect(q("#display")).to_be_hidden()
        expect(q("#horizons tbody tr")).to_have_count(4)
        self.shot("paths-generations")
        q("#measure").select_option("retirement_consumption")
        expect(q("#definition")).to_contain_text("t + 1")
        q("#path-chart").press("End")
        expect(q("#stage")).to_have_text("第 7 代")
        expect(q("#period-note")).to_contain_text("第 8 期退休")
        self.check_candidate("generations", "verify_olg")
        q("#variation").click()
        expect(q("#facts")).to_contain_text("+4.9017%")
        q("#later").click()
        expect(q("#values")).to_contain_text("-0.46908%")
        self.page.set_viewport_size({"width": 390, "height": 900})
        self.shot("paths-mobile")
        q("#parameters summary").click()
        self.widths()
        q("#p-periods").fill("1")
        q("#run").click()
        expect(q("#period")).to_be_disabled()
        expect(q("#horizons tbody tr")).to_have_count(3)

    def test_exact_payroll_rates_and_large_percentages(self):
        self.open("generations")
        q = self.q
        q("#p-payroll_tax").fill("1/3")
        q("#run").click()
        expect(q("#answer-title")).to_contain_text("1/3")
        expect(q("#answer-title")).to_contain_text("33.333%")
        q("#parameters summary").click()
        for field, value in {
            "periods": "1",
            "productivity": "1",
            "population_growth": "0",
            "depreciation": "0",
            "initial_capital": "1",
            "baseline_tax": "0.99999999999999998",
            "payroll_tax": "0.99999999999999999",
        }.items():
            q("#p-" + field).fill(value)
        q("#run").click()
        expect(q("#answer-title")).to_contain_text("0.99999999999999998")
        expect(q("#answer-title")).to_contain_text("0.99999999999999999")
        expect(q("#answer-title")).not_to_contain_text("100%")
        expect(q("#facts")).to_contain_text("-37.004%")
        # The steady-state consumption equivalent is finite. Multiplying
        # its binary64 representation by 100 would overflow.
        for field, value in {
            "alpha": "0.946",
            "productivity": "1e8",
            "depreciation": "1",
            "baseline_tax": "0.99999999999999999",
            "payroll_tax": "0",
        }.items():
            q("#p-" + field).fill(value)
        q("#run").click()
        expect(q("#facts")).to_contain_text("+3.2428e+308%")
        expect(q("#horizons")).to_contain_text("+3.2428e+308%")
        self.assertNotRegex(q("#outcome").inner_text(), r"NaN|Infinity|undefined")

    def test_large_population_axis_padding_remains_finite(self):
        self.open("generations")
        q = self.q
        q("#p-periods").fill("80")
        q("#p-population_growth").fill("7978")
        q("#run").click()
        expect(q("#outcome")).to_be_visible()
        q("#measure").select_option("workers")
        q("#path-chart").press("End")
        expect(q("#values dd").first).to_have_text("1.794439e+308")
        self.assertNotRegex(q("#path-chart").inner_html(), r"NaN|Infinity|undefined")

    def test_navigation_and_stale_requests(self):
        self.open("knowledge_growth")
        q = self.q
        pending = []
        self.page.route("**/api/export_experiment", lambda route: pending.append(route), times=1)
        q("#p-delay").fill("5")
        with self.page.expect_request("**/api/export_experiment"):
            q("#run").click()
        q('#questions a[href="#ramsey"]').click()
        expect(q("#answer-title")).to_contain_text("生产率首次不同")
        pending.pop().fulfill(body=self.original, content_type="application/json")
        expect(q("#answer-title")).to_contain_text("生产率首次不同")
        self.page.route("**/api/verify_ramsey", lambda route: pending.append(route), times=1)
        q("#audit summary").click()
        with self.page.expect_request("**/api/verify_ramsey"):
            q("#perturb").click()
        q("#later").click()
        pending.pop().fulfill(json={"valid": False, "residual": 999})
        expect(q("#audit-status")).to_be_empty()
        q('#questions a[href="#knowledge_growth"]').click()
        expect(q("#p-delay")).to_have_value("5")
        expect(q("#outcome")).to_be_hidden()
        q("#run").click()
        expect(q("#answer-title")).to_contain_text("第 5 至 8 期")
        q('#questions a[href="#generations"]').click()
        expect(q("#answer-title")).to_contain_text("缴费率")

    def test_full_horizons_and_chart_scales(self):
        q = self.q
        for name, field, count in (
            ("knowledge_growth", "#p-periods", 80),
            ("generations", "#p-periods", 80),
            ("ramsey", "#p-horizon", 512),
        ):
            with self.subTest(model=name):
                self.open(name)
                q(field).fill(str(count))
                q("#run").click()
                expect(q("#outcome")).to_be_visible(timeout=30000)
                q("#path-chart").press("End")
                expect(q("#date")).to_have_text(f"第 {count - 1} 期")
                for index in range(q("#measure option").count()):
                    q("#measure").select_option(index=index)
                    self.assertNotRegex(q("#path-chart").inner_html(), r"NaN|Infinity|undefined")
                    self.assertNotRegex(q("#values").inner_text(), r"NaN|Infinity|undefined|—")
                q("#display").select_option("difference")
                expect(q("#path-chart .line")).to_have_count(1)
                q("#replay").click()
                expect(q("#replay-status")).to_contain_text("一致", timeout=30000)
