"""Uses the web panel without a mouse, on a narrow screen and through what a screen reader is told.

    pip install playwright && playwright install chromium
    npm install --no-save --prefix build/axe axe-core@4.14.1
    python scripts/check_access.py [build/axe/node_modules/axe-core/axe.min.js]

It lists every problem and ends with 1 if there is one. axe-core finds what a program can
find (names, roles, contrast); the rest of this script tries what axe-core cannot: whether
the whole work can be done with the keys, and whether anything is cut off at 320 pixels,
which is what a 1280 pixel screen shows at 400 % (WCAG 2.2, 1.4.10).
"""

from __future__ import annotations

import logging
import shutil
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from playwright.sync_api import Locator, Page, expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_panel import ROOT, serve

AXE = ROOT / "build" / "axe" / "node_modules" / "axe-core" / "axe.min.js"
STANDARD = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]
WIDTHS = {"wide": 1400, "phone": 390, "zoomed": 320}
MAX_TABS = 200

FOCUS_VISIBLE = """() => {
  const e = document.activeElement, s = getComputedStyle(e);
  return e !== document.body && (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0);
}"""
# What sticks out of the page, unless one of its parents can be scrolled to it.
CUT_OFF = """() => [...document.querySelectorAll('body *')].filter(e => {
  const box = e.getBoundingClientRect();
  if (!box.width || !box.height || box.right <= innerWidth + 1) return false;
  for (let p = e.parentElement; p && p !== document.body; p = p.parentElement)
    if (['auto', 'scroll'].includes(getComputedStyle(p).overflowX)) return false;
  return true;
}).map(e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '.' + e.className)).slice(0, 5)"""


# Borders of what can be typed in or pressed need 3:1 (1.4.11); axe-core does not look at them.
FAINT_BORDERS = """() => {
  const light = c => { const v = c.match(/[\\d.]+/g).slice(0, 3).map(x => x / 255)
    .map(x => x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4);
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
  const behind = e => { for (let p = e.parentElement; p; p = p.parentElement) {
    const c = getComputedStyle(p).backgroundColor; if (!/, 0\\)$/.test(c)) return c; } };
  const used = 'input:not([type=checkbox]), select, button.secondary, .button-link';
  return [...document.querySelectorAll(used)]
    .filter(e => e.offsetParent && !e.disabled).filter(e => {
      const border = light(getComputedStyle(e).borderTopColor), around = light(behind(e));
      const [a, b] = [border, around].sort((x, y) => y - x);
      return (a + .05) / (b + .05) < 3; })
    .map(e => e.id || e.textContent);
}"""
# The demo data does not show every colour, so one label of each kind is put into the table.
EVERY_LABEL = """() => {
  const kinds = [...['info', 'low', 'medium', 'high', 'critical'].map(x => 'level ' + x),
    'verdict confirmed', 'verdict false_positive', 'hint-tag',
    ...['completed', 'failed', 'running', 'queued'].map(x => 'badge ' + x),
    ...['recon_access', 'access', 'post_access'].map(x => 'chip stage ' + x),
    'chip added', 'chip removed',
    'status ok', 'status error', 'audit-state ok', 'audit-state error',
    'contrib-value positive', 'contrib-value negative', 'contrib-value zero', 'muted'];
  for (const selected of ['', 'selected']) {
    const row = document.querySelector('#finding-rows').insertRow();
    row.className = selected;
    for (const kind of kinds) {
      const label = document.createElement('span');
      label.className = kind; label.textContent = kind;
      row.insertCell().append(label);
    }
  }
}"""


class Report:
    def __init__(self) -> None:
        self.problems: list[str] = []

    def attempt(self, name: str, step: Callable[[], object]) -> None:
        """A step that fails is written down, and the next one is still tried."""
        try:
            step()
        except (AssertionError, TimeoutError) as error:
            self.problems.append(f"{name}: {str(error).strip().splitlines()[0]}")
        except Exception as error:  # Playwright has its own TimeoutError
            self.problems.append(f"{name}: {type(error).__name__}: {str(error).splitlines()[0]}")

    def axe(self, page: Page, where: str) -> None:
        result = page.evaluate(
            "tags => axe.run(document, {runOnly: tags, resultTypes: ['violations']})", STANDARD
        )
        for found in result["violations"]:
            places = ", ".join(str(node["target"][0]) for node in found["nodes"][:5])
            self.problems.append(f"{where}: {found['id']} ({found['impact']}): {places}")


def tab_to(page: Page, target: Locator, backwards: bool = False) -> int:
    """Reaches the target with the Tab key alone, and wants to see where it is."""
    for presses in range(1, MAX_TABS + 1):
        page.keyboard.press("Shift+Tab" if backwards else "Tab")
        if target.evaluate("e => e === document.activeElement"):
            assert page.evaluate(FOCUS_VISIBLE), "the focus cannot be seen"
            return presses
    raise AssertionError(f"not reached with {MAX_TABS} presses of Tab")


def focused(page: Page, selector: str) -> None:
    where = page.evaluate("() => document.activeElement.outerHTML.slice(0, 80)")
    assert page.evaluate("s => document.activeElement.matches(s)", selector), (
        f"the focus should be on {selector} and is on {where}"
    )


