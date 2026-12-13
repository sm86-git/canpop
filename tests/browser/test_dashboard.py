"""Chromium release checks against a built static site."""

import json
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

pytestmark = pytest.mark.browser

TABS = {
    "balance": "balance",
    "migration": "corridors",
    "economy": "housing",
    "social": "age-fertility",
    "signals": "support-ratio",
}


class SiteHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


@pytest.fixture(scope="module")
def release_site():
    directory = Path(os.environ.get("CANPOP_BROWSER_SITE", "site")).resolve()
    assert (directory / "data" / "manifest.json").is_file(), f"Build the site first: {directory}"
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(SiteHandler, directory=str(directory))) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", directory
        finally:
            server.shutdown()
            worker.join()


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        with playwright.chromium.launch() as chromium:
            yield chromium


def _check_viewport(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.url


@pytest.mark.parametrize(("width", "height"), [(1440, 900), (390, 844)], ids=["desktop", "mobile"])
@pytest.mark.parametrize("cap_gdp", [False, True], ids=["release", "lag-fixture"])
def test_dashboard(browser, release_site, width, height, cap_gdp, request, tmp_path):
    from playwright.sync_api import expect

    url, directory = release_site
    manifest = json.loads((directory / "data" / "manifest.json").read_text())
    page = browser.new_page(viewport={"width": width, "height": height})
    errors, console = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: console.append(f"{message.type} {message.text}"))
    page.on("requestfailed", lambda req: errors.append(f"{req.url} {req.failure}")
            if req.resource_type in {"script", "fetch"} else None)
    page.on("response", lambda res: errors.append(f"{res.status} {res.url}")
            if res.status >= 400 and res.request.resource_type in {"script", "fetch"} else None)
    try:
        if cap_gdp:
            def cap(route):
                payload = route.fetch().json()
                payload["gdp"]["years"] = [year for year in payload["gdp"]["years"] if year <= 2025]
                route.fulfill(json=payload)

            page.route("**/data/economy.json", cap)
            page.goto(f"{url}/#tab=economy&period=2025/2026")
            expect(page.locator("#chart-gdp")).to_contain_text(
                "Annual Population Growth % (2024/2025)"
            )
            expect(page.locator("#badge-gdp")).to_contain_text("1 yr lag")
            _check_viewport(page)
        else:
            page.goto(url)
            for tab, chart in TABS.items():
                page.locator(f"#tab-{tab}").click()
                expect(page.locator(f"#chart-{chart} .main-svg").first).to_be_visible()
                _check_viewport(page)
            if width == 390:
                page.locator("#tab-balance").click()
                table = page.locator(".table-wrap")
                assert table.evaluate("(el) => el.scrollWidth > el.clientWidth")
                page.locator("#tab-signals").click()
            page.locator("#period-select").select_option("1971/1972")
            expect(page.locator("#chart-housing-backlog .empty-state")).to_be_visible()
            for link in page.locator("#download-links a").all():
                expect(link).to_contain_text(manifest["latest_period"])
            expect(page.locator("#download-links a")).to_have_count(2)
            page.locator("#chart-housing-backlog").get_by_role("button", name="Jump to 1974/1975").click()
            expect(page.locator("#period-select")).to_have_value("1974/1975")
            expect(page.locator("#chart-housing-backlog .main-svg").first).to_be_visible()
            page.get_by_text("2018/2019 Pre-COVID", exact=True).click()
            expect(page.locator("#period-select")).to_have_value("2018/2019")
            _check_viewport(page)
        assert errors == []
    except Exception:
        target = Path(os.environ.get("CANPOP_BROWSER_ARTIFACTS", str(tmp_path))) / request.node.name
        target.mkdir(parents=True, exist_ok=True)
        (target / "console.txt").write_text("\n".join([*errors, *console]), encoding="utf-8")
        if not page.is_closed():
            page.screenshot(path=target / "dashboard.png", full_page=True, timeout=5000)
        raise
    finally:
        page.close()


@pytest.mark.parametrize("clipboard_available", [True, False], ids=["clipboard", "fallback"])
def test_share_view_reopens_chart_settings(browser, release_site, clipboard_available):
    from playwright.sync_api import expect

    url, _ = release_site
    with browser.new_context() as context:
        if clipboard_available:
            context.grant_permissions(["clipboard-read", "clipboard-write"], origin=url)
        else:
            context.add_init_script("""
                Object.defineProperty(navigator, "clipboard", {
                    value: {writeText: () => Promise.reject(new Error("Clipboard denied"))}
                });
            """)

        page = context.new_page()
        page.goto(f"{url}/#tab=signals&period=2024/2025")
        page.locator("#focus-select").select_option("New Brunswick")
        page.locator("#btn-backlog-ratio").click()
        page.locator("#btn-gdp-all").click()
        page.get_by_role("button", name="Copy view link").click()

        if clipboard_available:
            expect(page.get_by_role("status")).to_have_text("View link copied.")
            shared_url = page.evaluate("navigator.clipboard.readText()")
        else:
            field = page.get_by_role("textbox", name="Link to this view")
            expect(field).to_be_focused()
            shared_url = field.input_value()
            assert field.evaluate("(el) => el.selectionStart === 0 && el.selectionEnd === el.value.length")

        fresh = context.new_page()
        fresh.goto(shared_url)
        expect(fresh.locator("#period-select")).to_have_value("2024/2025")
        expect(fresh.locator("#focus-select")).to_have_value("New Brunswick")
        expect(fresh.locator("#btn-backlog-ratio")).to_have_attribute("aria-pressed", "true")
        expect(fresh.locator("#btn-gdp-all")).to_have_attribute("aria-pressed", "true")
        expect(fresh.locator("#chart-housing-backlog")).to_contain_text("4-Year Coverage Ratio")
