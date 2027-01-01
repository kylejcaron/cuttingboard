"""The widget in a real browser, with marimo running the notebook in `browser_app.py`."""

import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

pytestmark = [pytest.mark.integration, pytest.mark.slow]

# The notebook's 28 days of orders, which no cut changes.
TOTAL = "series=4 orders=3012"


@pytest.fixture(scope="session")
def url(tmp_path_factory):
    folder = tmp_path_factory.mktemp("app")
    shutil.copy(Path(__file__).with_name("browser_app.py"), folder)
    # "system" lets the browser's colour scheme switch marimo between light and dark.
    (folder / "pyproject.toml").write_text('[tool.marimo.display]\ntheme = "system"\n')
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = [sys.executable, "-m", "marimo", "run", "browser_app.py", "--headless", "--no-token"]
    log = folder / "server.log"
    with log.open("w") as output:
        server = subprocess.Popen(  # noqa: S603
            [*command, "--host", "127.0.0.1", "--port", str(port)],
            cwd=folder,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    try:
        deadline = time.monotonic() + 30
        while socket.socket().connect_ex(("127.0.0.1", port)):
            assert server.poll() is None and time.monotonic() < deadline, log.read_text()
            time.sleep(0.05)
        yield f"http://127.0.0.1:{port}"
    finally:
        os.killpg(server.pid, signal.SIGTERM)
        server.wait(timeout=10)


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        yield chromium
        chromium.close()


@pytest.fixture
def page(browser, url):
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda line: line.type == "error" and errors.append(line.text))
    page.goto(url)
    expect(page.locator(".cb-panel svg")).to_be_visible(timeout=30_000)
    yield page
    page.close()
    assert not errors


def test_reference_lines_are_drawn_with_their_labels(page):
    expect(page.locator(".cb-refline")).to_have_count(2)
    expect(page.get_by_text("Launch")).to_be_visible()
    expect(page.get_by_text("Target 25.5")).to_be_visible()


def test_readers_choices_reach_python(page):
    printed = page.get_by_text("lines=[")
    titles = page.locator(".cb-panel-title")

    def pick(slot, item):
        page.locator(f".cb-cell-{slot}").click()
        page.locator(".cb-menu .cb-item", has_text=item).click()

    expect(printed).to_contain_text("lines=[platform] rows=[] columns=[]")
    ticks = page.locator(".cb-filter-menu")
    page.get_by_role("button", name="Filters: None").click()
    ticks.get_by_role("button", name="Market").click()
    ticks.get_by_label("US").check()
    expect(printed).to_contain_text("filters={'market': ['US']} series=2 orders=1786")
    chips = page.locator(".cb-filter-chip")
    expect(chips).to_have_text(["Market: US"])
    expect(ticks.get_by_role("button", name="Market")).to_contain_text("US")

    # A second tick made without waiting for the first one's sums counts too.
    ticks.get_by_label("US").uncheck()
    ticks.get_by_label("US").check()
    ticks.get_by_label("<b>UK</b>").check()
    expect(printed).to_contain_text("filters={'market': ['US', '<b>UK</b>']} series=2 orders=3012")

    ticks.get_by_label("Exclude these").check()
    expect(page.locator(".cb-empty")).to_be_visible()
    expect(page.locator(".cb-panel")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(chips).to_have_text(["Market: not US and <b>UK</b>"])
    expect(chips.locator("b")).to_have_count(0)
    page.get_by_role("button", name="Remove filter Market: not US and <b>UK</b>").click()
    expect(printed).to_contain_text("filters={} series=2 orders=3012")
    expect(page.locator(".cb-panel svg")).to_be_visible()
    expect(page.locator(".cb-empty")).to_be_hidden()

    pick("rows", "Market")
    expect(printed).to_contain_text("rows=[market] columns=[] grain=day window=7")
    expect(printed).to_contain_text(TOTAL)
    expect(titles).to_have_text(["US", "<b>UK</b>"])
    expect(titles.locator("b")).to_have_count(0)

    # Swapping two filled slots is one message: either value alone would be refused.
    pick("lines", "Market")
    expect(printed).to_contain_text("lines=[market] rows=[platform]")

    # A second pick made without waiting for the first one's sums is the one that stands.
    pick("rows", "None")
    pick("columns", "Platform")
    expect(printed).to_contain_text("lines=[market] rows=[] columns=[platform]")
    expect(titles).to_have_text(["ios", "web"])
    expect(page.locator(".cb-waiting")).to_have_count(0)

    actions = [
        # (what the reader does, what Python then holds)
        (lambda: page.get_by_label("Include zero").check(), "log=False zero=True"),
        (lambda: page.get_by_label("Log scale").check(), "log=True zero=False"),
        (lambda: page.get_by_role("button", name="Week").click(), "grain=week window=4"),
        (lambda: page.get_by_label("Incomplete periods").check(), "incomplete=True"),
        (lambda: page.locator(".cb-chip", has_text="UK").click(), "focus=['<b>UK</b>']"),
        # The platforms colour the lines now, so a market can no longer be in focus.
        (lambda: pick("lines", "None"), "focus=[]"),
    ]
    for act, expected in actions:
        act()
        expect(printed).to_contain_text(expected)
    expect(printed).to_contain_text("series=2 orders=3012")

    # A redraw leaves keyboard focus on the grain just picked.
    day = page.get_by_role("button", name="Day")
    day.press("Enter")
    expect(printed).to_contain_text("grain=day window=7")
    expect(day).to_be_focused()


def test_a_search_in_a_long_list_stays_while_values_are_ticked(page):
    page.get_by_role("button", name="Filters: None").click()
    ticks = page.locator(".cb-filter-menu")
    ticks.get_by_role("button", name="Constructor").click()
    search = ticks.get_by_role("searchbox")
    search.press_sequentially("TON")
    ticks.get_by_label("Boston").check()
    expect(page.locator(".cb-filter-chip")).to_have_text(["Constructor: Boston"])
    expect(page.locator(".cb-waiting")).to_have_count(0)
    expect(search).to_have_value("TON")
    expect(ticks.locator("label")).to_have_text(["Exclude these", "Boston", "Houston"])


def test_the_menu_follows_a_switch_to_the_dark_theme(page):
    page.emulate_media(color_scheme="dark")
    expect(page.locator("body")).to_contain_class("dark")
    page.locator(".cb-cell-rows").click()
    # Painted and read back, because the two can be written in different notations.
    menu, body = page.locator(".cb-menu").evaluate(
        """menu => [menu, document.body].map(node => {
            const canvas = document.createElement("canvas").getContext("2d");
            canvas.fillStyle = getComputedStyle(node).backgroundColor;
            canvas.fillRect(0, 0, 1, 1);
            return [...canvas.getImageData(0, 0, 1, 1).data];
        })"""
    )
    assert menu == body
