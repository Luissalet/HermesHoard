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
from tantalus_hoard.model import IN_STOCK
from tantalus_hoard.radar.stocktcg import RadarOffer

ROOT = Path(__file__).resolve().parents[1]


async def check_stdio(url, tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")],
                                  env={**os.environ, "HERMES_DATA_DIR": str(tmp_path), "HERMES_URL": url})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            assert "market_explore" in [t.name for t in (await session.list_tools()).tools]
            result = await session.call_tool("market_explore", {"section": "saved"})
            assert not result.isError, result.content
            assert result.structuredContent["items"][0]["saved"]["max_price"] == 5
            result = await session.call_tool("market_feed", {})
            assert not result.isError and len(result.structuredContent["follows"]) == 2
            result = await session.call_tool("orders_board", {"query": "edicion azul"})
            assert not result.isError and result.structuredContent["total"] == 1
            assert result.structuredContent["route"]["stops"][0]["location"] == "Centro logístico"
            cards = await session.call_tool("search_spaces", {})
            assert not cards.isError and cards.structuredContent["total"] == 2
            for card in cards.structuredContent["cards"]:
                view = await session.call_tool("search_spaces", {"space_id": card["space_id"]})
                assert not view.isError and view.structuredContent["counts"]["starred"] == int(card["kind"] == "web")


