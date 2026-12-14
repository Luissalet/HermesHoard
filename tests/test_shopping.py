from types import SimpleNamespace
import pytest

from tantalus_hoard.extract import extract
from tantalus_hoard.model import FetchResult
from tantalus_hoard import shopping as sh

URL = "https://shop.example/products/cloud"
ARGS = sh.ResearchArgs(query="Dónde puedo encontrar la ETB de Blue Cloud (Nube Azul) en español o en inglés con envío",
                       postcode="28001", province="Madrid", search=False, urls=[URL])
BASE = dict(state="quoted", url=URL, price=19.99, shipping=3, fees=1, total=23.99, method="Home",
            postcode=ARGS.postcode, country="ES", quantity=1, currency="EUR", title="Blue Cloud Elite Trainer Box",
            language_badge="ENG")


@pytest.mark.parametrize("section",["related products", "mfn-related"])
def test_scope_and_delivery_restriction(section):
    html = """<html><body><h1>Blue Cloud</h1>
    <script type="application/ld+json">{"@type":"Product","name":"Blue Cloud",
    "offers":{"@type":"Offer","price":"19.99","priceCurrency":"EUR",
    "availability":"https://schema.org/InStock"}}</script>
    <span>Op voorraad</span><button>Add to cart</button>
    <p>Este producto no puede enviarse a la dirección seleccionada.</p>
    <section class="related products"><h2>Other products</h2><b>Sold out</b></section>
    </body></html>"""
    result = extract(FetchResult(URL, status=200, ok=True, text=html.replace("related products",section)))
    assert result.offers[0].availability == "IN_STOCK"
    assert result.offers[0].extra["delivery"] == "unavailable_at_displayed_address"


def test_reformulation():
    terms, etb, langs, queries = sh.intent(ARGS)
    assert etb and terms == ["blue cloud", "nube azul"]
    assert langs == {"en", "es"} and len(queries) == 5
    assert sh.matches("Caja de Entrenador Élite Nube Azul", terms, etb)
    assert not sh.matches("ETB Blue Cloud Pokémon Center", terms, etb)
    assert not sh.matches("ETB Blue Cloud vacía", terms, etb)
    assert not sh.matches("Nube Azul booster bundle", terms, etb)
    assert sh.intent(ARGS.model_copy(update={"query": "Comprar auriculares ZB100"}))[0] == ["auriculares zb100"]


@pytest.mark.parametrize("changes", [
    {"fees": None}, {"total": 22.99}, {"total": float("nan")}, {"currency": "USD"},
    {"postcode": "00000"}, {"price": -1}, {"quantity": 2}, {"language_badge": ""},
    {"language_badge": "IT"}, {"title": "OTHER ETB"}, {"state": "unavailable"},
    {"method": ""}, {"url": "https://other.example"}
])
def test_bad_quote_never_wins(changes):
    q = sh.check_quote(dict(url=URL), dict(BASE, **changes), ARGS, sh.intent(ARGS))
    assert q["state"] != "quoted" and "total" not in q


def test_research(monkeypatch):
    index = "https://tcgping.com/es/product/blue-cloud"
    def engine(tool, args):
        if tool == "discover":
            return {"hits": [{"title": "Blue Cloud ETB", "url": index}]}
        assert tool == "quote"
        if args["url"] == URL:
            return BASE
        return dict(BASE, url=args["url"], price=18, shipping=18, fees=0, total=36)
    monkeypatch.setattr(sh, "magellan", engine)
    monkeypatch.setattr(sh, "compare", lambda *_: {"offers": []})
    offers = [SimpleNamespace(availability="OUT_OF_STOCK", url=URL)] * 31 + [
        SimpleNamespace(availability="IN_STOCK", currency="EUR", price=19, url=u, title="Blue Cloud ETB")
        for u in (URL, URL, "https://more.example/item")]
    monkeypatch.setattr(sh, "inspect", lambda *_: (SimpleNamespace(offers=offers), ""))
    out = sh.research(None, ARGS.model_copy(update={"search": True, "urls": [], "resale": False}))
    assert out["candidate_count"] == 2 and out["best"]["total"] == 23.99
    assert out["best"]["source"] == index


