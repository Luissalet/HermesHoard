import pytest

from tantalus_hoard import shopping as sh
from tantalus_hoard import resale

URL = "https://www.vinted.es/items/12345-blue-cloud-etb"
TEXT = """Blue Cloud ETB
80,00 €
84,20 €incl. tasa de Vinted
Estado
Nuevo con etiquetas
Subido
hace 2 semanas
Nova selada. Versão inglesa
Envío
desde 0,00 €
Comprar
Hacer una oferta
Compra y vende con seguridad
Tu protección
test
21
"""


def read(text=TEXT, url=URL, price="80", stock="InStock"):
    page = {"url": url, "text": text, "data": {"products": [
        {"name": "Blue Cloud ETB", "offers": [{"price": price, "currency": "EUR", "availability": stock}]}]}}
    return resale.listing(dict(url=URL), page, ["blue cloud"], True, {"en"}, sh.matches, sh.language)


def test_no_free_delivery_assumption():
    row = read()
    assert row["state"] == "pending" and "total" not in row
    assert row["minimum_total"] == row["with_protection"] == 84.2 and row["buyer_fee"] == 4.2
    assert row["shipping_from"] == 0 and row["sealed_claim"] and row["negotiable"]
    assert row["listing_age"] == "hace 2 semanas" and row["review_count"] == 21
    assert "test" not in str(row)
    assert read(TEXT.replace("desde 0,00", "desde 2,35"))["minimum_total"] == 86.55
    assert "minimum_total" not in read(TEXT.replace("desde", "consultar"))


def test_seal_warning_and_wrong_language():
    assert "fallos" in read(TEXT.replace("Nova", "Dos fallos de precinto. Nova"))["condition_warning"]
    assert "condition_warning" not in read(TEXT.replace("Nova", "Sin defectos. Nova"))
    assert read(TEXT.replace("inglesa", "italiano"))["state"] == "excluded"
    assert read(TEXT.replace("selada", "sin sobres"))["reason"] == "incomplete_item"
    assert read(TEXT.replace("selada", "caja"))["reason"] == "seal_unconfirmed"


def test_reject_stale_mismatched_or_non_item_pages():
    for result in (read(url=URL.replace("12345", "54321")), read(price="30"), read(stock="OutOfStock"),
                   read(TEXT.replace("Comprar", "Vendido")), read(TEXT.replace("84,20", "54,20"))):
        assert result["state"] != "quoted" and "minimum_total" not in result


def test_close_even_on_error():
    calls = []
    def fail(_, args):
        calls.append(args["op"])
        if args["op"] == "open":
            return {"session": "temp"}
        raise TimeoutError
    assert resale.browse(fail, URL) == {}
    assert calls == ["open", "extract", "close"]


def test_extract_href_when_title_is_empty():
    def call(_, args):
        if args["op"] == "open":
            return {"session": "temp"}
        return {"items": [{"href": URL + "?referrer=catalog", "name": ""},
                          {"href": "https://unrelated.example/items/55-box"}]}
    assert resale.catalog(call, "blue cloud")[1] == {URL: "blue cloud etb"}


@pytest.mark.parametrize("value,ok", [("4006381333931", True), ("036000291452", True),
                                     ("00000000", False), ("4006381333932", False), ("junk", False)])
def test_codes(value, ok):
    assert (sh.gtin(value) == value) == ok


def test_known_protection_is_subtracted(monkeypatch):
    from tests.test_shopping import BASE, ARGS, URL as SHOP
    monkeypatch.setattr(sh, "magellan", lambda *_: dict(BASE, total=100, price=96))
    listing = read()
    monkeypatch.setattr(resale, "listing", lambda *args: listing)
    monkeypatch.setattr(resale, "browse", lambda *_: {})
    output = sh.research(None, ARGS.model_copy(update={"urls": [URL, SHOP]}))
    assert output["best"]["url"] == SHOP
    assert output["offers"][1]["extra_cost_to_tie"] == 15.8


def test_leading_listing_id_is_not_pack_quantity(monkeypatch):
    item = "https://www.vinted.es/items/9876543210-etb-nube-azul-sellada-en-espanol"
    monkeypatch.setattr(sh, "magellan", lambda *_: {"hits":[{"url":"https://other.example/", "title":"Other"}]})
    monkeypatch.setattr(sh, "compare", lambda *_: {"offers":[]})
    monkeypatch.setattr(resale, "catalog", lambda *_: ("catalog", {item: "etb nube azul sellada en espanol"}))
    monkeypatch.setattr(resale, "browse", lambda *_: {})
    out = sh.research(None, sh.ResearchArgs(query="ETB Nube Azul en español", postcode="28001", province="Madrid"))
    assert [r["url"] for r in out["offers"]] == [item]

@pytest.mark.parametrize("negative", ["No está sellada", "No viene sellada", "Not sealed", "Não está selada"])
def test_negative_condition(negative):
    row = read(TEXT.replace("Nova selada",negative))
    assert not row.get("sealed_claim") and row["reason"] == "incomplete_item"


def test_shipping_from_widget_only():
    sample = TEXT.replace("0,00 €\nComprar", "3,50 €\nComprar").replace("Nova", "Envío desde 0,00 €\nNova")
    assert read(sample)["shipping_from"] == 3.5
    assert "minimum_total" not in read(sample.replace("Envío\ndesde", "Consultar"))


def test_disable_resale_for_explicit_links(monkeypatch):
    monkeypatch.setattr(sh, "magellan", lambda *_: pytest.fail("disabled"))
    a = sh.ResearchArgs(query="Blue Cloud ETB", postcode="28001", province="Madrid", urls=[URL], search=False, resale=False)
    assert not sh.research(None, a)["offers"]


def test_explicit_code_first(monkeypatch):
    from types import SimpleNamespace
    index = "https://tcgping.com/blue-cloud"
    calls = []
    def engine(_, args):
        calls.append(args["queries"])
        return {"hits": [{"title":"Blue Cloud ETB", "url":index}]}
    monkeypatch.setattr(sh, "magellan", engine)
    monkeypatch.setattr(sh, "compare", lambda *_: {"offers": []})
    offers = [SimpleNamespace(title="Blue Cloud ETB", ean=c, url="") for c in
              ("036000291452","12345670","0012345678905","012345678905")]
    monkeypatch.setattr(sh, "inspect", lambda *_:(SimpleNamespace(offers=offers),""))
    a = sh.ResearchArgs(query="Blue Cloud ETB", postcode="28001", province="Madrid", resale=False, market=False, gtins=["4006381333931"])
    result = sh.research(None, a)
    assert len(result["gtins"]) == 4
    assert calls[-1][0] == '"4006381333931"'
