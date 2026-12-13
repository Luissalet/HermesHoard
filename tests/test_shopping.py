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
