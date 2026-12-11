"""Exercise the same target checks as the scheduler, without contacting shops or sending messages."""
import pytest

from legacy_tests.tantalus_hoard.conftest import no_family_hub, tool
from legacy_tests.tantalus_hoard.test_engine import page
from legacy_tests.tantalus_hoard.test_radar import radar_svc
from tantalus_hoard.model import FetchResult
from tantalus_hoard.errors import TantalusError

URL = "https://www.game.es/consolas/switch-2"
GONE = "<html><title>Producto no encontrado</title></html>"
OUT = page("game_product_outofstock.html")
IN = page("game_product_instock.html")


@pytest.fixture
def check(radar_svc, monkeypatch):
    svc = radar_svc
    t = svc.store.create_target(svc.watcher["id"], URL, label="Switch 2")
    svc.tid = t["id"]

    def run(status=200, html=OUT, step=600, **kw):
        svc.clock_box["now"] += step
        fr = FetchResult(url=URL, final_url=kw.pop("final_url", URL), status=status, text=html, ok=status == 200,
                         content_type="text/html", **kw)
        monkeypatch.setattr(svc.engine.fetcher, "get", lambda *_, **kwargs: fr)
        svc.engine.check_target(svc.tid)
        return tool(svc, "page_status", target_id=svc.tid)["pages"][0]
    return run


def changes(svc):
    return [e for e in svc.store.events(limit=100) if e["type"].startswith("PAGE_")]


def test_two_confirmations_once_per_removal_and_return(radar_svc, check):
    svc = radar_svc
    tool(svc, "page_track", target_id=svc.tid, alerts="changes")
    assert check()["status"] == "visible"
    assert check(404, GONE)["status"] == "pending"
    assert check(404, GONE, step=10)["status"] == "pending"
    assert not changes(svc)
    for _ in range(6):
        assert check(404, GONE)["status"] == "missing"
    assert check()["status"] == "visible"
    data = check()
    assert [h["change"] for h in data["history"]] == ["PAGE_RETURNED", "PAGE_REMOVED", ""]
    assert [e["type"] for e in changes(svc)] == ["PAGE_RETURNED", "PAGE_REMOVED"]
    assert all(e["notified"] for e in changes(svc))
    assert tool(svc, "page_status", changes_only=True)["total"] == 1
    assert tool(svc, "page_status", state="missing")["total"] == 0


def test_prepublication_no_alert_until_real_product_even_if_sold_out(radar_svc, check):
    svc = radar_svc
    tool(svc, "page_track", target_id=svc.tid, alerts="appearance")
    check(404, GONE)
    assert check(410, GONE)["status"] == "missing"
    assert not changes(svc)
    p = check()
    assert p["stock"] == "OUT_OF_STOCK" and p["status"] == "visible"
    assert changes(svc)[0]["type"] == "PAGE_APPEARED" and changes(svc)[0]["notified"]
    check(404, GONE)
    check(404, GONE)
    assert changes(svc)[0]["status"] == "logged"


@pytest.mark.parametrize("error,opts", [(403, {"blocked": True}), (429, {}), (503, {}), (0, {}),
                                       (404, {"from_cache": True}), (410, {"stale": True})])
def test_bad_reads_cannot_remove_or_rearm_a_page(radar_svc, check, error, opts):
    check()
    check(404, GONE)
    assert check(error, GONE, **opts)["status"] == "uncertain"
    assert check(404, GONE)["status"] == "pending"
    assert check()["status"] == "visible"
    assert changes(radar_svc) == []


def test_410_with_real_sold_out_product_and_home_redirect(radar_svc, check):
    assert check(410, OUT)["status"] == "visible"
    assert check(200, IN, final_url="https://www.game.es/")["status"] == "uncertain"
    assert tool(radar_svc, "offer_compare")["available"] == 0
    assert not changes(radar_svc)


def test_soft_missing_and_history_only_by_default(radar_svc, check):
    check()
    check(200, GONE)
    p = check(200, GONE)
    assert p["status"] == "missing"
    assert changes(radar_svc)[0]["status"] == "logged"
    assert not radar_svc.notifier.sent
    assert tool(radar_svc, "offer_compare")["offers"][0]["page"]["status"] == "missing"


def test_reuse_target_without_resuming_and_forget_old_url(radar_svc, check, monkeypatch):
    svc = radar_svc
    monkeypatch.setattr("tantalus_hoard.presence.check_url", lambda url: None)
    check()
    svc.store.update_target(svc.tid, status="paused")
    p = tool(svc, "page_track", url=URL, alerts="appearance")
    assert p["target_id"] == svc.tid and p["paused"] and not p["created"]
    svc.store.update_target(svc.tid, url="https://www.game.es/other")
    p = tool(svc, "page_status", target_id=svc.tid)["pages"][0]
    assert p["status"] == "waiting" and p["alerts"] == "silent"
    assert tool(svc, "page_track", url=URL, alerts="changes")["created"]
    assert not tool(svc, "page_track", url=URL, alerts="changes")["created"]


def test_no_page_tracker_for_non_product_urls(radar_svc):
    with pytest.raises(TantalusError):
        tool(radar_svc, "page_track", url="file:///not-a-product", alerts="changes")


def test_price_range_excludes_sold_out_and_other_currencies(radar_svc, check):
    svc = radar_svc
    data = check(200, IN)
    prices = data["price_range"]
    assert prices["low"] == prices["high"] and prices["samples"] == 1
    svc.store.add_observation(svc.tid, {"checked_at": svc.clock(), "source_url": URL, "availability": "IN_STOCK",
                                       "price": 0.01, "currency": "USD"})
    assert check()["price_range"] == prices


def test_when_stock_and_publication_coincide_only_purchase_is_sent(radar_svc, check):
    svc = radar_svc
    svc.store.update_target(svc.tid, extra={"baseline": True, "product_page": True})
    svc.store.update_watcher(svc.watcher["id"], config={"policies": {"revalidate_seconds": 0}})
    tool(svc, "page_track", target_id=svc.tid, alerts="changes")
    check(404, GONE)
    check(404, GONE)
    assert check(200, IN)["stock"] == "IN_STOCK"
    events = svc.store.events(target_id=svc.tid)
    assert [e["type"] for e in events if e["notified"]] == ["RESTOCK"]
    assert changes(svc)[0]["type"] == "PAGE_APPEARED" and changes(svc)[0]["status"] == "logged"


def test_existing_history_is_seeded_once_without_replaying_notifications(radar_svc, check):
    from tantalus_hoard.presence import seed_history
    svc = radar_svc
    check()
    svc.db.execute("DELETE FROM page_presence WHERE target_id=?", (svc.tid,))
    for n, (code, state) in enumerate([(404, "UNKNOWN"), (410, "UNKNOWN"), (410, "OUT_OF_STOCK")], 1):
        svc.store.add_observation(svc.tid, {"checked_at": svc.clock() + n * 1800, "source_url": URL,
                                  "http_status": code, "availability": state, "error": "HTTP error" if n < 3 else ""})
    for _ in range(2):
        seed_history(svc.db, svc.clock() + 5500)
    p = tool(svc, "page_status", target_id=svc.tid)["pages"][0]
    assert [h["change"] for h in p["history"]] == ["PAGE_RETURNED", "PAGE_REMOVED", ""]
    assert not changes(svc) and not svc.notifier.sent
