"""Uses the web panel in Chromium the way an analyst does, with hostile names in the data.

    pip install playwright && playwright install chromium
    python scripts/check_panel.py [PICTURE.png]
"""

from __future__ import annotations

import csv
import logging
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
import yaml
from playwright.sync_api import Page, expect, sync_playwright

from phantom_core.api.app import create_app
from phantom_core.api.auth import KeyStore, Role

ROOT = Path(__file__).resolve().parent.parent
EVIL = "<img src=x onerror=window.hit=1>"
RULE = {"id": "C-1", "title": f"Own rule {EVIL}", "where": {"event_type": "login_failed"}}


def serve(folder: Path, name: str, auth: bool) -> tuple[str, Path]:
    settings = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    settings["custom_rules"] = [RULE]
    store = folder / f"{name}.db"
    app = create_app(settings, store, allowed_source_dirs=[folder], auth_enabled=auth)
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="critical"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    return f"http://127.0.0.1:{port}", store


def write_events(path: Path) -> None:
    fields = ["event_id", "timestamp", "source", "asset_id", "event_type", "severity", "actor"]
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(fields)
        for i in range(5):
            stamp = f"2026-01-01T10:0{i}:00Z"
            writer.writerow([f"E{i}", stamp, "auth", "LAB-01", "login_failed", 2, EVIL])


def no_injection(page: Page) -> None:
    assert page.evaluate("window.hit") is None and page.locator("main img").count() == 0


def open_panel(page: Page, address: str) -> None:
    page.goto(f"{address}/dashboard")
    page.click("#run-button")
    expect(page.locator("#run-status")).to_have_text("completed", timeout=15_000)
    expect(page.locator("#finding-rows tr")).not_to_have_count(0)
    page.locator("#finding-rows tr").first.click()
    no_injection(page)


def check_rules_and_audit(page: Page, store: Path, picture: str | None) -> None:
    page.click("[data-verdict=confirmed]")
    expect(page.locator("#triage-current")).to_contain_text("real threat")

    page.click("#rules-button")
    expect(page.locator("#rule-rows")).to_contain_text("configuration")
    expect(page.locator("#run-view")).to_be_hidden()

    page.click("#audit-button")
    expect(page.locator("#audit-state")).to_contain_text("2 entries, unbroken")
    expect(page.locator("#audit-rows tr")).to_have_count(2)
    head = page.inner_text("#audit-head")
    page.fill("#audit-anchor", head)
    page.click("#audit-form button")
    expect(page.locator("#audit-state")).to_contain_text("still the same")
    page.fill("#audit-anchor", "nonsense")
    page.click("#audit-form button")
    expect(page.locator("#audit-state")).to_contain_text("VALIDATION_ERROR")
    page.fill("#audit-anchor", "")
    page.select_option("#audit-action", "finding.decided")
    expect(page.locator("#audit-rows tr")).to_have_count(1)
    page.select_option("#audit-action", "key.revoked")
    expect(page.locator("#audit-rows")).to_contain_text("nothing of this kind")
    page.select_option("#audit-action", "")
    page.click("#audit-button")
    if picture:
        page.screenshot(path=picture)

    with sqlite3.connect(store) as connection:
        connection.execute("UPDATE audit_log SET actor = ? WHERE seq = 1", (EVIL,))
    page.click("#audit-button")
    expect(page.locator("#audit-state")).to_contain_text("Changed: entry 1 was changed")
    expect(page.locator("#audit-rows")).to_contain_text("onerror")
    no_injection(page)

    page.locator("#run-list li").first.click()
    expect(page.locator("#run-view")).to_be_visible()
    expect(page.locator("#audit-view")).to_be_hidden()


def check_keys(page: Page, address: str, store: Path) -> None:
    create = KeyStore(store).create
    keys = {role: create(role.value, role)[1] for role in (Role.ANALYST, Role.ADMIN)}
    page.goto(f"{address}/dashboard")
    for role, visible in ((Role.ANALYST, False), (Role.ADMIN, True)):
        page.evaluate("sessionStorage.clear()")
        page.reload()
        page.fill("#key-input", keys[role])
        page.click("#key-form button")
        expect(page.locator("#whoami")).to_contain_text(role.value)
        expect(page.locator("#audit-button")).to_be_visible(visible=visible)
    page.click("#audit-button")
    expect(page.locator("#audit-rows")).to_contain_text("created a key")


def main() -> None:
    logging.disable(logging.CRITICAL)
    problems: list[str] = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        write_events(folder / "events.csv")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1400, "height": 850})
            page.on("pageerror", lambda error: problems.append(str(error)))
            address, store = serve(folder, "open", auth=False)
            open_panel(page, address)
            check_rules_and_audit(page, store, sys.argv[1] if len(sys.argv) > 1 else None)
            address, store = serve(folder, "keys", auth=True)
            check_keys(page, address, store)
            browser.close()
    assert not problems, problems
    print("the panel works")


if __name__ == "__main__":
    main()