@pytest.mark.parametrize("query, title", [
    ("ETB Blue Cloud (EN)", "Blue Cloud ETB Español"),
    ("Collectible Box [EN]", "Collectible Box(CH)"),
    ("ETB Blue Cloud", "ETB Blue Cloud Funda protectora (ES)"),
    ("ETB Blue Cloud", "ETB Blue Cloud (EN) - Display de 10 unidades"),
    ("Phone 15", "Funda de silicona para Phone 15"),
])
def test_requested_format_and_language(query, title):
    a = ARGS.model_copy(update={"query": query})
    q = sh.check_quote(dict(url=URL), dict(BASE, title=title, language_badge=""), a, sh.intent(a))
    assert q["state"] != "quoted"


def test_accessories_as_target_and_variant_exclusion():
    assert sh.matches("Funda para Phone 15", ["funda phone 15"], False)
    q = dict(BASE, variants=[dict(id="7", name="Pack de 10")], variant="7")
    assert sh.check_quote(dict(url=URL), q, ARGS, sh.intent(ARGS))["reason"] == "wrong_product"
    assert sh.intent(ARGS.model_copy(update={"query":"ETB Blue Cloud (EN)"}))[2] == {"en"}


def test_model_identifiers_are_not_quantities():
    assert sh.matches("Xperia X10", ["xperia x10"], False)
    assert not sh.matches("Cloud ETB x10", ["cloud"], True)
    assert not sh.matches("Xperia X10 pack de 10", ["xperia x10"], False)

def test_store_queries_use_short_criteria():
    assert sh.store_queries(["Acme flow 10203 premium edition"], False, "")[0] == "acme 10203 precio comprar"
    assert sh.store_queries(["sony wh 1000xm5 negro nuevos"], False, "")[0] == "sony wh-1000xm5 precio comprar"
    assert sh.store_queries(["blue", "azul"], True, "") == ['"blue" ETB tienda', '"azul" ETB tienda']
    assert sh.store_queries(["sample title"], False, "9780306406157")[0] == '"9780306406157" envío'


def test_expand_batches(monkeypatch):
    s = SimpleNamespace(offer_batches=sh.offer_batches.OfferBatches())
    searches = []
    a = sh.ResearchArgs(query="Wave 10203 negro", urls=[URL], postcode="28001", province="Madrid",
                        expand_stores=True, resale=False, market=False, limit=3)
    def engine(tool, args):
        if tool == "quote":
            return dict(BASE, url=args["url"], title="Wave 10203 blanco")
        searches.append(args)
        hosts = ["a.example/1", "www.a.example/2", "shop.example/3"]
        if args.get("languages"):
            hosts = ["a.example/1", "b.example/4", "c.example/5"]
        hits = [dict(title="Wave 10203 negro", url="https://" + x) for x in hosts]
        hits.append(dict(title="Funda para Wave 10203 negro", url="https://cover.example/item"))
        return {"hits":hits}
    monkeypatch.setattr(sh, "magellan", engine)
    monkeypatch.setattr(sh, "compare", lambda *_: {"offers": []})
    r = sh.research(s, a)
    assert r["store_coverage"] == dict(expanded=True, additional_candidates=2, candidate_hosts=4, checked_hosts=3)
    assert r["candidate_count"] == 6 and not r["best"]
    assert {x["url"] for x in r["offers"]} == {URL,"https://a.example/1","https://b.example/4"}
    assert searches[1]["languages"] == ["es-ES"] and "28001" not in str(searches)
    next_args = a.model_copy(update={"continuation":r["continuation"]})
    with pytest.raises(sh.TantalusError):
        sh.research(s, next_args.model_copy(update={"expand_stores":False}))
    final = sh.research(s, next_args)
    assert not final["best"] and final["checked"] == 6 and len(searches) == 2
    assert final["store_coverage"]["checked_hosts"] == 4


