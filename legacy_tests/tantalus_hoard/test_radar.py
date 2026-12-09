"""The aggregator radar: parsers over saved stocktcg.net / stocktcg.es pages, and the cycle end to end with a fake fetcher
(quiet first cycle except a release that is today, chain restocks alert, scalper prices and other editions only log)."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from .conftest import FakeNotifier, _no_network, make_config, tool
from tantalus_hoard.model import IN_STOCK, OUT_OF_STOCK, PREORDER, FetchResult
from tantalus_hoard.radar import stocktcg as st
from tantalus_hoard.radar.core import Radar, local_today
from tantalus_hoard.services import Services

FIX = Path(__file__).resolve().parent / "fixtures" / "stocktcg"
# 2026-10-02 10:00 in Madrid (CEST) = 08:00 UTC: the release day of "30 Aniversario Oleada 2" in the saved calendar
RELEASE_DAY = datetime(2026, 10, 2, 8, 0, tzinfo=timezone.utc).timestamp()


def read(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


# ======================================================================================== parsers
def test_pulse_rows_are_shop_offers_with_product_keys():
    rows = st.parse_pulse(json.loads(read("net_pulse.json")))
    assert rows and all(r.source == st.SOURCE_NET and r.store and r.state in (IN_STOCK, PREORDER) for r in rows)
    etb = [r for r in rows if r.product_key == "30th-anniversary--etb"]
    assert etb and etb[0].fmt == "ETB" and "30th Celebration" in etb[0].set_name and etb[0].seen_ts


def test_product_page_lists_every_shop_with_language_price_and_preorders():
    head, rows = st.parse_product_page(read("net_product_etb.html"), "https://stocktcg.net/p/30th-anniversary--etb")
    assert head["product_key"] == "30th-anniversary--etb" and head["fmt"] == "ETB" and head["stores_in_stock"] == 12
    shops = [r for r in rows if r.kind == "listing"]
    assert len(shops) == 12 and all(r.state == IN_STOCK and r.price and r.url.startswith("http") for r in shops)
    kame = next(r for r in shops if r.store == "Kame House Cards")
    assert kame.price == 119.95 and kame.lang == "ES" and kame.store_slug == "kame-house-cards"
    variant = next(r for r in rows if r.kind == "variant")
    assert variant.state == PREORDER and variant.price == 1500.0
    amazon = next(r for r in rows if r.store_slug == "amazon")
    assert amazon.extra.get("invite") and amazon.url == "https://www.amazon.es/dp/B0H8T5GC4W"  # no affiliate tag


def test_store_page_splits_in_stock_and_recently_sold_out():
    head, rows = st.parse_store_page(read("net_store_carrefour.html"), "carrefour")
    assert head["store"] == "Carrefour" and head["in_stock"] == 13
    buy = [r for r in rows if r.state == IN_STOCK]
    out = [r for r in rows if r.state == OUT_OF_STOCK]
    assert 12 <= len(buy) <= 13 and all(r.url.startswith("https://www.carrefour.es/") for r in buy)
    mini = [r for r in out if r.product_key == "30th-anniversary--mini-tin"]
    assert {r.lang for r in mini} == {"ES", "EN"} and mini[0].price == 16.99 and "Mini Tin" == mini[0].fmt


def test_release_calendar_and_release_page():
    rels = st.parse_releases(read("net_releases.html"))
    oleada2 = next(r for r in rels if r.slug == "30-aniversario-oleada-2")
    assert oleada2.date == "2026-10-02" and oleada2.stores_total == 68 and oleada2.stores_buyable == 18 and oleada2.stores_soldout == 50
    assert oleada2.url == "https://stocktcg.net/lanzamientos/30-aniversario-oleada-2" and oleada2.offers
    page = st.parse_release_page(read("net_release_oleada2.html"), oleada2.url, today=date(2026, 10, 1))
    assert page.date == "2026-10-02" and page.title.startswith("30 Aniversario Oleada 2")
    sold = {s["slug"] for s in page.soldout}
    assert {"carrefour", "game", "alcampo", "amazon", "toys-r-us"} <= sold
    states = {r.state for r in page.offers}
    assert PREORDER in states and OUT_OF_STOCK in states
    assert all(r.release == "30-aniversario-oleada-2" and r.product_key for r in page.offers)


def test_stocktcg_es_feed_and_calendar():
    feed = st.parse_es_feed(read("es_home.html"))
    assert len(feed) > 10 and all(r.source == st.SOURCE_ES and r.store and r.url.startswith("http") for r in feed)
    assert not any("stocktcg.es/B0" in r.url for r in feed)
    rels = st.parse_es_releases(read("es_releases.html"))
    pk = [r for r in rels if r.game == "pokemon" and r.date == "2026-10-02"]
    assert pk and "Mini latas" in pk[0].products


def test_prices_and_dates():
    assert st.parse_price("1.599,00 SEK") == (1599.0, "SEK")
    assert st.parse_price("119,95 €") == (119.95, "EUR")
    assert st.parse_price("") == (None, "EUR")
    assert st.parse_spanish_date("2 de octubre", today=date(2026, 9, 30)) == "2026-10-02"
    assert st.parse_spanish_date("3 de enero", today=date(2026, 12, 20)) == "2027-01-03"
    assert local_today(RELEASE_DAY) == date(2026, 10, 2)


# ======================================================================================== the cycle
class FakeFetcher:
    """Serves the saved pages by URL; anything else (a shop page) is not reachable."""

    def __init__(self, pages: dict[str, str]):
        self.pages = dict(pages)
        self.calls: list[str] = []

    def get(self, url, **_kw):
        self.calls.append(url)
        text = self.pages.get(url)
        if text is None:
            return FetchResult(url=url, status=0, error="not in the test fixtures")
        return FetchResult(url=url, final_url=url, status=200, text=text, ok=True, content_type="text/html")

    def get_json(self, url, **kw):
        fr = self.get(url, **kw)
        return fr, (json.loads(fr.text) if fr.ok else None)


def base_pages() -> dict[str, str]:
    pages = {
        f"{st.NET}/api/pulse.json": read("net_pulse.json"),
        f"{st.NET}/lanzamientos": read("net_releases.html"),
        f"{st.NET}/lanzamientos/30-aniversario-oleada-2": read("net_release_oleada2.html"),
        f"{st.NET}/tiendas/carrefour": read("net_store_carrefour.html"),
        f"{st.NET}/tiendas/game": read("net_store_game.html"),
        f"{st.NET}/p/30th-anniversary--etb": read("net_product_etb.html"),
        f"{st.ES}/": read("es_home.html"),
        f"{st.ES}/lanzamientos": read("es_releases.html"),
    }
    return pages


@pytest.fixture
def radar_svc(tmp_path):
    clock = {"now": RELEASE_DAY}
    s = Services(make_config(tmp_path), link=None, clock_fn=lambda: clock["now"], sleep_fn=lambda _s: None,
                 http_transport=_no_network(), notifier=FakeNotifier(), install_presets=False)
    s.clock_box = clock
    s.radar.fetcher = FakeFetcher(base_pages())
    w = s.store.create_watcher(name="Pokémon 30 aniversario", mode="availability", interval_min=20, config={
        "product": {"terms": ["pokemon", "30", "aniversario"], "must": ["pokemon"], "exclude": ["funda"]},
        "policies": {"seller": "retail_only", "scalper_multiplier": 1.3},
        "radar": {"enabled": True, "chains": ["game", "carrefour", "el-corte-ingles", "alcampo", "amazon", "toys-r-us"],
                  "languages": ["ES", "EN"]}})
    s.watcher = w
    yield s
    s.stop()


def events(svc, type_=None):
    rows = svc.store.events(limit=500)
    return [e for e in rows if type_ is None or e["type"] == type_]


def test_first_cycle_is_quiet_but_announces_todays_release_with_where(radar_svc):
    svc = radar_svc
    result = svc.radar.run()
    summary = result["watchers"][0]
    assert summary["baseline"] and summary["matched"] > 20 and summary["releases"] >= 3
    rel = events(svc, "RELEASE")
    assert len(rel) == 1 and rel[0]["status"] == "confirmed" and rel[0]["severity"] == "high"
    text = rel[0]["summary"]
    assert text.startswith("Hoy (vie 2 oct) sale «30 Aniversario Oleada 2")
    assert "Carrefour agotado" in text and "GAME agotado" in text and "Preventa o stock:" in text
    assert not [e for e in events(svc) if e["type"] in ("RESTOCK", "PREORDER_OPEN")]
    assert svc.notifier.sent and svc.notifier.sent[-1][0]["type"] == "RELEASE"
    # the dashboard and the tools see the release and the chains
    dash = svc.dashboard()
    today = [r for r in dash["releases"] if r["days"] == 0]
    assert today and today[0]["data"]["where"]["chains"]
    chains = {c["slug"]: c for c in dash["chains"]}
    assert "carrefour" in chains and chains["carrefour"]["soldout"]
    listed = tool(svc, "releases_list")
    assert any(r["date"] == "2026-10-02" and r["where"]["shops"] for r in listed["releases"])
    # a second cycle the same day does not repeat the release alert
    svc.clock_box["now"] += 600
    svc.radar.run()
    assert len(events(svc, "RELEASE")) == 1


def test_chain_restock_alerts_and_scalper_shop_only_logs(radar_svc):
    svc = radar_svc
    svc.radar.run()
    # Carrefour now has the 30th anniversary mini tin in stock (it was in "recently sold out")
    page = read("net_store_carrefour.html")
    row = ('<tr><td><div class="st-prod"><span><a href="/p/30th-anniversary--mini-tin">Pokémon 30Th Aniversario Mini Latas, +6 Años</a>'
           '<span class="st-lang">ES</span></span></div></td><td class="st-fmt"><span class="badge">30th Celebration / Celebración 30 Aniversario · '
           'Mini Tin</span></td><td><span class="price">16,99 €</span></td><td class="st-act"><a class="st-go" '
           'href="https://www.carrefour.es/pokemon-30th-aniversario-mini-latas/R-123/p" data-store="carrefour">Comprar</a></td></tr>')
    page = page.replace("<tbody>", "<tbody>" + row, 1)
    svc.radar.fetcher.pages[f"{st.NET}/tiendas/carrefour"] = page
    # and a small shop lists the ETB at three times the chain price
    product = read("net_product_etb.html")
    shop = ('<tr><td><a class="pp-store" href="/tiendas/reventa-shop">Reventa Shop</a></td><td data-l="Producto">ETB 30 Aniversario Español'
            '<span class="pp-lang">ES</span></td><td data-l="Precio"><span class="price">189,00 €</span></td><td class="pp-ppp"></td>'
            '<td class="pp-act"><a class="btn-buy pp-go" href="https://reventa.example/etb30">Comprar</a></td></tr>')
    product = product.replace('<tbody>', '<tbody>' + shop, 1)
    svc.radar.fetcher.pages[f"{st.NET}/p/30th-anniversary--etb"] = product
    svc.db.execute("UPDATE radar_pages SET last_fetch_ts = 0")  # every page is due again
    svc.clock_box["now"] += 600
    svc.radar.run()
    restocks = events(svc, "RESTOCK")
    carrefour = [e for e in restocks if e["data"].get("store_slug") == "carrefour"]
    assert len(carrefour) == 1 and carrefour[0]["status"] == "confirmed" and carrefour[0]["severity"] == "high"
    assert carrefour[0]["url"].startswith("https://www.carrefour.es/") and "Carrefour: en stock" in carrefour[0]["summary"]
    assert "según stocktcg.net" in carrefour[0]["summary"]
    resale = [e for e in restocks if e["data"].get("store_slug") == "reventa-shop"]
    if resale:  # only when a chain price is known for the ETB; then it must stay silent
        assert resale[0]["status"] == "logged"
    offers = tool(svc, "radar_offers", store="carrefour", buyable=True)
    assert any("Mini Latas" in o["title"] for o in offers["offers"])


def test_radar_setup_tool_and_scheduler_registration(radar_svc):
    svc = radar_svc
    w = svc.store.create_watcher(name="Otro", mode="availability", config={"product": {"terms": ["one", "piece"]}})
    out = tool(svc, "radar_setup", watcher_id=w["id"], enabled=True, chains=["GAME", "Carrefour"], languages=["es"])
    assert out["radar"]["enabled"] and out["radar"]["chains"] == ["game", "carrefour"] and out["radar"]["languages"] == ["ES"]
    assert "radar" in svc.scheduler.extra
    assert svc.radar.due(svc.clock()) is True
    status = tool(svc, "radar_status")
    assert {x["name"] for x in status["radar"]["watchers"]} >= {"Otro", "Pokémon 30 aniversario"}


def test_a_page_read_for_the_first_time_after_the_baseline_stays_quiet(radar_svc):
    svc = radar_svc
    svc.radar.fetcher.pages.pop(f"{st.NET}/p/30th-anniversary--etb")
    svc.radar.run()                                   # baseline without the ETB product page
    svc.radar.fetcher.pages[f"{st.NET}/p/30th-anniversary--etb"] = read("net_product_etb.html")
    svc.db.execute("UPDATE radar_pages SET last_fetch_ts = 0")
    svc.clock_box["now"] += 600
    svc.radar.run()                                   # the product page is new: its 12 shops were already there
    assert svc.radar.offers(product_key="30th-anniversary--etb", buyable=True)
    assert not [e for e in events(svc) if e["type"] in ("RESTOCK", "PREORDER_OPEN") and e["data"].get("product_key") == "30th-anniversary--etb"]


def test_pages_that_disagree_do_not_make_an_offer_flap(radar_svc):
    """The release page calls the Amazon invitation "sold out", the product page lists it: rotating which page is read
    must not raise PREORDER_OPEN again and again."""
    svc = radar_svc
    svc.radar.run()                                   # baseline: release page + ETB product page (Amazon invite)
    amazon = [o for o in svc.radar.offers(store="amazon") if o["product_key"] == "30th-anniversary--etb" and o["extra"].get("invite")]
    assert amazon and amazon[0]["state"] == PREORDER
    product = f"{st.NET}/p/30th-anniversary--etb"
    page = svc.radar.fetcher.pages.pop(product)
    for _ in range(2):                                # exceed the six-hour view TTL, not just the cooldown
        svc.clock_box["now"] += 7 * 3600
        svc.radar.run()
    svc.radar.fetcher.pages[product] = page
    svc.db.execute("UPDATE radar_pages SET last_fetch_ts = 0")
    svc.clock_box["now"] += 600
    svc.radar.run()
    assert not [e for e in events(svc) if e["type"] == "PREORDER_OPEN" and e["data"].get("store_slug") == "amazon"]


def test_current_amazon_reservations_keep_history(radar_svc):
    svc = radar_svc
    for ts in (1, 2):
        svc.store.add_event({"watcher_id": svc.watcher["id"], "type": "PREORDER_OPEN", "status": "confirmed",
                             "url": "https://www.amazon.es/dp/B012345678", "detected_at": ts,
                             "data": {"aggregator": True, "store_slug": "amazon"}})
    assert len(svc.store.events(current_offers_only=True)) == 1
    assert len(svc.store.events()) == 2
    for ts in (1, 2):
        svc.store.add_event({"watcher_id": svc.watcher["id"], "type": "PREORDER_OPEN", "status": "confirmed",
                             "url": "https://other.example/item", "detected_at": ts, "data": {}})
    assert len(svc.store.events(current_offers_only=True)) == 3
    current = [e for e in svc.store.events(current_offers_only=True) if e["data"].get("store_slug") == "amazon"][0]
    svc.store.update_event(current["id"], status="dismissed")
    assert len(svc.store.events(current_offers_only=True, statuses=["confirmed"])) == 2
    assert len(svc.store.events()) == 4


def test_retailer_photo_repairs_existing_cards_without_alerts(radar_svc):
    svc = radar_svc
    o = st.RadarOffer(source=st.SOURCE_NET, store="Shop", store_slug="shop", title="Tin", fmt="Tin",
                      url="https://shop.example/products/mini-latas", image="https://img.example/large.jpg", state=IN_STOCK)
    svc.radar._upsert(svc.watcher, o, {"chains": []}, baseline=True, now=svc.clock_box["now"])
    e = svc.store.add_event({"watcher_id": svc.watcher["id"], "type": "RESTOCK", "url": o.url,
                             "data": {"aggregator": True, "image": o.image, "fmt": "Tin"}})
    svc.radar.fetcher.pages[o.url] = '<script type="application/ld+json">' + json.dumps({
        "@context": "https://schema.org", "@type": "Product", "name": "Mini latas", "url": o.url,
        "image": "https://img.example/mini.jpg", "offers": {"@type": "Offer", "price": "21.95", "priceCurrency": "EUR"}}) + '</script>'
    from tantalus_hoard.agent_tools import RadarRunArgs, run_radar_run
    run_radar_run(svc, RadarRunArgs(watcher_id=svc.watcher["id"], refresh_urls=[o.url]))
    assert svc.store.event(e["id"])["data"]["image"] == "https://img.example/mini.jpg"
    row = svc.radar.offers()[0]
    assert row["image"] == "https://img.example/mini.jpg" and row["fmt"] == "Mini Tin"
    assert len(events(svc)) == 1 and not svc.notifier.sent
    from tantalus_hoard.agent_tools import RetailerDetailsArgs
    run_radar_run(svc, RadarRunArgs(watcher_id=svc.watcher["id"], retailer_details=[RetailerDetailsArgs(
        url=o.url, image="https://img.example/verified.jpg", fmt="Mini Tin")]))
    o.image = "https://img.example/wrong-again.jpg"
    svc.radar._retailer_images(svc.watcher, [o], svc.clock_box["now"] + 90000)
    assert o.image == "https://img.example/verified.jpg"
    assert svc.store.event(e["id"])["data"]["image"] == o.image
    assert len(events(svc)) == 1 and not svc.notifier.sent


def _toy_planet_restock(svc, now, url="https://www.toyplanet.com/products/figure-collection-v1"):
    """A shop offer the radar saw in stock, and the confirmed alert it raised (already sent on the channels)."""
    o = st.RadarOffer(source=st.SOURCE_NET, store="Toy Planet", store_slug="toy-planet", title="Figure Collection V1",
                      url=url, state=IN_STOCK, price=49.99, extra={"_page": f"{st.NET}/tiendas/toy-planet"})
    svc.radar._upsert(svc.watcher, o, {"chains": ["toy-planet"]}, baseline=True, now=now)
    ev = svc.store.add_event({"watcher_id": svc.watcher["id"], "type": "RESTOCK", "status": "confirmed", "url": url,
                              "title": "Toy Planet · Figure Collection V1", "new_state": IN_STOCK, "price": 49.99, "detected_at": now,
                              "data": {"aggregator": True, "store_slug": "toy-planet", "retailer": "Toy Planet"}})
    svc.store.update_event(ev["id"], notified=True)
    return o, ev


def test_an_aggregator_alert_that_sells_out_leaves_the_panel_and_says_so(radar_svc):
    svc = radar_svc
    now = svc.clock_box["now"]
    o, ev = _toy_planet_restock(svc, now)
    assert [e["id"] for e in svc.store.events(current_offers_only=True)] == [ev["id"]]
    # 50 minutes later the shop's page on the aggregator no longer lists it in stock
    later = now + 50 * 60
    svc.radar._mark_gone(svc.watcher, {"toy-planet": set()}, later)
    assert svc.radar.offers()[0]["state"] == OUT_OF_STOCK
    # the panel drops the stale "en stock" even before the radar marks the alert as ended
    assert not svc.store.events(current_offers_only=True)
    svc.notifier.sent.clear()
    assert svc.radar._end_alerts(svc.watcher, later) == 1
    ended = svc.store.event(ev["id"])
    assert ended["data"]["expired_at"] == later and ended["data"]["expired_state"] == OUT_OF_STOCK
    assert ended["status"] == "confirmed"                       # History keeps it
    follow = [e for e in svc.store.events(limit=50) if e["data"].get("ends_event") == ev["id"]]
    assert len(follow) == 1 and follow[0]["type"] == "SOLD_OUT" and follow[0]["status"] == "confirmed"
    assert follow[0]["summary"].startswith("Se acabó: Toy Planet · Figure Collection V1 — agotado (el aviso duró 50 min)")
    assert svc.notifier.sent and svc.notifier.sent[-1][0]["type"] == "SOLD_OUT"
    assert not svc.store.events(current_offers_only=True)        # the follow-up goes to the channels, not the panel
    # idempotent: a second cycle ends nothing and sends nothing
    sent = len(svc.notifier.sent)
    assert svc.radar._end_alerts(svc.watcher, later + 600) == 0 and len(svc.notifier.sent) == sent


def test_old_aggregator_alerts_end_quietly_and_a_link_buyable_elsewhere_keeps_its_alert(radar_svc):
    svc = radar_svc
    now = svc.clock_box["now"]
    _o, ev = _toy_planet_restock(svc, now)
    svc.radar._mark_gone(svc.watcher, {"toy-planet": set()}, now + 3600)
    svc.notifier.sent.clear()
    svc.radar._end_alerts(svc.watcher, now + 20 * 3600)        # radar was off: the sell-out is old news
    assert svc.store.event(ev["id"])["data"]["expired_at"] == now + 3600 and not svc.notifier.sent
    # a link another aggregator page still sees buyable is not over
    _o2, ev2 = _toy_planet_restock(svc, now + 21 * 3600, url="https://www.toyplanet.com/products/display-collection")
    other = st.RadarOffer(source=st.SOURCE_ES, store="Toy Planet", store_slug="toy-planet", title="Display Collection ES",
                          url=ev2["url"], state=IN_STOCK, extra={"_page": f"{st.NET}/p/display"})
    svc.radar._upsert(svc.watcher, other, {"chains": ["toy-planet"]}, baseline=True, now=now + 21 * 3600)
    svc.radar._mark_gone(svc.watcher, {"toy-planet": set()}, now + 22 * 3600)
    assert svc.radar._end_alerts(svc.watcher, now + 22 * 3600) == 0
    assert ev2["id"] in [e["id"] for e in svc.store.events(current_offers_only=True)]


def test_an_old_feed_card_does_not_outrank_a_fresh_sold_out_view(radar_svc):
    svc = radar_svc
    now = svc.clock_box["now"]
    url = "https://www.toyplanet.com/products/binder"
    shop = st.RadarOffer(source=st.SOURCE_NET, store="Toy Planet", store_slug="toy-planet", title="Binder", url=url,
                         state=OUT_OF_STOCK, extra={"_page": f"{st.NET}/tiendas/toy-planet"})
    svc.radar._upsert(svc.watcher, shop, {"chains": []}, baseline=True, now=now)
    card = st.RadarOffer(source=st.SOURCE_ES, store="Toy Planet", store_slug="toy-planet", title="Binder", url=url,
                         state=IN_STOCK, seen_ts=now - 15 * 3600, extra={"_page": f"{st.ES}/"})
    card_key_row = svc.radar._upsert(svc.watcher, card, {"chains": []}, baseline=False, now=now)
    assert card_key_row == 0
    rows = {r["source"]: r for r in svc.radar.offers()}
    assert rows[st.SOURCE_ES]["state"] != IN_STOCK


def test_an_offer_nobody_vouches_for_lapses_quietly_and_resumes_without_a_new_alert(radar_svc):
    svc = radar_svc
    now = svc.clock_box["now"]
    url = "https://www.elcorteingles.es/30th-booster-bundle"
    card = st.RadarOffer(source=st.SOURCE_NET, store="El Corte Inglés", store_slug="el-corte-ingles", title="Booster Bundle", url=url,
                         state=IN_STOCK, seen_ts=now, extra={"_page": f"{st.NET}/api/pulse.json"})
    svc.radar._upsert(svc.watcher, card, {"chains": []}, baseline=True, now=now)
    ev = svc.store.add_event({"watcher_id": svc.watcher["id"], "type": "RESTOCK", "status": "confirmed", "url": url, "title": "ECI",
                              "detected_at": now, "data": {"aggregator": True}})
    svc.store.update_event(ev["id"], notified=True)
    assert svc.radar._lapse(svc.watcher, now + 30 * 60) == 0          # the feed's word still counts
    assert svc.radar._lapse(svc.watcher, now + 3 * 3600) == 1
    svc.notifier.sent.clear()
    assert svc.radar._end_alerts(svc.watcher, now + 3 * 3600) == 1
    assert svc.store.event(ev["id"])["data"]["expired_state"] == "UNKNOWN" and not svc.notifier.sent
    assert not svc.store.events(current_offers_only=True)
    # a page lists it again the same day: no new restock alert, the old one is live again
    page = st.RadarOffer(source=st.SOURCE_NET, store="El Corte Inglés", store_slug="el-corte-ingles", title="Booster Bundle", url=url,
                         state=IN_STOCK, extra={"_page": f"{st.NET}/tiendas/el-corte-ingles"})
    assert svc.radar._upsert(svc.watcher, page, {"chains": ["el-corte-ingles"]}, baseline=False, now=now + 4 * 3600) == 0
    assert [e["id"] for e in svc.store.events(current_offers_only=True)] == [ev["id"]]


def test_the_shops_own_page_ends_an_aggregator_alert_for_the_same_link(radar_svc):
    svc = radar_svc
    now = svc.clock_box["now"]
    url = "https://www.game.es/pack-de-cartas-album-pokemon-30-aniversario-castellano/266943"
    ev = svc.store.add_event({"watcher_id": svc.watcher["id"], "type": "RESTOCK", "status": "confirmed", "url": url, "title": "GAME",
                              "detected_at": now, "data": {"aggregator": True}})
    t = svc.store.create_target(svc.watcher["id"], url, label="Pack", retailer="GAME")
    svc.store.update_target(t["id"], last_state="IN_STOCK", last_check_ts=now + 60)
    assert [e["id"] for e in svc.store.events(current_offers_only=True)] == [ev["id"]]
    svc.store.update_target(t["id"], last_state="OUT_OF_STOCK", last_check_ts=now + 120)
    assert not svc.store.events(current_offers_only=True)
    assert [e["id"] for e in svc.store.live_alerts(target_id=t["id"], watcher_id=svc.watcher["id"], url=url)] == [ev["id"]]


def test_a_restock_right_after_the_sell_out_alerts_again(radar_svc):
    svc = radar_svc
    now = svc.clock_box["now"]
    cfg = {"chains": ["toy-planet"], "languages": ["ES", "EN"]}
    page = f"{st.NET}/tiendas/toy-planet"
    url = "https://www.toyplanet.com/products/figure-collection-v1"

    def listed(state, at):
        o = st.RadarOffer(source=st.SOURCE_NET, store="Toy Planet", store_slug="toy-planet", title="Pokémon 30 aniversario Figure Collection",
                          url=url, state=state, price=49.99, extra={"_page": page})
        return svc.radar._upsert(svc.watcher, o, cfg, baseline=False, now=at)

    listed(OUT_OF_STOCK, now)
    assert listed(IN_STOCK, now + 600) == 1                       # restock: alert
    svc.radar._mark_gone(svc.watcher, {"toy-planet": set()}, now + 1200)
    svc.radar._end_alerts(svc.watcher, now + 1200)                # sold out: the alert ends
    svc.notifier.sent.clear()
    assert listed(IN_STOCK, now + 1800) == 1                      # back 10 minutes later: alert again, not swallowed
    assert [s[0]["type"] for s in svc.notifier.sent] == ["RESTOCK"]
    assert len([e for e in svc.store.events(current_offers_only=True) if e["type"] == "RESTOCK"]) == 1


def test_affiliate_redirects_become_the_shop_page():
    from tantalus_hoard.radar.stocktcg import _strip_affiliate
    wrapped = ("https://www.awin1.com/cread.php?awinmid=13075&awinaffid=2927937&clickref=x&ued="
               "https%3A%2F%2Fwww.elcorteingles.es%2Fjuguetes%2FA203815789-caja-de-entrenador-elite%2F")
    assert _strip_affiliate(wrapped) == "https://www.elcorteingles.es/juguetes/A203815789-caja-de-entrenador-elite/"
    assert _strip_affiliate("https://www.amazon.es/x/dp/B0ABCDEFGH?tag=aff-21") == "https://www.amazon.es/dp/B0ABCDEFGH"
    assert _strip_affiliate("https://shop.example/p/1") == "https://shop.example/p/1"


def test_unwrapped_offers_keep_their_identity():
    from tantalus_hoard.radar.stocktcg import RadarOffer, _link
    wrapped = "https://www.awin1.com/cread.php?awinmid=1&ued=https%3A%2F%2Fwww.elcorteingles.es%2Fjuguetes%2FA1234567-x%2F"
    offer = RadarOffer(source="stocktcg.net", store="El Corte Inglés", store_slug="el-corte-ingles", title="x", **_link(wrapped))
    assert offer.url == "https://www.elcorteingles.es/juguetes/A1234567-x/" and offer.key == "el-corte-ingles|" + wrapped
    plain = RadarOffer(source="stocktcg.net", store="Shop", store_slug="shop", title="x", **_link("https://shop.example/p/1"))
    assert plain.key == "shop|https://shop.example/p/1"


MAFIA_PAGE = """<html><body><h1>Carrefour</h1><ul>
<li><article><a aria-hidden="true" href="/es/producto/coleccion-premium-ditto-cm895574"><img alt=""></a>
 <div><h3><a href="/es/producto/coleccion-premium-ditto-cm895574">Pokémon Caja 30Th Aniversario Colección Premium Dito, +6 Años</a></h3>
 <p>Caja de colección, Celebraciones 30 Aniversario</p>
 <span class="inline-flex h-7">En stock</span><span class="inline-flex h-7">ES</span><span class="inline-flex h-7">Buena oferta</span>
 <p><span><a href="/es/tiendas/carrefour">Carrefour</a>, visto hace 8 min</span></p></div>
 <div><p class="font-display text-h3">57,99 €</p><a href="https://www.carrefour.es/pokemon-caja-premium-dito/VC4A-1/p">Ir a la tienda</a></div></article></li>
