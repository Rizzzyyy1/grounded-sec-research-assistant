"""Open the running demo in Google Chrome, use it as a visitor would, and save screenshots.

    python scripts/browser_check.py http://localhost:8599 --out demo_check/screens

Needs ``pip install playwright`` and an installed Google Chrome (or ``playwright install chromium``).
Every page is checked for Python errors, missing content, sideways scrolling and browser errors.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import Error, Page, sync_playwright

WAIT = 60_000
PAGES = {
    "Research assistant": "FinSight",
    "Company overview": "Company overview",
    "Company comparison": "Company comparison",
    "SEC filing search": "SEC filing search",
    "Recorded AI answers": "Recorded AI answers",
    "Evaluation and methodology": "Evaluation and methodology",
}
ERRORS = "[data-testid=stException], [data-testid=stAlertContentError]"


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
    example = "How much did Microsoft's revenue grow from 2023 to 2025?"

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


def use_the_charts(b: Browser) -> None:
    page = b.page

    def charts(count: int) -> None:
        page.locator(".js-plotly-plot .plot").nth(count - 1).wait_for(state="visible", timeout=WAIT)

    b.check("company overview draws two charts",
            lambda: (b.go("Company overview"), charts(2)), "06_overview")  # fmt: skip

    def pick_jnj() -> None:
        page.locator("[data-testid=stSelectbox]").first.locator("input").click()
        page.keyboard.type("Johnson")
        page.keyboard.press("Enter")
        b.see("Health Care")
        charts(2)

    b.check("another company can be chosen", pick_jnj, "07_overview_jnj")

    def pick_year() -> None:
        page.locator("[data-testid=stSelectbox]").nth(1).locator("input").click()
        page.keyboard.type("FY2023")
        page.keyboard.press("Enter")
        b.see("J&J separated its consumer business")

    b.check("another year can be chosen, with J&J's caution", pick_year, "07_overview_jnj_2023")
    b.check("company comparison draws a chart",
            lambda: (b.go("Company comparison"), charts(1)), "08_compare")  # fmt: skip

    def hover() -> None:
        box = page.locator(".js-plotly-plot .plot").first.bounding_box()
        if box is None:
            raise AssertionError("no chart area")
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.locator(".hoverlayer .legend, .hoverlayer .hovertext").first.wait_for(timeout=5000)

    b.check("charts show values on hover", hover)

    def other_figure() -> None:
        page.locator("[data-testid=stSelectbox]").first.locator("input").click()
        page.keyboard.type("Net margin")
        page.keyboard.press("Enter")
        b.see("Net margin, FY")
        charts(1)

    b.check("another figure can be compared", other_figure, "08_compare_net_margin")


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

    def recorded() -> None:
        b.go("Recorded AI answers")
        b.see("Nothing on this page is generated live")
        page.locator("[data-testid=stRadio] label").filter(has_text="Incorrect").first.click()
        b.see("Incorrect: ")

    b.check("recorded answers are labelled", recorded, "10_recorded")
    b.check("the evaluation page opens",
            lambda: (b.go("Evaluation and methodology"), b.see("What 0.567 means")), "11_evaluation")  # fmt: skip


def narrow_screen(b: Browser, url: str) -> None:
    """Every page at phone width: by its address, then through the folded menu as a visitor would."""
    page = b.page
    links = page.locator("[data-testid=stSidebarNavLink]")
    addresses = [str(a.get_attribute("href")) for a in links.all()]
    page.set_viewport_size({"width": 390, "height": 844})
    for i, address in enumerate(addresses, start=1):
        target = urljoin(url.rstrip("/") + "/", address)
        name = target.rstrip("/").rsplit("/", 1)[-1] if address.strip("/") else "home"

        def by_address(target: str = target) -> None:
            page.goto(target)
            page.get_by_role("heading").first.wait_for(state="visible", timeout=WAIT)

        b.check(f"phone, by address: {name}", by_address, f"phone_{i}")

    def by_menu(title: str) -> None:
        side = page.locator("[data-testid=stSidebar]")
        if side.get_attribute("aria-expanded") != "true":
            page.locator("[data-testid=stExpandSidebarButton]").click()
        page.locator("[data-testid=stSidebar][aria-expanded=true]").wait_for(timeout=WAIT)
        b.go(title)

    page.goto(url)
    b.settle()
    for title in [*list(PAGES)[1:], next(iter(PAGES))]:  # the first page is open already
        b.check(f"phone, from the menu: {title}", lambda t=title: by_menu(t))  # type: ignore[misc]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--out", type=Path, default=Path("demo_check/screens"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    noise: list[str] = []
    with sync_playwright() as p:
        try:
            chrome = p.chromium.launch(channel="chrome")
        except Error:
            chrome = p.chromium.launch()
        page = chrome.new_page(viewport={"width": 1280, "height": 1700})
        page.on("console", lambda m: noise.append(m.text[:300]) if m.type == "error" else None)
        page.on("pageerror", lambda e: noise.append(str(e)[:300]))
        b = Browser(page, args.out)
        use_the_assistant(b, args.url)
        if b.results[0]["ok"]:
            awkward_questions(b)
            use_the_charts(b)
            search_and_records(b)
            narrow_screen(b, args.url)
        else:
            print("The app did not open, so the other pages were not tried. See its own log.")
        chrome.close()
    failed = [r["check"] for r in b.results if not r["ok"]]
    report = {"passed": len(b.results) - len(failed), "failed": failed, "checks": b.results,
              "browser_console_errors": sorted(set(noise))}  # fmt: skip
    (args.out.parent / "browser.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
