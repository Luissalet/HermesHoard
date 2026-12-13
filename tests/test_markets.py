from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from tantalus_hoard import shopping as sh

GAME = "https://www.game.es/caja-de-entrenador-elite-nube-azul-y-sol/abc123"
TCG = "https://www.tcggo.com/pokemon/blue-cloud/blue-cloud-elite-trainer-box"


def args(**extra):
    return sh.ResearchArgs(query="Blue Cloud (Nube Azul) ETB en español o inglés",
                           postcode="28001", province="Madrid", resale=False, **extra)


def test_all_costs_in_cents():
    assert sh.cost_ceiling(100, 79.90) == 20.09
    assert sh.cost_ceiling(100, 99.99) == 0
    assert sh.cost_ceiling(100, 100) is None
    assert sh.cost_ceiling(100, 110) is None


def test_store_selector_not_a_cart(monkeypatch):
    def call(tool, a):
        assert tool == "market" and "postcode" not in a
        return dict(state="observed", provider="game", url=a["url"], currency="EUR", sku="ABC123",
                    title="Caja de Entrenador Élite Nube Azul y Sol", variant="Nube Azul" if a["url"] == GAME else "Sol",
                    area=dict(checked=1,available=1), national=dict(checked=3,available=2),
                    stores=[dict(state="available",price=10)])
    monkeypatch.setattr(sh, "magellan", call)
    out = sh.research(None, args(search=False, urls=[GAME, GAME+"b"]))
    assert len(out["market"]) == 1 and out["market"][0]["stores"][0]["price"] == 10
    assert not out["offers"] and not out["best"]


def test_block_and_fallback(monkeypatch):
    shop = "https://shop.example/blue-cloud-etb"
    def call(tool, a):
        if tool == "discover":
            return {"hits": [dict(url=TCG, title="Blue Cloud ETB")]}
        if tool == "quote":
            assert a["url"] == shop
            return dict(state="pending",reason="unknown")
        assert tool == "market"
        if "url" in a:
            return dict(provider="tcggo", url=TCG, currency="EUR", state="observed",
                        title="Blue Cloud Elite Trainer Box", references=[dict(language=x,price=10) for x in ["es","it"]])
        return dict(provider="google_shopping", currency="EUR", state="blocked", url="https://www.google.es/",
                    reason="denied", fallback={"hits":[dict(url=shop, title="Blue Cloud ETB")]})
    monkeypatch.setattr(sh, "magellan", call)
    monkeypatch.setattr(sh, "compare", lambda *_: {"offers":[]})
    out = sh.research(None, args())
    assert out["market"][0]["state"] == "blocked"
    assert out["market"][1]["references"] == [dict(language="es",price=10)]
    assert out["offers"][0]["source"] == "web_fallback" and not out["best"]


def test_external_price_not_ranked(monkeypatch):
    monkeypatch.setattr(sh, "magellan", lambda *_: 1/0)
    today = datetime.now(ZoneInfo("Europe/Madrid")).date()
    ref = dict(url=TCG, language="en", price_eur=18.9, observed_on=today)
    refs = [ref, dict(ref, language="de"), dict(ref, observed_on=today-timedelta(days=3)),
            dict(ref, url=TCG.replace("blue-cloud","red-sky")), dict(ref, url=TCG+"?x=3"),
            dict(ref, url=TCG.replace("tcggo.com","tcggo.com.fake"))]
    out = sh.research(None,args(search=False,market_references=refs))
    assert not out["best"] and not out["offers"] and len(out["market"]) == 1
    assert out["market"][0]["state"] == "external" and len(out["issues"]) == 5


def test_auction_leads_are_not_carts(monkeypatch):
    item = "https://www.ebay.es/itm/123456789012"
    requests = []
    def call(tool, params):
        requests.append((tool, params))
        if tool == "discover":
            return {"hits": [{"title":"Blue Cloud ETB", "url":item}]}
        assert tool == "market"
        return {}
    monkeypatch.setattr(sh, "magellan", call)
    monkeypatch.setattr(sh, "compare", lambda *_: {"offers":[]})
    monkeypatch.setattr(sh.resale, "catalog", lambda *_: ("catalog",{}))
    monkeypatch.setattr(sh.resale, "browse", lambda *_: {})
    out = sh.research(None, args())
    assert all(r["provider"] != "ebay" for r in out["market"])
    assert "ebay.es" not in str(requests)
    enabled = args().model_copy(update={"resale":True})
    out = sh.research(None, enabled)
    assert not out["offers"] and not out["best"]
    assert out["market"][-1]["url"] == item and out["market"][-1]["state"] == "unknown"
    monkeypatch.setattr(sh.resale, "browse", lambda *_: dict(url=item,data=dict(products=[
        dict(name="Blue Cloud ETB",offers=[dict(availability="OutOfStock")])])))
    assert not sh.research(None, enabled.model_copy(update={"search":False,"urls":[item]}))["market"]
    assert not sh.markets.ebay_item(item+"?var=abc")
    assert not sh.markets.ebay_item(item.replace("ebay.es","ebay.es.evil.com"))