def by_keyboard(page: Page, address: str, report: Report) -> None:
    page.goto(f"{address}/dashboard")
    page.select_option("#source-select", index=0)

    def control(rows: str, number: int) -> Locator:
        row = page.locator(rows).nth(number)
        return row.locator("button") if row.locator("button").count() else row

    def start() -> None:
        tab_to(page, page.locator("#run-button"))
        page.keyboard.press("Enter")
        expect(page.locator("#run-status")).to_have_text("completed", timeout=15_000)
        focused(page, "#run-button")

    def choose(key: str, number: int) -> Callable[[], None]:
        def step() -> None:
            page.locator("#finding-rows tr").first.click()
            page.locator("#hide-hinted, #run-button").last.focus()
            tab_to(page, control("#finding-rows tr", 0))
            for _ in range(number):
                page.keyboard.press("ArrowDown")
            focused(page, f"#finding-rows tr:nth-child({number + 1}) *")
            page.keyboard.press(key)
            expect(page.locator("#finding-rows tr").nth(number)).to_have_class("selected")
            focused(page, f"#finding-rows tr:nth-child({number + 1}) *")

        return step

    def past_the_list() -> None:
        """However long the list is, the reasons for the score are a few keys away."""
        control("#finding-rows tr", 2).focus()
        presses = tab_to(page, page.locator("#explain-button"))
        assert presses <= 3, f"{presses} presses of Tab from a finding to its explanation"

    def decide() -> None:
        tab_to(page, page.locator("[data-verdict=confirmed]"))
        page.keyboard.press("Enter")
        expect(page.locator("#triage-current")).to_contain_text("real threat")
        page.wait_for_timeout(200)
        focused(page, "[data-verdict=confirmed]")

    def open_rules() -> None:
        tab_to(page, page.locator("#rules-button"), backwards=True)
        page.keyboard.press("Enter")
        expect(page.locator("#rules-view")).to_be_visible()
        focused(page, "#rules-view h1")

    def open_run() -> None:
        tab_to(page, control("#run-list li", 0), backwards=True)
        page.keyboard.press("Space")
        expect(page.locator("#run-view")).to_be_visible(timeout=3000)
        focused(page, "#run-title")

    def skip() -> None:
        page.reload()
        expect(page.locator("#run-view")).to_be_visible()
        page.keyboard.press("Tab")
        page.keyboard.press("Enter")
        focused(page, "main")

    report.attempt("keys: start an analysis", start)
    report.attempt("keys: choose a finding with Enter", choose("Enter", 1))
    report.attempt("keys: choose a finding with Space", choose("Space", 3))
    report.attempt("keys: from a finding to its reasons", past_the_list)
    report.attempt("keys: decide", decide)
    report.attempt("keys: open the rules", open_rules)
    report.attempt("keys: open a run with Space", open_run)
    report.attempt("keys: skip to the results", skip)


def look(page: Page, report: Report, where: str) -> None:
    report.axe(page, where)
    cut = page.evaluate(CUT_OFF)
    if cut:
        report.problems.append(f"{where}: cut off: {', '.join(cut)}")
    faint = page.evaluate(FAINT_BORDERS)
    if faint:
        report.problems.append(f"{where}: border too faint: {', '.join(faint)}")


def every_view(page: Page, report: Report) -> None:
    views = {"run": "#explain-button", "rules": "#rules-button", "audit": "#audit-button"}
    views["difference"] = "#diff-button"
    for width_name, width in WIDTHS.items():
        page.set_viewport_size({"width": width, "height": 850})
        page.locator("#run-list li").first.locator("button, .run-id").first.click()
        for view, button in views.items():
            page.click(button)
            page.wait_for_timeout(400)
            where = f"{view}, {width_name}"
            look(page, report, where)
    page.set_viewport_size({"width": WIDTHS["wide"], "height": 850})
    page.locator("#run-list li").first.locator("button, .run-id").first.click()
    expect(page.locator("#run-view")).to_be_visible()
    page.evaluate(EVERY_LABEL)
    report.axe(page, "every kind of label")


def wrong_key(page: Page, address: str, report: Report) -> None:
    """A refused key has to be told in words; up to v0.24.0 only the border turned red."""

    def step() -> None:
        page.goto(f"{address}/dashboard")
        page.fill("#key-input", "pck_wrong")
        page.keyboard.press("Enter")
        expect(page.locator("#key-error")).to_contain_text("not valid", timeout=3000)
        focused(page, "#key-input")

    for width_name, width in WIDTHS.items():
        page.set_viewport_size({"width": width, "height": 850})
        report.attempt(f"keys: a wrong API key, {width_name}", step)
        look(page, report, f"key form, {width_name}")


def main() -> int:
    logging.disable(logging.CRITICAL)
    script = Path(sys.argv[1]) if len(sys.argv) > 1 else AXE
    report = Report()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp, sync_playwright() as p:
        folder = Path(temp)
        shutil.copy(ROOT / "data" / "samples" / "demo.json", folder)
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 850})
        page.add_init_script(path=script)
        page.on("pageerror", lambda error: report.problems.append(f"script: {error}"))
        address, _ = serve(folder, "access", auth=False)
        by_keyboard(page, address, report)
        every_view(page, report)
        address, _ = serve(folder, "keys", auth=True)
        wrong_key(page, address, report)
        browser.close()
    for problem in report.problems:
        print(problem)
    print(f"{len(report.problems)} problems")
    return 1 if report.problems else 0


if __name__ == "__main__":
    sys.exit(main())
