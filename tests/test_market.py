import pytest

from legacy_tests.tantalus_hoard.conftest import no_family_hub, tool
from legacy_tests.tantalus_hoard.test_radar import radar_svc
from tantalus_hoard.errors import TantalusError
from tantalus_hoard.model import IN_STOCK, OUT_OF_STOCK, PREORDER, SearchHit
from tantalus_hoard.radar.stocktcg import RadarOffer


def offer(svc, slug, price, name="Caja Ámbar", key="amber", lang="ES", state=IN_STOCK, currency="EUR", kind="listing",
          image="https://images.example/item.png"):
    o = RadarOffer("catalog", slug.upper(), slug, name, url=f"https://{slug}.example/{key}/{lang}", price=price,
                   image=image, product_key=key, fmt="Caja", lang=lang, state=state,
                   currency=currency, kind=kind)
    svc.radar._upsert(svc.watcher, o, {"chains": []}, baseline=True, now=svc.clock())


def test_catalog_keeps_distinct_editions_and_excludes_non_buyable(radar_svc):
    svc = radar_svc
    offer(svc, "east", 25)
    offer(svc, "west", 18)
    offer(svc, "uk", 12, lang="EN")
    offer(svc, "reserve", 5, state=PREORDER)
    offer(svc, "empty", 1, state=OUT_OF_STOCK)
    offer(svc, "dollar", 0.1, currency="USD")
    offer(svc, "bundle", 36, kind="variant", name="Caja Ámbar doble")
    data = tool(svc, "market_explore", query="ambar")
    assert data["total"] == 3
    item = data["items"][0]
    assert (item["price"], item["next_price"], item["shops"], item["advantage"]) == (18, 25, 2, 7)
    assert item["image"].startswith("https://")
    detail = tool(svc, "market_explore", product_id=item["product_id"])["items"][0]
    assert [r["store"] for r in detail["offers"]] == ["WEST", "EAST"]
    assert tool(svc, "market_explore", section="deals")["total"] == 1
    assert tool(svc, "market_explore", lang="ES", max_price=17)["total"] == 0
    assert tool(svc, "market_explore", store="east")["items"][0]["price"] == 25


def test_save_budget_crossing_and_personal_low(radar_svc):
    svc = radar_svc
    offer(svc, "a", 16)
    pid = tool(svc, "market_explore")["items"][0]["product_id"]
    bookmark = tool(svc, "market_follow", product_id=pid)
    assert bookmark["initial"] == 16
    assert tool(svc, "market_explore", section="saved")["total"] == 1
    saved = tool(svc, "market_follow", product_id=pid, mode="inbox", max_price=14)
    assert saved["id"] == bookmark["id"]
    assert svc.market.run()["changes"] == 0
    svc.clock_box["now"] += 960
    offer(svc, "a", 14)
    assert svc.market.run()["changes"] == 1
    hit = tool(svc, "market_explore", section="saved")["items"][0]
    assert hit["was"] == 16 and hit["since_saved"] == -2
    for value in (None, 16, 14, 14, 14):
        svc.clock_box["now"] += 960
        offer(svc, "a", value, state=OUT_OF_STOCK if value is None else IN_STOCK)
        assert not svc.market.run()["changes"]
    first = tool(svc, "market_feed")["moves"][0]
    offer(svc, "a", 12)
    assert svc.market.run()["changes"] == 1
    tool(svc, "market_seen", through_id=first["id"])
    data = tool(svc, "market_feed")
    assert data["unread"] == 1 and data["moves"][0]["before"] == 14
    assert not svc.notifier.sent
    tool(svc, "market_unfollow", follow_id=saved["id"])
    assert not tool(svc, "market_feed")["follows"]
    assert tool(svc, "market_feed")["total"] == 0


def test_interests_one_digest_for_overlapping_matches(radar_svc):
    svc = radar_svc
    offer(svc, "a", 16)
    for query in ("caja", "ambar"):
        tool(svc, "market_follow", query=query, mode="notify")
    assert not svc.market.run()["changes"]
    assert not svc.market.due(svc.clock())
    svc.clock_box["now"] += 900
    assert svc.market.due(svc.clock())
    offer(svc, "b", 12)
    offer(svc, "c", 30, key="new", name="Caja Ámbar 2")
    outcome = svc.market.run()
    assert outcome == {"changes": 4, "notified_products": 2}
    inbox = tool(svc, "market_feed")
    assert inbox["total"] == inbox["unread"] == 2
    assert tool(svc, "market_feed", follow_id=inbox["follows"][0]["id"])["total"] == 2
    assert tool(svc, "market_explore", section="interests")["total"] == 2
    svc.market.run()
    assert len(svc.store.events(types=["MARKET_DIGEST"])) == 1
    assert len({ev["id"] for ev, _ in svc.notifier.sent}) == 1


