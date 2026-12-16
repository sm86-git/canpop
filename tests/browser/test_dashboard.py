"""Chromium release checks against a built static site."""

import json
import os
from datetime import datetime
from functools import partial
from zoneinfo import ZoneInfo
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

pytestmark = pytest.mark.browser

def open_analysis(page, key):
    page.locator('[data-view="explore"]').click()
    page.locator("#analysis").select_option(key)


def open_filters(page):
    if not page.locator("#filters").evaluate("el => el.open"):
        page.locator("#filters summary").click()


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


def _check_sources(page, panel, manifest, tables):
    from playwright.sync_api import expect

    note = page.locator(f"#{panel}-sources")
    timestamp = manifest["built_at_utc"]
    expect(note.locator("time")).to_have_attribute("datetime", timestamp)
    expect(note).to_contain_text(timestamp[:16].replace("T", " ") + " UTC")
    expect(note).to_contain_text("Historical figures can change")
    links = note.get_by_role("link")
    expect(links).to_have_count(len(tables))
    links.first.focus()
    for index, table in enumerate(tables):
        link = links.nth(index)
        if index:
            page.keyboard.press("Tab")
        expect(link).to_be_focused()
        expect(link).to_contain_text(table)
        url = "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=" + table.replace("-", "")
        expect(link).to_have_attribute("href", url)


