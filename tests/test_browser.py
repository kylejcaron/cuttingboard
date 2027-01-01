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


def test_a_readers_split_reaches_python(page):
    printed = page.get_by_text("path=[")
    cards = page.locator(".cb-tree [id*='-card-']")

    def card(name):
        return cards.filter(has=page.get_by_text(name, exact=True).first)

    expect(printed).to_contain_text("path=['platform']")
    cards.first.get_by_label("Split by").select_option(label="Market")
    expect(printed).to_contain_text("path=['market'] ")
    expect(card("US")).to_be_visible()

    menu = card("US").get_by_label("Split by")
    menu.focus()
    menu.select_option(label="Platform")
    expect(printed).to_contain_text("path=['market', 'US', 'platform']")
    # The redraw leaves keyboard focus on the menu of the same card.
    expect(menu).to_be_focused()

    kept = "path=['market', 'US', 'platform'] compare=previous dates=['2026-06-17', '2026-06-30']"
    reason = page.get_by_role("status")
    compare = page.get_by_label("Compared with")
    compare.select_option(label="A year earlier")
    expect(reason).to_contain_text("a year before")
    expect(compare).to_have_value("previous")
    expect(printed).to_contain_text(kept)

    start = page.get_by_label("From", exact=True)
    start.fill("2026-06-04")  # no room for as many days before it
    expect(reason).to_contain_text("no window of the same length")
    expect(start).to_have_value("2026-06-04")  # what was typed stays beside the reason
    expect(printed).to_contain_text(kept)
    # The next pick that is accepted puts the dates back to what Python holds.
    menu.select_option(label="Nothing")
    expect(printed).to_contain_text("path=['market', 'US'] ")
    expect(start).to_have_value("2026-06-17")
    expect(reason).to_be_hidden()
    menu.select_option(label="Platform")
    expect(printed).to_contain_text(kept)

    start.fill("2026-06-24")
    expect(printed).to_contain_text("dates=['2026-06-24', '2026-06-30']")
    expect(reason).to_be_hidden()

    # A pick that Python cuts back to what it already has still shows what was kept.
    end = page.get_by_label("To", exact=True)
    end.fill("2026-07-05")  # past the last day
    expect(end).to_have_value("2026-06-30")
    expect(page.locator(".cb-tree.cb-waiting")).to_have_count(0)

    # Moving the range earlier, From first: the pair in between is refused and To completes it.
    start.fill("2026-06-10")
    expect(reason).to_contain_text("no window of the same length")
    end.fill("2026-06-14")
    expect(printed).to_contain_text("dates=['2026-06-10', '2026-06-14']")
    expect(reason).to_be_hidden()

    # Two picks made while Python is busy with a cell of the notebook are both applied.
    metric = page.locator(".cb-controls select").first
    metric.select_option(label="Double orders")
    expect(printed).to_contain_text("metric=double_orders path=['platform']")
    metric.select_option(label="Orders")
    cards.first.get_by_label("Split by").select_option(label="Market")
    expect(printed).to_contain_text("metric=orders path=['market'] ")
    expect(page.locator(".cb-tree.cb-waiting")).to_have_count(0)