@pytest.mark.skipif(os.getenv("HERMES_BROWSER_TEST") != "1", reason="requires Playwright and a browser")
def test_market_browser_and_mcp(tmp_path, monkeypatch):
    from playwright.sync_api import sync_playwright, expect
    for name in ("TANTALUS_OFFLINE", "PHILEAS_OFFLINE"):
        monkeypatch.setenv(name, "1")
    for name in ("TANTALUS_SCHEDULER", "PHILEAS_SCHEDULER", "HOARD_EVENTS"):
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
        httpx.put(url + "/api/modules/shipments", json={"enabled": True}, timeout=90, trust_env=False).raise_for_status()
        w = svc.store.create_watcher(name="QA", mode="availability", config={})
        for i, title in enumerate(("Sobre edición azul", "Caja carmesí", "Sobre de colección", "Cofre de invierno")):
            for store, price in (("Centro", 5.5), ("Norte", 6)):
                offer = RadarOffer("catalog", store, store.lower(), title, url=f"https://{store.lower()}.example/item/{i}",
                                   product_key=f"item-{i}", fmt="Colección", price=price + i, currency="EUR", lang="ES",
                                   image=f"https://photos.example/{store}.png", state=IN_STOCK)
                svc.radar._upsert(w, offer, {"chains": []}, baseline=True, now=svc.clock())
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=os.getenv("HERMES_TEST_CHANNEL") or None, headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 940})
            page.set_default_timeout(20000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("https://photos.example/*", lambda route: route.abort() if "Centro" in route.request.url
                       else route.fulfill(content_type="image/svg+xml", body='<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><circle cx="16" cy="16" r="13" fill="#287878"/></svg>'))
            page.goto(url + "/products/")
            page.locator('a[href="#/explore"]').click()
            expect(page.locator(".mk-card")).to_have_count(4)
            expect(page.locator(".mk-card img").first).to_have_attribute("src", "https://photos.example/Norte.png")
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 940})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if os.getenv("HERMES_TEST_SHOTS"):
                    page.screenshot(path=str(Path(os.environ["HERMES_TEST_SHOTS"]) / f"market-{width}.png"))
            page.locator("[data-section=shops]").click()
            expect(page.locator(".mk-stores button")).to_have_count(2)
            page.locator(".mk-stores button").first.click()
            expect(page.locator(".mk-card")).to_have_count(4)
            page.get_by_text("quitar tienda").click()
            page.locator("[name=keywords]").fill("azul")
            expect(page.locator(".mk-card")).to_have_count(1)
            page.locator(".mk-heart").click()
            expect(page.locator(".mk-heart")).to_have_attribute("aria-pressed", "true")
            page.locator(".mk-actions button").click()
            page.locator("[name=budget]").fill("5,00")
            expect(page.locator("[name=delivery]")).to_have_value("inbox")
            page.locator("dialog button[type=submit]").click()
            expect(page.locator("dialog")).to_have_count(0)
            page.get_by_text("Seguir búsqueda", exact=True).click()
            page.locator("dialog button[type=submit]").click()
            expect(page.locator("dialog")).to_have_count(0)
            page.locator("[data-section=inbox]").click()
            expect(page.locator(".mk-feed aside .mk-row")).to_have_count(2)
            page.locator("[data-section=interests]").click()
            page.locator(".mk-primary").click()
            expect(page.locator("dialog .mk-row")).to_have_count(2)
            expect(page.locator("dialog .mk-picks button")).to_have_count(3)
            page.get_by_text("Ya lo compré").first.click()
            page.locator("[name=tracking]").fill("1Z999AA10123456784")
            page.locator("dialog button.btn-primary").click()
            expect(page.locator("dialog [role=status]")).to_contain_text("Pedido registrado")
            parcels = app.state.modules["shipments"].app.state.services
            sid = parcels.store.shipments()[0]["id"]
            parcels.store.update_shipment(sid, status="in_transit", last_location="Centro logístico")
            parcels.store.add_event(sid, ts=parcels.clock(), status="in_transit", location="Centro logístico", description="En ruta")
            page.keyboard.press("Escape")
            page.locator("[data-section=orders]").click()
            expect(page.locator(".market .mk-row")).to_contain_text("Sobre edición azul")
            expect(page.locator(".mk-route li").first).to_contain_text("Centro logístico")
            page.reload()
            expect(page.locator(".mk-route li").first).to_contain_text("Centro logístico")
            expect(page.locator(".mk-picks button").first).to_be_visible()
            for width in (390, 1440):
                page.set_viewport_size({"width": width, "height": 940})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if os.getenv("HERMES_TEST_SHOTS"):
                    page.screenshot(path=str(Path(os.environ["HERMES_TEST_SHOTS"]) / f"orders-{width}.png"))
            page.locator("[data-orders=past]").click()
            expect(page.locator(".mk-route")).to_have_count(0)
            page.locator("[data-orders=active]").click()
            page.locator(".mk-picks button").first.click()
            expect(page.locator("dialog .mk-row")).to_have_count(2)
            page.keyboard.press("Escape")
            page.locator("[data-section=saved]").click()
            page.locator(".mk-actions a").click()
            expect(page.locator(".cmp-offer")).to_have_count(2)
            page.locator('a[href="#/spaces"]').click()
            for name, kind, query in [("Sobres", "catalog", "sobre"), ("Anuncios", "web", "bicicleta")]:
                page.get_by_text("+ Nueva búsqueda", exact=True).click()
                page.locator("dialog [name=name]").fill(name)
                page.locator("dialog select").select_option(kind)
                page.locator("dialog [name=query]").fill(query)
                page.locator("dialog button[type=submit]").click()
                expect(page.locator(".ss h1")).to_have_text(name)
                if kind == "catalog":
                    expect(page.locator(".ss-result")).to_have_count(2)
                else:
                    expect(page.locator(".ss-result")).to_have_count(0)
                    page.get_by_text("+ Añadir pista", exact=True).click()
                    page.locator("dialog [name=title]").fill("Bicicleta de paseo")
                    page.locator("dialog [name=url]").fill("https://bike.example/item")
                    page.locator("dialog button[type=submit]").click()
                    page.locator(".ss-star").click()
                    expect(page.locator(".ss-star")).to_have_attribute("aria-pressed", "true")
                page.locator(".ss > a").first.click()
            expect(page.locator(".ss-tile")).to_have_count(2)
            for width in (1440,390):
                page.set_viewport_size({"width":width,"height":920})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if os.getenv("HERMES_TEST_SHOTS"):
                    page.screenshot(path=str(Path(os.environ["HERMES_TEST_SHOTS"]) / f"spaces-{width}.png"))
            assert not errors
            browser.close()
        asyncio.run(check_stdio(url, tmp_path))
    finally:
        server.should_exit = True
        thread.join(timeout=30)
        sock.close()
