from legacy_tests.tantalus_hoard.conftest import no_family_hub, tool
from legacy_tests.tantalus_hoard.test_radar import radar_svc, events
from tantalus_hoard.model import IN_STOCK, OUT_OF_STOCK, PREORDER, SearchHit
from tantalus_hoard.radar.stocktcg import RadarOffer, shop_url

URL = "https://www.hipercor.es/juguetes/A123-sobre/"
ALT = URL + "?parentCategoryId=11.2&color=Sin+especificar"
PAGE = "https://shop.example/list"


def see(svc, url, now, baseline=False, **kw):
    offer = RadarOffer("shop", "Hipercor", "hipercor", "Sobre edición azul", url=url, price=5.99,
                       state=IN_STOCK, lang="ES", extra={"_page": PAGE}, **kw)
    result = svc.radar._upsert(svc.watcher, offer, {"chains": ["hipercor"]}, baseline=baseline, now=now)
    svc.radar._mark_gone(svc.watcher, {"url:" + PAGE: {offer.key}}, now)
    svc.radar._end_alerts(svc.watcher, now)
    return result


def test_alternating_links_outage_and_real_restock(radar_svc):
    svc = radar_svc
    now = svc.clock()
    for i in range(80):
        svc.clock_box["now"] = now + i * 300
        see(svc, ALT if i % 2 else URL, svc.clock())
    assert len(events(svc, "RESTOCK")) == 1
    assert not events(svc, "SOLD_OUT")
    svc.clock_box["now"] += 300
    svc.radar._mark_gone(svc.watcher, {"url:" + PAGE: set()}, svc.clock())
    svc.radar._end_alerts(svc.watcher, svc.clock())
    assert len(events(svc, "SOLD_OUT")) == 1
    svc.clock_box["now"] += 300
    assert see(svc, URL, svc.clock()) == 1
    svc.clock_box["now"] += 3 * 86400
    assert svc.radar._lapse(svc.watcher, svc.clock()) == 1
    svc.radar._end_alerts(svc.watcher, svc.clock())
    assert see(svc, ALT, svc.clock()) == 0
    assert len(events(svc, "RESTOCK")) == 2


def test_existing_duplicates_and_live_alert(radar_svc, monkeypatch):
    svc = radar_svc
    with monkeypatch.context() as m:
        m.setattr("tantalus_hoard.radar.stocktcg.shop_url", lambda url: url)
        see(svc, URL, svc.clock(), baseline=True)
        see(svc, ALT, svc.clock() + 300)
    assert len(svc.db.query("SELECT * FROM radar_offers")) == 2
    for _ in range(2):
        svc.radar._merge_category_links()
    row, = svc.db.query("SELECT * FROM radar_offers")
    assert row["url"] == URL and row["state"] == IN_STOCK and row["first_seen_ts"] == svc.clock()
    assert svc.store.live_alerts()[0]["url"] == URL
    assert see(svc, URL, svc.clock() + 600) == 0
    assert len(svc.store.live_alerts()) == 1


def test_keep_variant_and_seller():
    assert shop_url(ALT) == URL
    assert shop_url(URL + "?parentCategoryId=1&color=azul&seller=b") == URL + "?color=azul&seller=b"
    assert shop_url(ALT.replace("hipercor.es", "other.es")) != URL.replace("hipercor.es", "other.es")


def test_rotating_search_results_do_not_rearm_alerts(radar_svc):
    from legacy_tests.tantalus_hoard.test_radar_direct import again, amz_card, setup
    svc = radar_svc
    base = amz_card("B000000001", "Pokémon 30 Aniversario Mini Lata", "14,99 €", "Añadir")
    title = "Pokémon 30 Aniversario Caja de Entrenador Élite"
    item = amz_card("B000000002", title, "59,99 €", "Añadir")
    setup(svc, "", base)
    svc.radar.run()
    again(svc, amz_html=base + item)
    again(svc, amz_html=base)
    again(svc, amz_html=base + amz_card("B000000002", title, "", "Ver opciones"))
    again(svc, amz_html=base + item, step=7200)
    assert len(events(svc, "RESTOCK")) == 1
    again(svc, amz_html=base + amz_card("B000000002", title, "", "Actualmente no disponible"))
    assert len(events(svc, "SOLD_OUT")) == 1
    again(svc, amz_html=base + item)
    assert len(events(svc, "RESTOCK")) == 2


def test_unknown_polls_do_not_confirm_stock_or_price(radar_svc):
    svc = radar_svc
    start = svc.clock()
    def read(state, price):
        offer = RadarOffer("amazon.es", "Amazon", "amazon", "Blue", "https://www.amazon.es/dp/B000000001",
                           state=state, price=price, extra={"first_hand": True, "_page": PAGE})
        svc.radar._upsert(svc.watcher, offer, {"chains": ["amazon"]}, baseline=False, now=svc.clock())
        svc.radar._lapse(svc.watcher, svc.clock())
        svc.radar._end_alerts(svc.watcher, svc.clock())
        return tool(svc, "offer_compare")
    assert read(IN_STOCK, 5.99)["available"] == 1
    for i in range(9):
        svc.clock_box["now"] += 4 * 3600
        result = read("UNKNOWN", None)
    assert result["available"] == 0 and result["cheapest_match"] is None
    assert result["offers"][0]["state"] == "UNKNOWN" and result["offers"][0]["last_stock"] == start
    assert read(IN_STOCK, None)["available"] == 0
    assert read(IN_STOCK, 5.99)["available"] == 1
    assert len(events(svc, "RESTOCK")) == 1