def _check_viewport(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.url


@pytest.mark.parametrize(("width", "height"), [(1440, 900), (390, 844)], ids=["desktop", "mobile"])
@pytest.mark.parametrize("cap_gdp", [False, True], ids=["release", "lag-fixture"])
def test_dashboard(browser, release_site, width, height, cap_gdp, request, tmp_path):
    from playwright.sync_api import expect

    url, directory = release_site
    manifest = json.loads((directory / "data" / "manifest.json").read_text())
    economy = json.loads((directory / "data" / "economy.json").read_text())
    housing_periods = set(economy.get("housing_starts", {}).get("periods", []))
    page = browser.new_page(viewport={"width": width, "height": height})
    # Never send synthetic CI analytics traffic or couple deploy health to cloudflareinsights.com
    page.route("**/static.cloudflareinsights.com/**", lambda route: route.fulfill(status=204, body=""))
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
            expect(page.locator("#gdp-period")).to_contain_text(
                "GDP lags the selected period (2025/2026). GDP per capita compares 2025 vs. 2024. "
                "Population growth covers 2024/2025 (July to July)."
            )
            _check_sources(page, "gdp", manifest, ["36-10-0222-01", "17-10-0009-01"])
            _check_viewport(page)
            page.locator("#period-select").select_option("1971/1972")
            expect(page.locator("#gdp-period")).to_be_empty()
            expect(page.locator("#chart-gdp .empty-state")).to_be_visible()
        else:
            # Stale unversioned assets from the annual-only dashboard must never run.
            page.route("**/js/app.js", lambda route: route.fulfill(body="// stale controller"))
            page.route("**/css/style.css", lambda route: route.fulfill(body="body{display:none}"))
            page.goto(url)
            windows = json.loads((directory / "data/quarterly.json").read_text())
            latest = windows["rolling"]["latest_period"]
            ribbon = page.locator("#kpi-ribbon")
            expect(ribbon).to_contain_text(f"{windows['rolling']['by_period'][latest]['canada']['tot']:,}")
            expect(page.locator("#period-select")).to_have_value(latest)
            expect(page.locator('[data-mode="rolling"]')).to_have_attribute("aria-pressed", "true")
            updated = page.locator("#dashboard-updated time")
            built = datetime.fromisoformat(manifest["built_at_utc"]).astimezone(ZoneInfo("America/Toronto"))
            expect(updated).to_be_visible()
            expect(updated).to_have_attribute("datetime", manifest["built_at_utc"])
            expect(updated).to_have_text(f"{built:%b} {built.day}, {built.year}")
            end = windows["rolling"]["by_period"][latest]["end"]
            status = manifest["population_status"][end]
            expect(page.locator("#estimate-label")).to_have_text(status.capitalize() + " estimates")
            page.locator("#estimate-label").click()
            expect(page.locator("#estimate-note")).to_be_visible()
            _check_viewport(page)
            page.keyboard.press("Escape")
            expect(page.locator("#estimate-note")).to_be_hidden()
            expect(page.locator("#national-history .main-svg").first).to_be_visible()
            expect(page.locator("#ranking button")).to_have_count(13)
            expect(page.locator("#kpi-ribbon .kpi-card")).to_have_count(3)
            expect(page.locator("#drivers strong").last).to_contain_text(f"{windows['rolling']['by_period'][latest]['canada']['tot']:,}")
            _check_viewport(page)
            page.locator('[data-mode="quarter"]').click()
            expect(ribbon).to_contain_text(f"{windows['quarter']['by_period'][latest]['canada']['tot']:,}")
            page.reload()
            expect(page.locator('[data-mode="quarter"]')).to_have_attribute("aria-pressed", "true")
            open_analysis(page, "corridors")
            expect(page.locator("#chart-corridors .main-svg").first).to_be_visible()
            open_analysis(page, "gdp")
            expect(page.locator("#period-select")).to_have_value(manifest["latest_period"])
            open_analysis(page, "table")
            expect(page.locator("#period-select")).to_have_value(latest)
            page.locator('[data-mode="annual"]').click()
            annual = json.loads((directory / "data/balance.json").read_text())
            expect(ribbon).to_contain_text(f"{annual['by_period'][manifest['latest_period']]['canada']['tot']:,}")
            page.locator("#period-select").select_option("2024/2025")
            expect(page.locator("#balance-period")).to_have_text("July 1, 2024 to July 1, 2025.")
            expect(page.locator("#subtitle")).to_have_text("July 1, 2024 – July 1, 2025")
            expect(updated).to_have_attribute("datetime", manifest["built_at_utc"])
            _check_sources(page, "balance", manifest, ["17-10-0008-01", "17-10-0009-01", "17-10-0021-01"])
            page.locator("#period-select").select_option(manifest["latest_period"])
            charts = page.locator("#analysis option").evaluate_all("options => options.map(o => o.value)")
            assert len(charts) == 17
            for chart in charts:
                open_analysis(page, chart)
                expect(page.locator("#panel-root article:visible")).to_have_count(1)
                if chart == "table":
                    expect(page.locator("#balance-table")).to_be_visible()
                    continue
                if chart == "housing" and manifest["latest_period"] not in housing_periods:
                    expect(page.locator("#chart-housing .empty-state")).to_be_visible()
                else:
                    expect(page.locator(f"#chart-{chart} .main-svg").first).to_be_visible()
                _check_viewport(page)
            if width == 390:
                open_analysis(page, "table")
                table = page.locator(".table-wrap:has(#balance-table)")
                assert table.evaluate("(el) => el.scrollWidth > el.clientWidth")
                open_analysis(page, "housing-backlog")
            open_analysis(page, "housing-backlog")
            page.locator("#period-select").select_option("1971/1972")
            expect(page.locator("#chart-housing-backlog .empty-state")).to_be_visible()
            for link in page.locator("#download-links a").all():
                expect(link).to_contain_text(manifest["latest_period"])
            expect(page.locator("#download-links a")).to_have_count(2)
            page.locator("#chart-housing-backlog").get_by_role("button", name="Jump to 1974/1975").click()
            expect(page.locator("#period-select")).to_have_value("1974/1975")
            expect(page.locator("#chart-housing-backlog .main-svg").first).to_be_visible()
            open_filters(page)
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
        context.route("**/static.cloudflareinsights.com/**", lambda route: route.fulfill(status=204, body=""))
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
        open_filters(page)
        page.locator("#focus-select").select_option("New Brunswick")
        page.keyboard.press("Escape")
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


@pytest.mark.parametrize("width", [390, 1440])
def test_window_controls_update_chart_table_and_shared_state(browser, release_site, width):
    from playwright.sync_api import expect

    url, directory = release_site
    windows = json.loads((directory / "data/quarterly.json").read_text())
    annual = json.loads((directory / "data/balance.json").read_text())
    errors = []
    with browser.new_context(viewport={"width": width, "height": 900}, timezone_id="America/Toronto") as context:
        context.route("**/static.cloudflareinsights.com/**", lambda r: r.fulfill(status=204))
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{url}/#mode=quarter&period=2024Q1&terr=1&focus=Nunavut&scale=count")
        select = page.locator("#period-select")
        expect(select).to_have_value("2024Q1")
        expect(page.locator("#balance-period")).to_have_text("Jan 1, 2024 to Apr 1, 2024.")
        open_filters(page)
        page.locator("#period-slider").press("ArrowRight")
        page.keyboard.press("Escape")
        expect(select).to_have_value("2024Q2")
        for mode in ("rolling", "quarter", "annual", "rolling", "quarter", "annual"):
            button = page.locator(f'[data-mode="{mode}"]')
            button.press("Enter")
            expect(button).to_have_attribute("aria-pressed", "true")
            data = annual if mode == "annual" else windows[mode]
            period = select.input_value()
            assert period in data["periods"]
            expected = data["by_period"][period]
            expect(page.locator("#focus-select")).to_have_value("Nunavut")
            expect(page.locator("#balance-tbody tr")).to_have_count(13)
            expect(page.locator("#balance-tbody tr:first-child td")).to_have_count(7 if mode == "annual" else 8)
            expect(page.locator("#kpi-ribbon")).to_contain_text(f"{expected['canada']['tot']:,}")
            expected_totals = [r["tot"] for r in expected["rows"]]
            page.wait_for_function("""totals => JSON.stringify(document.querySelector('#chart-balance')
                .data?.at(-1).x) === JSON.stringify(totals)""", arg=expected_totals, timeout=5000)
            assert page.locator("#period-slider").get_attribute("max") == str(len(data["periods"]) - 1)
        page.locator('[data-mode="quarter"]').click()
        select.select_option("2021Q3")
        open_analysis(page, "corridors")
        expect(page.locator("#corridor-title")).to_contain_text("2021Q3")
        open_analysis(page, "age-fertility")
        expect(page.locator("#frequency")).to_be_hidden()
        open_analysis(page, "table")
        expect(select).to_have_value("2021Q3")
        page.reload()
        expect(select).to_have_value("2021Q3")
        expect(page.locator("#focus-select")).to_have_value("Nunavut")
        open_filters(page)
        page.locator("#pill-latest").click()
        expect(select).to_have_value(windows["quarter"]["latest_period"])
        open_filters(page)
        page.locator("#btn-prov-only").click()
        expect(page.locator("#focus-select")).to_have_value("")
        expect(page.locator("#balance-tbody tr")).to_have_count(10)
        assert not errors


def test_annual_only_manifest_handles_quarter_link(browser, release_site):
    from playwright.sync_api import expect

    url, directory = release_site
    manifest = json.loads((directory / "data/manifest.json").read_text())
    manifest["files"] = {"balance": manifest["files"]["balance"]}
    with browser.new_context() as context:
        context.route("**/static.cloudflareinsights.com/**", lambda r: r.fulfill(status=204))
        context.route("**/data/manifest.json", lambda r: r.fulfill(json=manifest))
        page = context.new_page()
        page.goto(f"{url}/#mode=quarter&period=2024Q1")
        expect(page.locator("#period-select")).to_have_value(manifest["latest_period"])
        expect(page.locator("#frequency")).to_be_hidden()
        expect(page.locator("#chart-balance .main-svg").first).to_be_visible()
        assert "mode=" not in page.url


@pytest.mark.parametrize("width", [390, 1440])
def test_comparison_and_exploration(browser, release_site, width):
    from playwright.sync_api import expect

    url, directory = release_site
    windows = json.loads((directory / "data/quarterly.json").read_text())
    with browser.new_context(viewport={"width": width, "height": 900}) as context:
        context.route("**/static.cloudflareinsights.com/**", lambda r: r.fulfill(status=204))
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        page.locator("#ranking button").first.click()
        expect(page.locator("#national-history .legendtext")).to_have_count(2)
        page.locator('[data-view="compare"]').click()
        page.get_by_label("Jurisdiction 3", exact=True).select_option("Quebec")
        page.get_by_label("Jurisdiction 4", exact=True).select_option("Nunavut")
        expect(page.locator("#choices select")).to_have_count(4)
        expect(page.locator("#comparison thead th")).to_have_count(5)
        _check_viewport(page)
        page.locator('[data-mode="quarter"]').click()
        page.locator("#period-select").select_option("2024Q1")
        page.reload()
        expect(page.locator("#period-select")).to_have_value("2024Q1")
        expect(page.locator("#comparison thead th").last).to_have_text("Nunavut")
        selected = windows["quarter"]["by_period"]["2024Q1"]["rows"]
        ontario = next(r for r in selected if r["geo"] == "Ontario")
        expect(page.locator("#comparison tbody td").first).to_have_text(f"{ontario['pop1']:,}")
        page.get_by_role("button", name="Remove Nunavut").click()
        page.get_by_role("button", name="Remove Quebec").click()
        expect(page.locator("#choices button")).to_have_count(0)
        open_analysis(page, "npr-share")
        expect(page.locator("#badge-npr-share")).to_contain_text("2024-04-01")
        page.locator('[data-view="overview"]').click()
        page.locator('[data-analysis="table"]').click()
        expect(page.locator("#balance-table")).to_be_visible()
        expect(page.locator("#period-select")).to_have_value("2024Q1")
        assert not errors


def test_quality_of_life_from_topic_and_shared_scope(browser, release_site):
    from playwright.sync_api import expect

    url, _ = release_site
    with browser.new_context() as context:
        context.route("**/static.cloudflareinsights.com/**", lambda r: r.fulfill(status=204))
        page = context.new_page()
        page.goto(url)
        expect(page.locator("#ranking button")).to_have_count(13)
        page.locator('[data-view="explore"]').click()
        page.locator('#topics [data-topic="Quality of life"]').click()
        expect(page.locator("#chart-crime .main-svg").first).to_be_visible()
        expect(page.locator("#chart-crime .barlayer .trace").first.locator(".point")).to_have_count(13)
        page.locator("#crime-figures summary").click()
        expect(page.locator("#crime-rows tr")).to_have_count(13)
        page.locator("#period-select").select_option("1971/1972")
        expect(page.locator("#chart-crime .empty-state")).to_be_visible()
        expect(page.locator("#crime-figures")).to_be_hidden()
        page.locator("#period-select").select_option("2025/2026")
        expect(page.locator("#chart-crime .main-svg").first).to_be_visible()
        open_filters(page)
        page.locator("#btn-prov-only").click()
        page.reload()
        expect(page.locator("#crime-rows tr")).to_have_count(10)
        page.goto(url + "/#tab=balance&period=2025/2026")
        expect(page.locator("#balance-tbody tr")).to_have_count(10)
        page.goto(url + "/#tab=balance&period=1985/1986&terr=1")
        expect(page.locator("#balance-tbody tr")).to_have_count(12)


def test_healthcare_direct_link_and_sibling_charts(browser, release_site):
    from playwright.sync_api import expect

    url, _ = release_site
    with browser.new_context(viewport={"width": 1265, "height": 830}) as context:
        context.route("**/static.cloudflareinsights.com/**", lambda r: r.fulfill(status=204))
        page = context.new_page()
        page.goto(url + "/#view=explore&tab=social&chart=health&period=2025%2F2026&terr=1")
        # The selected card must be independent of the old shared panel selectors.
        page.add_style_tag(content="#panel-social, .tab-panel {display:none!important}")
        expect(page.locator("#chart-health .scatterlayer .point")).to_have_count(10)
        expect(page.locator("#chart-health .scatterlayer .point").first).to_be_visible()
        expect(page.locator("#badge-health")).to_contain_text("provinces only")
        for key in ("crime", "age-fertility", "health"):
            page.locator("#analysis").select_option(key)
            expect(page.locator(f"#chart-{key} .main-svg").first).to_be_visible()
            expect(page.locator("#panel-root article:visible")).to_have_count(1)