def test_expand_opt_out_and_failure(monkeypatch):
    def engine(tool, args):
        if tool == "quote":
            return BASE
        assert tool == "discover"
        return {"error":"extra_failed"} if args.get("languages") else {"hits":[dict(url=URL, title=BASE["title"])]}
    monkeypatch.setattr(sh, "magellan", engine)
    monkeypatch.setattr(sh, "compare", lambda *_: {"offers":[]})
    for search, expand in [(False,True), (True,False), (True,True)]:
        a = ARGS.model_copy(update=dict(resale=False, market=False, search=search, expand_stores=expand))
        r = sh.research(None, a)
        assert r["best"]["total"] == BASE["total"]
        assert ("extra_failed" in r["issues"]) == (search and expand)
        assert r["store_coverage"]["expanded"] == (search and expand)


def test_product_paths_and_continuation(monkeypatch):
    s = SimpleNamespace(offer_batches=sh.offer_batches.OfferBatches())
    searches = []
    a = sh.ResearchArgs(query="Wave 10203 negro", urls=[URL], postcode="28001", province="Madrid",
                        product_paths=True, resale=False, market=False, limit=2)
    shop = "https://second.example/products/wave"
    fake = "https://third.example/?next=/products/wave"
    editorial = "https://first.example/test"
    def engine(tool, args):
        if tool == "quote":
            return dict(BASE, url=args["url"], title="Wave 10203 blanco")
        searches.append(args)
        if args.get("product_paths"):
            hints = {shop: "/products/", fake: "/products/", "https://cover.example/producto/case": "/producto/"}
            return dict(product_paths=hints, hits=[dict(title=("Funda para " if "cover" in url else "") + "Wave 10203 negro",
                                 url=url) for url in hints])
        return dict(hits=[dict(url=editorial, title="Wave 10203 negro")])
    monkeypatch.setattr(sh, "magellan", engine)
    monkeypatch.setattr(sh, "compare", lambda *_: {"offers": []})
    result = sh.research(s, a)
    assert result["candidate_count"] == 3 and not result["best"]
    assert [r["url"] for r in result["offers"]] == [URL, shop]
    assert result["store_coverage"]["product_paths"] == result["store_coverage"]["checked_paths"] == 1
    assert len(searches) == 2 and "28001" not in str(searches)
    next_args = a.model_copy(update={"continuation":result["continuation"]})
    with pytest.raises(sh.TantalusError):
        sh.research(s, next_args.model_copy(update={"product_paths":False}))
    final = sh.research(s, next_args)
    assert not final["best"] and final["checked"] == 3 and len(searches) == 2


def test_product_paths_only_with_search(monkeypatch):
    def engine(tool, args):
        assert tool == "quote"
        return BASE
    monkeypatch.setattr(sh, "magellan", engine)
    result = sh.research(None, ARGS.model_copy(update=dict(product_paths=True, amazon_catalog=True, market=False, resale=False)))
    assert result["best"] and "product_paths" not in result["store_coverage"]


def test_path_query():
    assert sh.path_query(["island juego de mesa basico"], False, "") == "island juego básico"
    assert sh.path_query(["acme en grano 1 kg"], False, "") == "acme grano 1 kg"
    assert sh.path_query(["cloud"], True, "") == "cloud ETB"


@pytest.mark.parametrize("title,expected", [
    ("Island español", "quoted"), ("Island (ES)", "quoted"),
    ("Island Odyssey español", "pending"), ("Stella — Island Universe español", "pending"),
    ("Island &#8211; Viajeros español", "pending"), ("Island 2 español", "pending"),
])
def test_unrequested_game_titles(title, expected):
    a = sh.ResearchArgs(query="Island juego de mesa español", postcode="28001", province="Madrid", product_paths=True)
    names = sh.intent(a)[0]
    assert sh.path_query(names, False, "") == "island juego"
    quote = dict(BASE, title=title, language_badge="", variant="12", variants=[dict(id="12", name="Default Title")])
    result = sh.check_quote(dict(url=URL), quote, a, sh.intent(a))
    assert result["state"] == expected
    if expected == "pending":
        assert result["reason"] == "variant_unconfirmed" and "cart" in result



