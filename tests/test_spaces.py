import pytest

from legacy_tests.tantalus_hoard.conftest import no_family_hub, tool
from legacy_tests.tantalus_hoard.test_radar import radar_svc
from tantalus_hoard.errors import TantalusError
from tantalus_hoard.model import IN_STOCK, SearchHit
from tantalus_hoard.radar.stocktcg import RadarOffer


def create(svc, kind="web", **kwargs):
    return tool(svc, "search_space_save", kind=kind, name="Colección", query="caja", **kwargs)["space_id"]


def test_separate_price_history_and_starred_items(radar_svc):
    svc = radar_svc

    def stock(price):
        o = RadarOffer("catalog", "Centro", "centro", "Caja azul", url="https://store.example/blue",
                       product_key="blue", price=price, state=IN_STOCK, currency="EUR")
        svc.radar._upsert(svc.watcher, o, {"chains": []}, baseline=True, now=svc.clock())

    stock(18)
    a = create(svc, "catalog")
    b = create(svc, "catalog", max_price=12)
    hit = tool(svc, "search_spaces", space_id=a)["items"][0]
    assert not hit["unread"] and tool(svc, "search_spaces", space_id=b)["total"] == 0
    tool(svc, "search_space_update", space_id=a, key=hit["key"], action="star")
    for i, price in enumerate([12, 16, 12]):
        svc.clock_box["now"] += 960
        stock(price)
        svc.market.run()
        view = tool(svc, "search_spaces", space_id=a)
        assert view["counts"]["inbox"] == int(i == 0)
        if not i:
            assert view["items"][0]["was"] == 18
            tool(svc, "search_space_update", space_id=a, action="read", through=view["through"])
    assert tool(svc, "search_spaces", space_id=a)["counts"]["starred"] == 1
    assert tool(svc, "search_spaces", space_id=b)["counts"]["inbox"] == 1
    assert tool(svc, "search_spaces", space_id=b)["counts"]["starred"] == 0
    assert not tool(svc, "market_feed")["follows"] and not svc.notifier.sent


def test_limits_are_independent_and_unknown_does_not_pass(radar_svc):
    svc = radar_svc
    sid = create(svc, max_price=25, minutes=50, origin="Centro")
    other = create(svc)
    args = dict(space_id=sid, title="Caja", url="https://rescue.example/1", verified=True)
    for price, minutes, expected in [(None, 5, False), (20, None, False), (26, 10, False), (20, 51, False),
                                     (0, 0, True), (25, 50, True)]:
        key = tool(svc, "search_space_entry", **args, price=price, minutes=minutes)["key"]
        assert tool(svc, "search_spaces", space_id=sid)["counts"]["qualified"] == int(expected)
    assert tool(svc, "search_spaces", space_id=other)["total"] == 0
    with pytest.raises(TantalusError):
        tool(svc, "search_space_update", space_id=other, key=key, action="hide")
    for bad in ["javascript:alert(1)", "https://bad host.example/lead", "https://b.example:bad/lead",
                "https://b.example:90000/lead", "https://bad%20host.example"]:
        with pytest.raises(TantalusError):
            tool(svc, "search_space_entry", space_id=other, title="X", url=bad)
    assert not tool(svc, "market_explore")["items"]


def test_web_opt_in_dedup_and_archive(radar_svc, monkeypatch):
    svc = radar_svc
    calls = []

    def search(q, limit):
        calls.append(q)
        return [SearchHit("https://bad host.example/lead", "Caja azul"), SearchHit("https://b.example:bad/lead", "Caja azul"),
                SearchHit("https://a.example/1", "Caja azul"), SearchHit("https://a.example/2", "Caja verde"),
                SearchHit("https://a.example/1#again", "Caja azul"), SearchHit("https://a.example/3", "Otro")], {}

    monkeypatch.setattr(svc.websearch, "search", search)
    sid = create(svc, context="tiendas", exclude="verde", notes="private", origin="private")
    svc.market.run()
    assert not calls
    tool(svc, "search_space_save", space_id=sid, kind="web", query="caja", name="Nueva",
         daily=True, context="tiendas", exclude="verde", notes="private", origin="private")
    svc.market.run()
    svc.market.run()
    assert calls == ["caja tiendas"]
    view = tool(svc, "search_spaces", space_id=sid)
    assert view["total"] == 1 and view["counts"]["pending"] == 1
    tool(svc, "search_space_update", space_id=sid, action="hide", key=view["items"][0]["key"])
    svc.clock_box["now"] += 86401
    svc.market.run()
    assert len(calls) == 2 and not tool(svc, "search_spaces", space_id=sid)["total"]
    tool(svc, "search_space_update", space_id=sid, action="archive")
    svc.clock_box["now"] += 86401
    svc.market.run()
    assert len(calls) == 2 and not tool(svc, "search_spaces")["cards"]
    tool(svc, "search_space_update", space_id=sid, action="reopen")
    assert tool(svc, "search_spaces", space_id=sid, section="hidden")["total"] == 1