def test_external_search_requires_opt_in_and_respects_cadence(radar_svc, monkeypatch):
    svc = radar_svc
    calls = []
    def search(query, limit):
        calls.append(query)
        return [SearchHit("https://example.org/new", "Propuesta")], {}
    monkeypatch.setattr(svc.websearch, "search", search)
    tool(svc, "market_follow", query="nuevo", mode="inbox")
    svc.market.run()
    assert not calls
    rule = tool(svc, "market_follow", query="nuevo", mode="inbox", web=True)
    svc.market.run()
    svc.market.run()
    assert len(calls) == 1
    assert tool(svc, "market_explore", query="Nuevo")["search"]["id"] == rule["id"]
    tool(svc, "market_follow", query="nuevo", mode="inbox", web=True, max_price=20)
    svc.market.run()
    assert len(calls) == 1
    assert tool(svc, "market_feed")["leads"][0]["follow_id"] == rule["id"]
    assert tool(svc, "market_explore")["total"] == 0
    assert not svc.notifier.sent
    svc.clock_box["now"] += 86400
    svc.market.run()
    assert len(calls) == 2
    with pytest.raises(TantalusError):
        tool(svc, "market_follow", query="nuevo", mode="saved", web=True)


def test_shop_directory_prices_require_an_actual_competitor(radar_svc):
    svc = radar_svc
    offer(svc, "west", 18, name="Estuche")
    offer(svc, "west2", 25)
    offer(svc, "west", 10, key="another", name="Caja pequeña")
    offer(svc, "uk", 5, lang="EN")
    top = tool(svc, "market_explore", section="shops", store="west", max_price=19)
    assert top["total"] == 1
    shop = top["stores"][0]
    assert shop["products"] == 2 and shop["best"] == shop["compared"] == 1
    data = tool(svc, "market_explore", store="WEST", exact_store=True)
    assert all(r["store"] == "WEST" and r["shops"] == 1 for r in data["items"])
    assert tool(svc, "market_explore", query="ambar")["items"][0]["price"] == 18
    assert "_text" not in data["items"][0]


def test_edited_ceiling_never_raises_personal_low(radar_svc):
    svc = radar_svc
    offer(svc, "a", 20)
    tool(svc, "market_follow", query="caja", mode="notify")
    for price, count in [(14, 1), (17, 0), (14, 0), (13, 1)]:
        svc.clock_box["now"] += 960
        offer(svc, "a", price)
        if price == 17:
            tool(svc, "market_follow", query="caja", mode="notify", max_price=21)
        assert svc.market.run()["notified_products"] == count
    assert [r["price"] for r in tool(svc, "market_feed")["moves"]] == [13, 14]


def test_opt_out_during_scan_stops_both_external_actions(radar_svc, monkeypatch):
    svc = radar_svc
    offer(svc, "a", 20)
    tool(svc, "market_follow", query="caja", mode="notify", web=True)
    offer(svc, "a", 14)
    calls = []
    monkeypatch.setattr(svc.websearch, "search", lambda *args: calls.append(args))
    scan = svc.market._scan

    def revoke(*args):
        changes = scan(*args)
        tool(svc, "market_follow", query="caja", mode="inbox", web=False)
        return changes

    monkeypatch.setattr(svc.market, "_scan", revoke)
    assert svc.market.run() == {"changes": 1, "notified_products": 0}
    assert not calls and not svc.notifier.sent


def test_suggestions_keep_products_separate_and_respect_search_budget(radar_svc):
    svc = radar_svc
    offer(svc, "a", 16)
    offer(svc, "b", 20, image="https://photos.example/other.png")
    offer(svc, "c", 30, key="red", name="Caja roja")
    offer(svc, "d", 5, key="red", name="Caja roja", lang="EN")
    item = tool(svc, "market_explore", section="picks")["items"][0]
    assert item["alternates"] == ["https://photos.example/other.png"]
    pid = item["product_id"]
    tool(svc, "market_follow", product_id=pid)
    related = tool(svc, "market_explore", section="related", product_id=pid)
    assert related["total"] == 1 and related["items"][0]["price"] == 30
    assert related["items"][0]["reason"] == "format"
    assert tool(svc, "market_explore", section="picks")["total"] == 1
    tool(svc, "market_follow", query="roja", lang="ES", max_price=20)
    assert tool(svc, "market_explore", section="picks")["total"] == 0
    assert tool(svc, "market_explore", product_id=pid)["items"][0]["shops"] == 2
