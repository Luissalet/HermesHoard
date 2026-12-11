"""Opt-in browser and stdio integration against a temporary native Hermes instance."""
import asyncio
import os
from pathlib import Path
import socket
import sys
import threading
import time

import httpx
import pytest
import uvicorn

from hermes_hoard.app import create_app
from tantalus_hoard.model import SearchHit

ROOT = Path(__file__).resolve().parents[1]


async def check_stdio(url, tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")],
                                  env={**os.environ, "HERMES_DATA_DIR": str(tmp_path), "HERMES_URL": url})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            assert "offer_compare" in [t.name for t in (await session.list_tools()).tools]
            result = await session.call_tool("offer_compare", {"query": "edicion azul", "quoted_price": 7})
            assert not result.isError, result.content
            assert result.structuredContent["quote"]["vs_best"] == 1.5
            assert result.structuredContent["cheapest_match"]["pvp"] == 5
            result = await session.call_tool("page_status", {"query": "new.example"})
            assert not result.isError and result.structuredContent["total"] == 1
            new_page = result.structuredContent["pages"][0]
            assert new_page["alerts"] == "changes"
            updated = await session.call_tool("page_track", {"target_id": new_page["target_id"], "alerts": "silent"})
            assert not updated.isError and not updated.structuredContent["created"]


@pytest.mark.skipif(os.getenv("HERMES_BROWSER_TEST") != "1", reason="requires Playwright and a browser")
def test_compare_browser_and_mcp(tmp_path, monkeypatch):
    from playwright.sync_api import sync_playwright, expect
    for name in ("TANTALUS_OFFLINE", "PHILEAS_OFFLINE"):
        monkeypatch.setenv(name, "1")
    for name in ("TANTALUS_SCHEDULER", "HOARD_EVENTS"):
        monkeypatch.setenv(name, "0")
    monkeypatch.setenv("HOARD_HUB_URL", "http://127.0.0.1:1")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    app = create_app(tmp_path, port=port)
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", port=port))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(600):
            if server.started:
                break
            time.sleep(.1)
        assert server.started
        httpx.put(url + "/api/modules/products", json={"enabled": True}, timeout=90, trust_env=False).raise_for_status()
        svc = app.state.modules["products"].app.state.services
        w = svc.store.create_watcher(name="QA", mode="availability", config={})
        for i, (store, price, state) in enumerate([("Centro", 5.5, "IN_STOCK"), ("Norte", 6, "IN_STOCK"),
                                                  ("Sur", 4, "OUT_OF_STOCK")]):
            row = svc.store.create_target(w["id"], f"https://shop{i}.example/item", label="Sobre edición azul", retailer=store)
            svc.store.update_target(row["id"], last_price=price, last_state=state, last_check_ts=svc.clock(), last_currency="EUR")
        monkeypatch.setattr(svc.websearch, "search", lambda *_: ([SearchHit("https://new.example/product", "Tienda nueva")], {}))
        monkeypatch.setattr("tantalus_hoard.presence.check_url", lambda url: None)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=os.getenv("HERMES_TEST_CHANNEL") or None, headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 940})
            page.set_default_timeout(20000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url + "/products/")
            page.locator('a[href="#/compare"]').click()
            page.locator('[name=query]').fill("edicion azul")
            page.locator('[name=quoted_price]').fill("7")
            page.locator('[name=pvp]').fill("5")
            page.locator('[name=max_over_pct]').fill("10")
            page.locator('[name=group_by]').select_option("store")
            expect(page.locator(".cmp-offer")).to_have_count(2)
            expect(page.locator(".cmp-summary")).to_contain_text("Podrías ahorrar")
            page.locator(".cmp-offer button").first.click()
            page.get_by_text("Guardar PVP del producto").click()
            expect(page.get_by_text("PVP guardado", exact=True)).to_be_visible()
            page.get_by_text("Buscar en otras tiendas").click()
            expect(page.locator(".compare-lead")).to_contain_text("Tienda nueva")
            page.get_by_text("Ocultar", exact=True).first.click()
            expect(page.locator(".cmp-offer")).to_have_count(2)
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 940})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if os.getenv("HERMES_TEST_SHOTS"):
                    page.screenshot(path=str(Path(os.environ["HERMES_TEST_SHOTS"]) / f"compare-{width}.png"), full_page=True)
            page.set_viewport_size({"width": 1366, "height": 900})
            page.locator(".cmp-offer a[href^='#/target/']").first.click()
            expect(page.locator('[name=page-alerts]')).to_have_value("silent")
            page.get_by_text("Todas las fichas", exact=True).click()
            page.locator('[name=page-url]').fill("https://new.example/product")
            page.get_by_role("button", name="Vigilar ficha").click()
            expect(page.get_by_text("Ficha de producto", exact=True)).to_be_visible()
            page.locator('[name=page-alerts]').select_option("changes")
            expect(page.locator('[name=page-alerts]')).to_have_value("changes")
            page.get_by_text("Todas las fichas", exact=True).click()
            page.locator('[name=page-query]').fill("new.example")
            expect(page.get_by_text("1 ficha", exact=True)).to_be_visible()
            expect(page.get_by_role("link", name="new.example", exact=True)).to_be_visible()
            for width in (1366, 390):
                page.set_viewport_size({"width": width, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if os.getenv("HERMES_TEST_SHOTS"):
                    page.screenshot(path=str(Path(os.environ["HERMES_TEST_SHOTS"]) / f"pages-{width}.png"), full_page=True)
            assert not errors
            browser.close()
        asyncio.run(check_stdio(url, tmp_path))
    finally:
        server.should_exit = True
        thread.join(timeout=30)
        sock.close()