def test_failed_target_is_not_a_recommendation(radar_svc):
    svc = radar_svc
    target(svc, "shop.es", 5)
    row = svc.store.targets()[0]
    svc.store.update_target(row["id"], status="error", last_error="timeout")
    assert tool(svc, "offer_compare")["cheapest_match"] is None


def test_stale_feed_neither_opens_stock_nor_overrides_a_current_price(radar_svc):
    svc = radar_svc
    old = svc.clock() - 36 * 3600
    card = RadarOffer("stocktcg.net", "Hipercor", "hipercor", "Sobre", ALT, IN_STOCK, price=1,
                      seen_ts=old, extra={"_page": "https://stocktcg.net/api/pulse.json"})
    def replay():
        assert svc.radar._upsert(svc.watcher, card, {"chains": ["hipercor"]}, baseline=False, now=svc.clock()) == 0
        svc.radar._lapse(svc.watcher, svc.clock())
        return tool(svc, "offer_compare")
    data = replay()
    assert data["available"] == 0 and data["offers"][0]["state"] == "UNKNOWN"
    assert data["offers"][0]["checked"] == old and data["offers"][0]["stale"]
    see(svc, URL, svc.clock(), baseline=True)
    assert replay()["cheapest_match"]["price"] == 5.99


def test_catalog_discovery_when_search_is_blocked(radar_svc, monkeypatch):
    from legacy_tests.tantalus_hoard.test_radar import FakeFetcher
    svc = radar_svc
    see(svc, URL, svc.clock(), baseline=True, product_key="azure--pack")
    monkeypatch.setattr(svc.websearch, "search", lambda *_: ([], {"ddg": "blocked"}))
    monkeypatch.setattr(svc, "fetcher", FakeFetcher({"https://stocktcg.net/p/azure--pack": """
        <table class="pp-offers"><tbody><tr><td><a class="pp-store">Centro</a></td><td>Sobre azul</td>
        <td><a class="btn-buy" href="https://new.example/azure">Comprar</a></td></tr></tbody></table>
    """}))
    data = tool(svc, "offer_discover", query="sobre azul")
    assert data["leads"][0]["host"] == "new.example"
    assert data["errors"]["ddg"] == "blocked"
    assert tool(svc, "offer_compare")["total"] == 1


def target(svc, slug, price, state=IN_STOCK, currency="EUR", age=0, title="Sobre edición azul", **fields):
    row = svc.store.create_target(svc.watcher["id"], "https://" + slug + "/product", label=title, **fields)
    svc.store.update_target(row["id"], last_price=price, last_state=state, last_currency=currency,
                            last_check_ts=svc.clock() - age)


def test_price_comparison_currency_caps_and_reference(radar_svc):
    svc = radar_svc
    target(svc, "shop.es", 5.5)
    target(svc, "other.es", 5.51)
    target(svc, "out.es", 1, OUT_OF_STOCK)
    target(svc, "reserve.es", 2, PREORDER)
    target(svc, "stale.es", 3, age=90000)
    target(svc, "foreign.es", 4, currency="GBP")
    target(svc, "managermodf.shop", 0.1)
    base = dict(query="edicion azul", quoted_price=6, group_by="product_id", limit=1)
    data = tool(svc, "offer_compare", **base)
    assert data["total"] == 6 and data["available"] == 2 and data["offers"][0]["group_size"] == 6
    assert data["cheapest_match"]["price"] == 5.5 and data["quote"]["vs_best"] == 0.5
    assert data["quote"]["vs_pvp"] is None
    pid = data["offers"][0]["product_id"]
    caps = dict(max_over_pct=10, max_over_amount=0.5, state="IN_STOCK", site="unknown")
    assert tool(svc, "offer_compare", **caps)["total"] == 0
    tool(svc, "offer_reference_set", product_id=pid, pvp=5)
    data = tool(svc, "offer_compare", **caps, **base)
    assert data["total"] == 1 and data["offers"][0]["gap_pct"] == 10
    assert data["quote"]["vs_pvp_pct"] == 20
    assert tool(svc, "offer_compare", currency="GBP", max_over_pct=100)["total"] == 0
    tool(svc, "offer_reference_set", product_id=pid, pvp=None)
    assert tool(svc, "offer_compare", **caps)["total"] == 0
    assert tool(svc, "offer_compare", pvp=5, **caps)["total"] == 1


def test_mixed_products_and_discovery(radar_svc, monkeypatch):
    svc = radar_svc
    see(svc, ALT, svc.clock(), baseline=True)
    target(svc, "shop.es", 4, title="Sobre edición verde", msrp=5)
    data = tool(svc, "offer_compare", query="sobre", quoted_price=5)
    assert data["products"] == 2 and data["quote"]["vs_best"] is None
    assert data["cheapest_match"]["gap_pct"] == -20
    assert tool(svc, "offer_compare", store="hiper", site="retailer")["total"] == 1
    monkeypatch.setattr(svc.websearch, "search", lambda *_: ([SearchHit(url) for url in (
        URL, ALT, "javascript:alert(1)", "https://managermodf.shop/x", "https://new.example/1",
        "https://new.example/1", "https://shop.es/2")], {}))
    data = tool(svc, "offer_discover", query="sobre")
    assert [(r["host"], r["new_site"]) for r in data["leads"]] == [("new.example", True), ("shop.es", False)]
