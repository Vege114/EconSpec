"""Print the self-contained EconSpec report locally, with layout checks.

Optional developer tool. Requires Playwright, Chromium and a Chinese font.
The report itself and the core solver have no third party dependencies.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


def render(source: Path, destination: Path) -> None:
    if destination.suffix.lower() != ".pdf" or destination.is_symlink():
        raise ValueError("Choose a regular PDF output path.")
    source = source.resolve(strict=True)
    if source.suffix.lower() != ".html" or source == destination.resolve():
        raise ValueError("Pass the generated offline HTML report as input.")
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(locale="zh-CN", offline=True)
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.emulate_media(media="print")
            page.goto(source.as_uri())
            page.wait_for_selector("body[data-ready=true]", state="attached", timeout=15000)
            page.evaluate("printPages()")
            page.evaluate("document.fonts.ready")
            gaps = page.locator(".sheet").evaluate_all(
                """sheets => sheets.map(s => Math.floor(
                s.querySelector('.folio').getBoundingClientRect().top -
                s.querySelector('.print-content').getBoundingClientRect().bottom))"""
            )
            overflow = page.locator(".sheet .scroll, .sheet .equation").evaluate_all(
                "els => els.filter(el => el.scrollWidth > el.clientWidth + 1).length"
            )
            charts = page.locator(".sheet .chart svg").count()
            if len(gaps) != 14 or min(gaps) <= 0 or overflow or charts != 38:
                raise RuntimeError(f"Layout check failed: {gaps=}, {charts=}, {overflow=}")
            pdf = page.pdf(print_background=True, prefer_css_page_size=True)
            if errors:
                raise RuntimeError(errors)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(pdf)
            print(f"{destination} · {len(gaps)} pages · {charts} panels · {min(gaps)}px min. gap")
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("output/replication/index.html"))
    parser.add_argument(
        "--output", type=Path, default=Path("output/pdf/EconSpec-数据与算力经济复现.pdf")
    )
    options = parser.parse_args()
    render(options.input, options.output)
