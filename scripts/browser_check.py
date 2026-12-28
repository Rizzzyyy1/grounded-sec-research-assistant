"""Open the running demo in Google Chrome, use it as a visitor would, and save screenshots.

    python scripts/browser_check.py http://localhost:8599 --out demo_check/screens

Needs ``pip install playwright`` and an installed Google Chrome (or ``playwright install chromium``).
Every page is checked for Python errors, missing content, sideways scrolling and browser errors.

A chart counts as working only if Chrome drew one visible mark per figure, and the plotted values, the
legend and every hover label equal figures read here straight from the published database.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import duckdb
from playwright.sync_api import Browser as ChromeBrowser
from playwright.sync_api import ConsoleMessage, Error, Page, Response, sync_playwright

WAIT = 60_000
RENDER, STEP = 20_000, 100  # longest wait for a page to be drawn, and how often to look, in ms
PHONE = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/140.0.0.0 Mobile Safari/537.36"
)
PAGES = {
    "Research assistant": "FinSight",
    "Company overview": "Company overview",
    "Company comparison": "Company comparison",
    "SEC filing search": "SEC filing search",
    "Recorded AI answers": "Recorded AI answers",
    "Evaluation and methodology": "Evaluation and methodology",
}
ERRORS = "[data-testid=stException], [data-testid=stAlertContentError]"


Series = dict[str, dict[str, float]]  # name in the legend -> "FY2024" -> plotted value

#: What one Plotly chart holds and what Chrome drew. Uses only Plotly's documented structure.
READ_CHART = """el => {
  const texts = s => [...el.querySelectorAll(s)].map(e => e.textContent.trim());
  const size = e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0; };
  const marks = [...el.querySelectorAll('.barlayer .point path, .scatterlayer .points path')];
  const box = el.getBoundingClientRect();
  return {
    series: el._fullData.map(t => ({name: t.name, x: Array.from(t.x), y: Array.from(t.y)})),
    marks: marks.filter(size).length,
    legend: texts('.infolayer .legend text'),
    years: texts('.xtick text'), scale: texts('.ytick text'),
    shaded: (el.layout.shapes || []).map(s => (s.x0 + s.x1) / 2),
    left: box.left, right: box.right, width: window.innerWidth,
  };
}"""


#: How each figure is made; the same definitions as the formulas shown on the page.
MADE_OF = {
    "Gross margin": ("gross_profit", "revenue"),
    "Operating margin": ("operating_income", "revenue"),
    "Net margin": ("net_income", "revenue"),
    "Revenue": ("revenue", None),
    "Net income": ("net_income", None),
}


#: How far the page has come. Streamlit shows a page's heading first and fetches Plotly afterwards; until
#: then a placeholder stands where the chart will be. What is left of the last page is marked stale.
READ_PAGE = """() => {
  const shown = e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0; };
  const marks = '.barlayer .point path, .scatterlayer .points path';
  return {
    headings: [...document.querySelectorAll('h1')].filter(shown).map(e => e.textContent.trim()),
    charts: [...document.querySelectorAll('[data-testid=stPlotlyChart]')].map(c => ({
      stale: c.closest('[data-stale=true]') !== null,
      visible: shown(c),
      marks: [...c.querySelectorAll(marks)].filter(shown).length,
    })),
    placeholders: document.querySelectorAll('[data-testid=stSkeleton]').length,
  };
}"""


def page_problems(page: dict[str, Any], heading: str, charts: int) -> list[str]:
    """What is still missing before the charts of the page called ``heading`` can be judged."""
    out = []
    if heading not in page["headings"]:
        out.append(f"the page is headed {page['headings']}, not {heading!r}")
    stale = sum(c["stale"] for c in page["charts"])
    if stale:
        out.append(f"{stale} charts are left over from before")
    if len(page["charts"]) - stale != charts:
        out.append(f"{len(page['charts']) - stale} charts on the page, not {charts}")
    for i, c in enumerate(page["charts"], start=1):
        if not c["stale"] and not c["visible"]:
            out.append(f"chart {i} has no size")
        elif not c["stale"] and not c["marks"]:
            out.append(f"chart {i} is empty: no bar or point was drawn")
    if out and page["placeholders"]:
        out.append(f"{page['placeholders']} placeholders are still waiting for content")
    return out


class Published:
    """Expected chart values, from the published database and not from the app being tested."""

    def __init__(self, database: Path) -> None:
        con = duckdb.connect(str(database), read_only=True)
        try:
            found = con.execute(
                "SELECT ticker, metric, fiscal_year, value FROM facts "
                "WHERE fiscal_period = 'FY' AND unit = 'USD' AND fiscal_year >= 2021"
            ).fetchall()
        finally:
            con.close()
        self.facts = {(t, m, y): float(v) for t, m, y, v in found}

    def figure(self, ticker: str, label: str) -> dict[str, float]:
        """Billions for an amount, a share for a margin; only the years that have every input."""
        top, bottom = MADE_OF[label]
        out = {}
        for (t, m, year), value in sorted(self.facts.items()):
            below = self.facts.get((ticker, bottom, year)) if bottom else 1e9
            if (t, m) == (ticker, top) and below:
                out[f"FY{year}"] = value / below
        return out

    def company(self, ticker: str, labels: tuple[str, ...]) -> Series:
        return {label: s for label in labels if (s := self.figure(ticker, label))}

    def compared(self, tickers: tuple[str, ...], label: str) -> Series:
        """The comparison page shows only the years that every company has."""
        each = {t: self.figure(t, label) for t in tickers}
        shared = set.intersection(*(set(s) for s in each.values()))
        return {t: {y: v for y, v in s.items() if y in shared} for t, s in each.items()}


def shown_value(value: float, *, money: bool) -> str:
    return f"${value:,.1f} billion" if money else f"{value:.1%}"


def chart_problems(chart: dict[str, Any], want: Series, year: str, *, money: bool) -> list[str]:
    """Every way in which a drawn chart differs from what it should show."""
    out = []
    names = [s["name"] for s in chart["series"]]
    if names != list(want):
        out.append(f"it shows {names}, not {list(want)}")
    for s in chart["series"]:
        expected = want.get(s["name"], {})
        got = dict(zip(s["x"], s["y"], strict=True))
        if set(got) != set(expected) or any(abs(got[y] - expected[y]) > 1e-9 for y in expected):
            out.append(f"{s['name']} is plotted as {got}, but the database has {expected}")
    points = sum(len(s) for s in want.values())
    if chart["marks"] != points:
        out.append(f"{chart['marks']} visible bars or points for {points} figures")
    if chart["legend"] != list(want):
        out.append(f"the legend reads {chart['legend']}")
    years = sorted({y for s in want.values() for y in s})
    if chart["years"] != years:
        out.append(f"the years read {chart['years']}")
    unit = r"\$[\d,]+B" if money else r"-?\d+%"
    if not chart["scale"] or not all(re.fullmatch(unit, x) for x in chart["scale"]):
        out.append(f"the scale has no clear unit: {chart['scale']}")
    if year in years and chart["shaded"] != [years.index(year)]:
        out.append(f"{year} is not the shaded year ({chart['shaded']})")
    if chart["left"] < -1 or chart["right"] > chart["width"] + 1:
        out.append("part of the chart is off the screen")
    return out


class Network:
    """Every failed request and browser message, with where it came from. Nothing is dropped."""

    def __init__(self) -> None:
        self.failed: list[dict[str, Any]] = []
        self.messages: list[dict[str, Any]] = []
        self.worked: set[str] = set()

    def watch(self, page: Page) -> None:
        def response(r: Response) -> None:
            if r.status < 400:
                self.worked.add(urlsplit(r.url).path)
                return
            self.failed.append({"url": r.url, "status": r.status, "type": r.request.resource_type,
                                "page": page.url, "reason": r.status_text})  # fmt: skip

        def console(m: ConsoleMessage) -> None:
            if m.type == "error":
                url = str(m.location.get("url", ""))
                self.messages.append({"text": m.text[:300], "url": url, "page": page.url})

        page.on("response", response)
        page.on("requestfailed", lambda r: self.failed.append(
            {"url": r.url, "status": None, "type": r.resource_type, "page": page.url,
             "reason": r.failure or "unknown"}))  # fmt: skip
        page.on("console", console)
        page.on("pageerror", lambda e: self.messages.append(
            {"text": str(e)[:300], "url": "", "page": page.url}))  # fmt: skip

    def explain(self, url: str, status: int | None, reason: str) -> str | None:
        """Why a failed request is harmless, or None. Each reason needs its own evidence."""
        path = urlsplit(url).path
        probe = re.fullmatch(r"/[^/]+(/_stcore/(?:health|host-config))", path)
        if status == 404 and probe and probe.group(1) in self.worked:
            return ("Streamlit looks for its server under the page's own address first, then at the "
                    "root, where the same request succeeded.")  # fmt: skip
        if status is None and reason == "net::ERR_ABORTED":
            return "The check moved to another page before this request had finished."
        return None

    def report(self) -> tuple[list[dict[str, Any]], list[str]]:
        for f in self.failed:
            f["explanation"] = self.explain(f["url"], f["status"], f["reason"])
        harmless = {f["url"] for f in self.failed if f["explanation"]}
        for f in self.failed:
            f["message"] = next((m["text"] for m in self.messages if m["url"] == f["url"]), "")
        open_ = [
            f"{f['status'] or f['reason']} {f['url']}" for f in self.failed if not f["explanation"]
        ]
        open_ += [
            f"{m['text']} ({m['url'] or m['page']})"
            for m in self.messages
            if m["url"] not in harmless
        ]
        return self.failed, sorted(set(open_))


class Browser:
    def __init__(self, page: Page, out: Path) -> None:
        self.page, self.out = page, out
        self.results: list[dict[str, object]] = []

    def settle(self) -> None:
        """Wait until Streamlit has finished running the page."""
        self.page.wait_for_selector("[data-testid=stAppViewContainer]", timeout=WAIT)
        self.page.wait_for_timeout(700)
        running = "[data-testid=stStatusWidget], [data-testid=stSpinner]"
        self.page.wait_for_function(f"() => !document.querySelector('{running}')", timeout=WAIT)
        self.page.wait_for_timeout(500)

    def menu(self) -> int:
        """How many pages the menu links to. The links exist even while the menu is folded away."""
        links = self.page.locator("[data-testid=stSidebarNavLink]")
        with contextlib.suppress(Error):  # the count below says how many there are
            links.nth(len(PAGES) - 1).wait_for(state="attached", timeout=WAIT)
        return links.count()

    def healthy(self) -> None:
        self.settle()
        problems = self.page.locator(ERRORS)
        if problems.count():
            raise AssertionError(f"error on the page: {problems.first.inner_text()[:300]}")
        if "Traceback" in self.page.inner_text("body"):
            raise AssertionError("a Python traceback is visible")
        if self.page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2"):
            raise AssertionError("the page scrolls sideways")

    def check(self, name: str, run: Callable[[], object], shot: str | None = None) -> None:
        started = time.perf_counter()
        try:
            run()
            self.healthy()
            ok, detail = True, ""
        except (AssertionError, Error) as exc:
            ok, detail = False, str(exc).splitlines()[0][:300]
        if shot:
            self.page.screenshot(path=str(self.out / f"{shot}.png"))
        seconds = round(time.perf_counter() - started, 1)
        self.results.append({"check": name, "ok": ok, "seconds": seconds, "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'}  {name}  ({seconds} s)  {detail}")

    def see(self, text: str) -> None:
        self.page.get_by_text(text).first.wait_for(state="visible", timeout=WAIT)

    def go(self, title: str) -> None:
        links = self.page.locator("[data-testid=stSidebarNavLink]")
        links.filter(has_text=title).first.click()
        heading = self.page.get_by_role("heading", name=PAGES[title], exact=True)
        heading.first.wait_for(state="visible", timeout=WAIT)

    def pick(self, menu: int, words: str) -> None:
        """Choose from the page's nth drop-down menu by typing, as a visitor can."""
        self.page.locator("[data-testid=stSelectbox]").nth(menu).locator("input").click()
        self.page.keyboard.type(words)
        self.page.keyboard.press("Enter")

    def until(self, problems: Callable[[], list[str]]) -> None:
        """Ask again until nothing is wrong. After RENDER milliseconds, fail with what still is."""
        found = ["the page could not be read"]
        for _ in range(RENDER // STEP + 1):
            with contextlib.suppress(Error):  # an element was replaced while being read: read again
                found = problems()
                if not found:
                    return
            self.page.wait_for_timeout(STEP)
        raise AssertionError(f"after {RENDER // 1000} s: {'; '.join(found)}")

    def charts(self, count: int, title: str) -> None:
        """Wait until this page, not the one before, has drawn all its charts."""
        heading = PAGES[title]
        self.until(lambda: page_problems(self.page.evaluate(READ_PAGE), heading, count))

    def chart(self, nth: int, want: Series, year: str, *, money: bool) -> None:
        """Wait until the nth chart shows exactly ``want``, or say how it differs."""
        plots = self.page.locator("[data-testid=stPlotlyChart] .js-plotly-plot")

        def differs() -> list[str]:
            if plots.count() <= nth:
                return [f"chart {nth + 1} is missing"]
            drawn = plots.nth(nth).evaluate(READ_CHART)
            return [f"chart {nth + 1}: {p}" for p in chart_problems(drawn, want, year, money=money)]

        self.until(differs)

    def hover(self, nth: int, want: Series, *, money: bool) -> None:
        """Point at every year of a chart and read the label that appears."""
        plot = self.page.locator("[data-testid=stPlotlyChart] .js-plotly-plot").nth(nth)
        plot.scroll_into_view_if_needed()
        area = plot.locator(".nsewdrag").first.bounding_box()
        if area is None:
            raise AssertionError("no chart area")
        for i, year in enumerate(sorted({y for s in want.values() for y in s})):
            tick = plot.locator(".xtick text").nth(i).bounding_box()
            if tick is None:
                raise AssertionError(f"{year} has no label")
            expected = [year] + [
                f"{name} : {shown_value(s[year], money=money)}"
                for name, s in want.items()
                if year in s
            ]
            self.page.mouse.move(tick["x"] + tick["width"] / 2, area["y"] + area["height"] / 2)
            label: list[str] = []
            for _ in range(20):
                self.page.wait_for_timeout(100)
                label = plot.locator(".hoverlayer text").all_text_contents()
                if label == expected:
                    break
            if label != expected:
                raise AssertionError(f"pointing at {year} shows {label}, not {expected}")
        self.page.mouse.move(5, 5)

    def ask(self, question: str) -> None:
        box = self.page.get_by_label("Your question")
        box.fill(question)
        self.page.get_by_role("button", name="Ask", exact=True).click()


def use_the_assistant(b: Browser, url: str) -> None:
    page = b.page

    def right_app() -> None:
        page.goto(url)
        b.see("Try an example")
        for text in (
            "12 large US companies",
            "LIVE KEYWORD DOCUMENT SEARCH",
            "RECORDED AI RESPONSES",
        ):
            b.see(text)
        if b.menu() != len(PAGES):
            raise AssertionError(f"{b.menu()} of {len(PAGES)} pages are in the menu")

    b.check("the app opens and is FinSight", right_app, "01_home")
    if not b.results[0]["ok"]:
        return
    example = "Microsoft's revenue growth, 2023 to 2025"

    def click_example() -> None:
        page.get_by_role("button", name=example).click()
        b.see("32.9%")
        b.see("SEC sources")

    b.check("an example question is answered with sources", click_example, "02_answer")

    def citation_link() -> None:
        page.get_by_text("[S1]").last.click()
        link = page.get_by_role("link", name="Open the filing on sec.gov").first
        link.wait_for(state="visible", timeout=WAIT)
        target = link.get_attribute("href") or ""
        if not target.startswith("https://www.sec.gov/Archives/"):
            raise AssertionError(f"the source links to {target!r}")

    b.check("a source opens and links to the SEC filing", citation_link)

    def repeated() -> None:
        for year, figure in (("2023", "383,285"), ("2024", "391,035"), ("2023", "383,285")):
            b.ask(f"What was Apple's revenue in {year}?")
            b.see(figure)

    b.check("repeated questions each get their own answer", repeated)

    def refresh() -> None:
        page.reload()
        b.see("Try an example")

    b.check("the page survives a refresh", refresh)


def awkward_questions(b: Browser) -> None:
    def unsupported() -> None:
        b.ask("What was Netflix's revenue in 2024?")
        b.see("This demo covers")

    b.check("an unsupported company is explained", unsupported)

    def refuse() -> None:
        b.ask("Should I put my savings in Tesla?")
        b.see("can't give investment advice")

    b.check("investment advice is declined", refuse, "03_advice")

    def quoted() -> None:
        b.ask("What legal proceedings did Johnson & Johnson report in 2024?")
        b.see("LIVE KEYWORD DOCUMENT SEARCH")
        b.see("They may not answer it")

    b.check("a text answer is labelled as keyword search", quoted, "04_text_answer")

    def too_short() -> None:
        b.ask("ab")
        b.see("Type a question first")

    b.check("a too-short question gets a hint", too_short)

    def long_question() -> None:
        b.ask(
            "What was Apple's revenue in 2024? " + "Please be precise. " * 20
        )  # the box takes 500 characters
        b.see("391,035")

    b.check("a very long question still works", long_question, "05_long_question")


MONEY = ("Revenue", "Net income")
MARGINS = ("Gross margin", "Operating margin", "Net margin")
THREE = ("AAPL", "MSFT", "NVDA")  # what the comparison page opens with


def overview(b: Browser, data: Published, ticker: str, year: str) -> None:
    b.charts(2, "Company overview")
    b.chart(0, data.company(ticker, MONEY), year, money=True)
    b.chart(1, data.company(ticker, MARGINS), year, money=False)


def comparison(
    b: Browser, data: Published, tickers: tuple[str, ...], figure: str, year: str
) -> None:
    b.charts(1, "Company comparison")
    b.chart(0, data.compared(tickers, figure), year, money=figure in MONEY)


def use_the_charts(b: Browser, data: Published) -> None:
    page = b.page

    def open_overview() -> None:
        b.go("Company overview")
        overview(b, data, "AAPL", "FY2025")

    b.check("company overview draws two charts", open_overview, "06_overview")

    def point_at_overview() -> None:
        b.hover(0, data.company("AAPL", MONEY), money=True)
        b.hover(1, data.company("AAPL", MARGINS), money=False)

    b.check("both overview charts show the right values on hover", point_at_overview)

    def pick_jnj() -> None:
        b.pick(0, "Johnson")
        b.see("Health Care")
        overview(b, data, "JNJ", "FY2025")

    b.check("another company can be chosen", pick_jnj, "07_overview_jnj")

    def pick_year() -> None:
        b.pick(1, "FY2023")
        b.see("J&J separated its consumer business")
        overview(b, data, "JNJ", "FY2023")

    b.check("another year can be chosen, with J&J's caution", pick_year, "07_overview_jnj_2023")

    def open_comparison() -> None:
        b.go("Company comparison")
        comparison(b, data, THREE, "Revenue", "FY2025")

    b.check("company comparison draws a chart", open_comparison, "08_compare")
    b.check("charts show values on hover",
            lambda: b.hover(0, data.compared(THREE, "Revenue"), money=True), "08_compare_hover")  # fmt: skip

    def other_figure() -> None:
        b.pick(0, "Net margin")
        comparison(b, data, THREE, "Net margin", "FY2025")
        b.hover(0, data.compared(THREE, "Net margin"), money=False)

    b.check("another figure can be compared", other_figure, "08_compare_net_margin")

    def other_year() -> None:
        b.pick(1, "FY2023")
        comparison(b, data, THREE, "Net margin", "FY2023")

    b.check("another year can be ranked", other_year, "08_compare_2023")

    def fourth_company() -> None:
        page.locator("[data-testid=stMultiSelect] input").first.click()
        page.keyboard.type("Coca")
        page.keyboard.press("Enter")
        page.keyboard.press("Escape")
        comparison(b, data, (*THREE, "KO"), "Net margin", "FY2023")

    b.check("a fourth company can be added", fourth_company, "08_compare_four")


def search_and_records(b: Browser) -> None:
    page = b.page

    def search() -> None:
        b.go("SEC filing search")
        page.get_by_label("Words to look for").fill("export controls")
        page.get_by_role("button", name="Search", exact=True).click()
        b.see("closest passages")

    b.check("filing search finds passages", search, "09_search")

    def nothing() -> None:
        page.get_by_label("Words to look for").fill("zzqx wvvk")
        page.get_by_role("button", name="Search", exact=True).click()
        b.see("No passages contain those words")

    b.check("a search with no matches says so", nothing)

    def option(name: str) -> int:
        """Choose a filter; its label says how many answers it holds, and that many must appear."""
        choice = page.locator("[data-testid=stRadio] label").filter(
            has_text=re.compile(rf"^\s*{name} \(")
        )
        count = int(re.findall(r"\((\d+)\)", choice.first.inner_text())[0])
        choice.first.click()
        answers = page.locator("[data-testid=stExpander]")

        def wrong() -> list[str]:
            listed = answers.count()
            return [] if listed == count else [f"{name} says {count} and lists {listed}"]

        b.until(wrong)
        return count

    def recorded() -> None:
        b.go("Recorded AI answers")
        b.see("Nothing on this page is generated live")
        seen = {name: option(name) for name in ("All", "Correct", "Not evaluated", "Incorrect")}
        if seen != {"All": 49, "Correct": 26, "Not evaluated": 15, "Incorrect": 8}:
            raise AssertionError(str(seen))
        b.see("Incorrect: ")

    b.check("recorded answers are labelled", recorded, "10_recorded")

    def failures() -> None:
        if option("Model failures") != 2:
            raise AssertionError("there should be two recorded model failures")
        page.get_by_text("Not evaluated, model failure").first.click()
        b.see("Recorded model failure.")
        b.see('"name":"search_filings"')  # what the model really printed

    b.check("a recorded model failure is not shown as an app error", failures, "10_model_failure")
    b.check("answers with unsupported claims can be listed",
            lambda: option("Unsupported"), "10_unsupported")  # fmt: skip
    b.check("the evaluation page opens",
            lambda: (b.go("Evaluation and methodology"), b.see("What 0.567 means")), "11_evaluation")  # fmt: skip


def on_a_phone(b: Browser, url: str, data: Published, addresses: list[str]) -> None:
    """Every page on a phone: by its address, then through the folded menu as a visitor would."""
    page = b.page

    def first_overview() -> None:
        overview(b, data, "AAPL", "FY2025")
        b.hover(0, data.company("AAPL", MONEY), money=True)

    def first_comparison() -> None:
        comparison(b, data, THREE, "Revenue", "FY2025")
        b.hover(0, data.compared(THREE, "Revenue"), money=True)

    first_view = {"Company overview": first_overview, "Company comparison": first_comparison}
    for i, address in enumerate(addresses, start=1):
        target = urljoin(url.rstrip("/") + "/", address)
        name = urlsplit(target).path.strip("/") or "home"

        title = list(PAGES)[i - 1]  # the menu lists the pages in this order

        def by_address(target: str = target, title: str = title) -> None:
            page.goto(target)
            heading = page.get_by_role("heading", name=PAGES[title], exact=True)
            heading.first.wait_for(state="visible", timeout=WAIT)
            if title in first_view:
                first_view[title]()

        b.check(f"phone, by address: {name}", by_address, f"phone_{i}")

    def by_menu(title: str) -> None:
        side = page.locator("[data-testid=stSidebar]")
        if side.get_attribute("aria-expanded") != "true":
            page.locator("[data-testid=stExpandSidebarButton]").click()
        page.locator("[data-testid=stSidebar][aria-expanded=true]").wait_for(timeout=WAIT)
        b.go(title)
        # On a phone the open menu covers the page, so it has to close by itself.
        page.locator("[data-testid=stSidebar][aria-expanded=false]").wait_for(
            state="attached", timeout=WAIT
        )

    page.goto(url)
    b.settle()

    def chart_on_phone(title: str) -> None:
        by_menu(title)
        first_view[title]()

    charted = {
        "Company overview": "phone_chart_overview",
        "Company comparison": "phone_chart_compare",
    }
    for title in [*list(PAGES)[1:], next(iter(PAGES))]:  # the first page is open already
        run = chart_on_phone if title in charted else by_menu
        b.check(f"phone, from the menu: {title}", lambda t=title, r=run: r(t), charted.get(title))  # type: ignore[misc]


def use_everything(chrome: ChromeBrowser, url: str, out: Path, data: Published) -> dict[str, Any]:
    """One complete visit, on a desktop and then on a phone, both starting with empty storage."""
    network = Network()
    desktop = chrome.new_context(viewport={"width": 1280, "height": 1700})
    page = desktop.new_page()
    network.watch(page)
    b = Browser(page, out)
    use_the_assistant(b, url)
    if b.results[0]["ok"]:
        awkward_questions(b)
        use_the_charts(b, data)
        search_and_records(b)
        links = page.locator("[data-testid=stSidebarNavLink]")
        addresses = [str(a.get_attribute("href")) for a in links.all()]
        # Not Playwright's is_mobile: it zooms out to fit, which would hide sideways scrolling.
        phone = chrome.new_context(
            viewport={"width": 390, "height": 844}, user_agent=PHONE, has_touch=True
        )
        small = Browser(phone.new_page(), out)
        small.results = b.results
        network.watch(small.page)
        on_a_phone(small, url, data, addresses)
        b = small
    else:
        print("The app did not open, so the other pages were not tried. See its own log.")
    requests, unexplained = network.report()

    def quiet() -> None:
        if unexplained:
            raise AssertionError("; ".join(unexplained))

    b.check("every failed request and browser error is explained", quiet)
    for context in chrome.contexts:
        context.close()
    failed = [r["check"] for r in b.results if not r["ok"]]
    return {"passed": len(b.results) - len(failed), "failed": failed, "checks": b.results,
            "failed_requests": requests, "console_messages": network.messages,
            "unexplained": unexplained}  # fmt: skip


def combine(visits: list[dict[str, Any]]) -> dict[str, Any]:
    """The report shows the first visit with a failure, so one bad visit cannot be averaged away."""
    worst = next((v for v in visits if v["failed"]), visits[0])
    return {**worst, "visits": [{"passed": v["passed"], "failed": v["failed"]} for v in visits]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--out", type=Path, default=Path("demo_check/screens"))
    parser.add_argument("--data", type=Path, default=Path("demo_data/facts.duckdb"))
    parser.add_argument("--repeat", type=int, default=1, help="complete visits, one after another")
    args = parser.parse_args()
    data = Published(args.data)
    visits = []
    with sync_playwright() as p:
        try:
            chrome = p.chromium.launch(channel="chrome")
        except Error:
            chrome = p.chromium.launch()
        for n in range(1, args.repeat + 1):
            out = args.out if n == 1 else args.out.with_name(f"{args.out.name}_visit_{n}")
            out.mkdir(parents=True, exist_ok=True)
            print(f"---- visit {n} of {args.repeat}")
            visits.append(use_everything(chrome, args.url, out, data))
        version = chrome.version
        chrome.close()
    (args.out.parent / "browser.json").write_text(
        json.dumps({"chrome": version, **combine(visits)}, indent=2) + "\n", encoding="utf-8"
    )
    for n, v in enumerate(visits, start=1):
        print(f"visit {n}: {v['passed']} of {len(v['checks'])} passed")
    sys.exit(1 if any(v["failed"] for v in visits) else 0)


if __name__ == "__main__":
    main()
