"""Verify the offline study with the installed browser and Python Playwright."""

import json
import os
from jobs import CACHE, ROOT, RESULTS, save


def check():
    ratings = json.loads((RESULTS / "timed-rating.json").read_text())
    tmp = CACHE / "browser"
    tmp.mkdir(exist_ok=True)
    os.environ.update(TEMP=str(tmp), TMP=str(tmp))
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="msedge",
            headless=True,
            args=[
                "--disable-background-networking",
                "--disable-component-update",
                "--no-first-run",
            ],
        )
        errors = []
        cases = []
        try:
            for width in (1100, 375):
                page = browser.new_page(viewport={"width": width, "height": 900})
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.route("http**/*", lambda route: route.abort())
                page.goto((ROOT / "web/index.html").as_uri())
                page.get_by_role("heading", name="The learning curve").wait_for()
                if page.locator("#timed").is_visible() != bool(ratings):
                    raise ValueError("timed rating visibility disagrees with results")
                if (
                    ratings
                    and str(ratings[-1]["games"])
                    not in page.locator("#opponents").inner_text()
                ):
                    raise ValueError("timed rating has a different sample size")
                final = RESULTS / "v2" / "rating-final.json"
                if final.exists() and str(json.loads(final.read_text())["games"]) not in page.locator("#v2-rating").inner_text():
                    raise ValueError("session-three rating missing or with a different sample size")
                if page.locator("#board .square").count() != 64:
                    raise ValueError("board did not render")
                canvas = page.locator("#rating-plot")
                if not canvas.evaluate(
                    "c => c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(v=>v!==0)"
                ):
                    raise ValueError("empty Elo plot")
                if width == 1100:
                    page.screenshot(path=str(tmp / "study-wide.png"), full_page=True)
                sizes = page.locator("#board .square").evaluate_all(
                    "cells => cells.map(c => {const r=c.getBoundingClientRect();return Math.abs(r.width-r.height)})"
                )
                if max(sizes) > 1:
                    raise ValueError("board cells are not square")
                before = page.locator("#board").inner_text()
                page.get_by_role("button", name="Next move").click()
                if before == page.locator("#board").inner_text():
                    raise ValueError("replay did not advance")
                page.get_by_role("button", name="Previous move").click()
                if before != page.locator("#board").inner_text():
                    raise ValueError("replay did not rewind")
                select = page.get_by_label("Choose a game")
                select.select_option(index=1)
                page.get_by_label("Game position").focus()
                page.keyboard.press("End")
                if page.get_by_role("button", name="Next move").is_enabled():
                    raise ValueError("final move control")
                overflow = page.evaluate(
                    "document.documentElement.scrollWidth>window.innerWidth"
                )
                if overflow or errors:
                    raise AssertionError((overflow, errors))
                cases.append(
                    dict(
                        width=width,
                        games=select.locator("option").count(),
                        curve_points=page.locator(".chart-row").count(),
                        errors=errors.copy(),
                    )
                )
                page.close()
            save(RESULTS / "web-check.json", dict(browser=browser.version, cases=cases))
        finally:
            browser.close()


if __name__ == "__main__":
    check()
