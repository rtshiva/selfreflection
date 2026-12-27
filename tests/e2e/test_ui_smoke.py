"""Optional Playwright E2E smoke test (desktop + iPhone viewport).

Run manually when Playwright is installed:
    pip install playwright && playwright install chromium
    pytest tests/e2e/test_ui_smoke.py
"""
import os
import threading
import time

import pytest

playwright = pytest.importorskip("playwright.sync_api")


def test_ui_smoke_desktop_and_iphone(tmp_path):
    os.environ["JUDGMENT_DB_PATH"] = str(tmp_path / "e2e.db")
    os.environ["JUDGMENT_BACKUP_DIR"] = str(tmp_path / "backups")

    import uvicorn
    from backend.main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=8765, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(0.8)

    try:
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch()
            # Desktop viewport
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto("http://127.0.0.1:8765")
            page.wait_for_selector("#f-statement")
            page.fill("#f-statement", "E2E smoke prediction")
            page.click('#conf-chips button[data-conf="0.75"]')
            page.click("#btn-commit")
            # Auto-expands rigor and focuses resolution criteria
            page.wait_for_selector("#rigor-details[open]")
            page.fill("#f-resolution", "Smoke test passes")
            page.click("#btn-commit")
            page.wait_for_selector(".card .entry-title")
            assert "E2E smoke prediction" in page.content()

            # iPhone viewport
            mobile = browser.new_page(viewport={"width": 390, "height": 844})
            mobile.goto("http://127.0.0.1:8765")
            assert mobile.is_visible(".bottom-nav")
            mobile.click('.bottom-nav button[data-tab="analytics"]')
            mobile.wait_for_selector("h1")
            browser.close()
    finally:
        server.should_exit = True
