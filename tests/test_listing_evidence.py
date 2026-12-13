from copy import deepcopy
import pytest

from tantalus_hoard import shopping as sh


URL = "https://www.amazon.es/dp/B000000001"
ARGS = sh.ResearchArgs(
    query="Acme Z99 2TB", postcode="28001", province="Madrid", urls=[URL], search=False, resale=False
)
REPLY = dict(
    title="Acme Z99 2 TB",
    state="pending",
    reason="listing_only",
    platform="amazon",
    postcode="28001",
    url=URL,
    country="ES",
    quantity=1,
    advertised={
        "price": 41.9,
        "currency": "EUR",
        "postcode": "28001",
        "seller": "Acme",
        "shipping": 2.1,
        "subtotal": 44,
        "availability": "En stock",
        "delivery": "Entrega 2,10 € el lunes",
    },
)


def check(q, a=ARGS):
    return sh.check_quote(dict(url=URL), q, a, sh.intent(a))


def test_listing_not_a_quote(monkeypatch):
    monkeypatch.setattr(sh, "magellan", lambda *_: deepcopy(REPLY))
    v = sh.research(None, ARGS)
    assert not v["best"] and v["checked"] == 1
    row = v["offers"][0]
    assert row["advertised"]["subtotal"] == 44 and row["state"] == "pending" and "total" not in row
    assert row["observed_price"] == 41.9
    for changes in (dict(subtotal=20), dict(shipping=-1), dict(shipping=False), dict(delivery="")):
        q = deepcopy(REPLY)
        q["advertised"].update(changes)
        assert "subtotal" not in check(q)["advertised"]


@pytest.mark.parametrize(
    "changes",
    [
        dict(price=0),
        dict(price=True),
        dict(price=float("nan")),
        dict(price=1.234),
        dict(seller=""),
        dict(availability="Agotado"),
        dict(postcode="28002"),
        dict(currency="USD"),
    ],
)
def test_bad_listing(changes):
    q = deepcopy(REPLY)
    q["advertised"].update(changes)
    assert "advertised" not in check(q)


def test_wrong_product_and_cart():
    for change in (dict(quantity=2), dict(url=URL + "extra"), dict(country="FR"), dict(state="quoted")):
        assert "advertised" not in check(dict(REPLY, **change))
    for title in ("Acme Z99 4 TB", "Acme Z99 2TB Edición limitada", "Funda para Acme Z99 2TB"):
        assert check(dict(REPLY, title=title))["state"] == "excluded"
    a = ARGS.model_copy(update={"query": "Acme Z99 2TB sin disipador"})
    row = check(REPLY, a)
    assert row["reason"] == "variant_unconfirmed" and row["state"] == "pending"
