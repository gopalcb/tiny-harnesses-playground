"""Isolated Chromium process. Read a document and viewport from stdin, report JSON."""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

UI = Path(__file__).resolve().parents[1] / "ui"
STILL = UI / "motions/still.webp"
# The local UI imports this same self-contained function. Playwright evaluates
# the trusted measurement code independently of any author content or scripts.
MEASURE = (UI / "measure.js").read_text(encoding="utf-8").removeprefix("export ")
MEASURE = f"() => ({MEASURE})(document)"


def inspect(document, width, height):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page(
                viewport={"width": width, "height": height},
                service_workers="block",
                reduced_motion="no-preference",
            )
            page.set_default_timeout(5000)

            # No network or local filesystem URLs. Serve only these two in-memory responses.
            def intercept(route):
                if route.request.url == "https://canvas.invalid/":
                    route.fulfill(content_type="text/html", body=document)
                elif route.request.url == "https://canvas.invalid/canvas-agent/motions/still.webp":
                    route.fulfill(content_type="image/webp", body=STILL.read_bytes())
                else:
                    route.abort()

            page.route("**/*", intercept)
            page.goto("https://canvas.invalid/")
            reports = [page.evaluate(MEASURE)]
            if width > 400:
                page.set_viewport_size({"width": 340, "height": 300})
                # Start fresh. The first pass seeks and pauses its own animations.
                page.reload()
                reports.append(page.evaluate(MEASURE))
            return reports
        finally:
            browser.close()


if __name__ == "__main__":
    print(
        json.dumps(
            inspect(**json.load(sys.stdin)), ensure_ascii=False, separators=(",", ":")
        )
    )