@pytest.mark.parametrize("language,code", [
    ("francés","FR"), ("italiano","IT"), ("portugués","PT"), ("japonés","JA"),
])
@pytest.mark.parametrize("fmt", ["({})", "[{}]"])
def test_board_game_title_codes(language, code, fmt):
    a = sh.ResearchArgs(query=f"Island juego de mesa {language}", postcode="28001", province="Madrid")
    for title, expected in [("Island", "quoted"), ("Island Stella", "pending")]:
        quote = dict(BASE, title=title+" "+fmt.format(code), language_badge="", variant="12",
                     variants=[dict(id="12", name="Default Title")])
        result = sh.check_quote(dict(url=URL), quote, a, sh.intent(a))
        assert result["state"] == expected
        if expected == "pending":
            assert result["reason"] == "variant_unconfirmed"


def test_catalog_links_and_continuation(monkeypatch):
    s = SimpleNamespace(offer_batches=sh.offer_batches.OfferBatches())
    a = sh.ResearchArgs(query="Wave 10203 negro con envío a Madrid", urls=[URL], postcode="28001", province="Madrid",
                        amazon_catalog=True, resale=False, market=False, limit=2)
    product = "https://www.amazon.es/dp/B012345678"
    listing = "https://www.amazon.es/Wave/s"
    title = "Wave 10203 negro"
    search = "https://www.amazon.es/s?k=wave+10203"
    other = "https://other.example/products/wave"
    browser = []
    def engine(tool, args):
        if tool == "quote":
            return dict(BASE, url=args["url"], title="Wave 10203 blanco")
        if tool == "browser":
            browser.append(args)
            if args["op"] == "open":
                assert args["url"] == search
            return dict(url=search, session="test", items=[
                dict(role="link", name=title, href=product.replace("/dp/", "/Wave/dp/") + "/ref=abc?tag=ref"),
                dict(role="link", name="23 €", href=product),
                dict(role="link", name="Funda para " + title, href=product[:-1] + "9"),
                dict(role="button", name=title, href=product[:-1] + "0")])
        return dict(hits=[dict(url=x, title=title) for x in (listing, product+"?ref=test", other)])
    monkeypatch.setattr(sh, "magellan", engine)
    monkeypatch.setattr(sh, "compare", lambda *_: {"offers": []})
    result = sh.research(s, a)
    assert [r["url"] for r in result["offers"]] == [URL, product]
    assert result["store_coverage"]["amazon_catalog"] == result["store_coverage"]["checked_amazon"] == 1
    assert result["candidate_count"] == 3 and not result["best"]
    assert result["remaining"] == [other]
    next_args = a.model_copy(update={"continuation": result["continuation"]})
    with pytest.raises(sh.TantalusError):
        sh.research(s, next_args.model_copy(update={"amazon_catalog": False}))
    assert sh.research(s, next_args)["checked"] == 3
    assert [x["op"] for x in browser] == ["open", "observe", "close"]
    assert "28001" not in str(browser) and "Madrid" not in str(browser)


@pytest.mark.parametrize("fail", ["redirect", "changed", "error", "empty"])
def test_catalog_closes_on_failure(monkeypatch, fail):
    ops = []
    def engine(tool, args):
        ops.append(args["op"])
        if fail == "error" and args["op"] == "observe":
            raise TimeoutError
        url = "https://www.amazon.es/s?k=wave"
        if fail == "redirect" or (fail == "changed" and args["op"] == "observe"):
            url += "2"
        return dict(session="test", url=url, items=[])
    monkeypatch.setattr(sh, "magellan", engine)
    issues = []
    assert sh.amazon_links("wave", issues) == {}
    assert ops[-1] == "close" and bool(issues)
    assert ("observe" in ops) == (fail != "redirect")


@pytest.mark.parametrize("href", [
    "https://www.amazon.es.evil.example/dp/B012345678", "http://amazon.es/dp/B012345678",
    "https://user@amazon.es/dp/B012345678", "https://www.amazon.es:999/dp/B012345678",
    "https://amazon.es/redirect?next=/dp/B012345678", "https://amazon.es/dp/B012345678/x",
    "https://amazon.es/dp/B0123456789", "https://amazon.es/dp/B01234567"])
def test_catalog_rejects_non_products(href):
    assert not sh.amazon_item(href)