<li><article><div><h3>Pokémon 30Th Aniversario Mini Latas, +6 Años (Unboxing)</h3><p>Lata, Celebraciones 30 Aniversario</p>
 <span class="inline-flex h-7">Agotado</span><p><span>Carrefour, visto hace 2 h</span></p></div>
 <div><p class="font-display text-h3">16,99 €</p><a href="https://www.carrefour.es/mini-latas/VC4A-2/p">Ir a la tienda</a></div></article></li>
</ul></body></html>"""


def test_second_aggregator_shop_page():
    from tantalus_hoard.radar import mafia as mf
    offers, all_buyable = mf.parse_store_page(MAFIA_PAGE, "carrefour", now=10_000.0)
    assert [o.state for o in offers] == ["IN_STOCK", "OUT_OF_STOCK"] and not all_buyable
    ditto, tin = offers
    assert ditto.source == "lamafiadelsobre.com" and ditto.store == "Carrefour" and ditto.store_slug == "carrefour"
    assert ditto.title.startswith("Pokémon Caja 30Th Aniversario Colección Premium Dito") and ditto.price == 57.99 and ditto.lang == "ES"
    assert ditto.fmt == "Caja de colección" and ditto.set_name == "Celebraciones 30 Aniversario"
    assert ditto.url == "https://www.carrefour.es/pokemon-caja-premium-dito/VC4A-1/p" and ditto.seen_ts == 10_000.0 - 480
    assert tin.title.startswith("Pokémon 30Th Aniversario Mini Latas") and tin.lang == "" and tin.seen_ts == 10_000.0 - 7200
    assert mf.store_url("fnac") == "https://lamafiadelsobre.com/es/tiendas/fnac" and mf.store_url("fnac", 2).endswith("?pagina=2")
    only_stock, more = mf.parse_store_page(MAFIA_PAGE.split("<li><article><div>")[0] + "</ul></body></html>", "carrefour")
    assert len(only_stock) == 1 and more
