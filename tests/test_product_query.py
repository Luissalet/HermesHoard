from types import SimpleNamespace
import pytest
from tantalus_hoard import shopping as sh, product_query as pq


def args(query):
    return sh.ResearchArgs(query=query, postcode="28001", province="Madrid", resale=False)


def test_model_query():
    q = "¿Dónde puedo comprar los Acme WH-1000XM5 negros nuevos más baratos con envío a Madrid?"
    terms, _, _, queries = sh.intent(args(q))
    assert terms == ["acme wh 1000xm5 negros nuevos"]
    assert "acme wh1000xm5 comprar online España" in queries
    assert sh.matches("Acme WH1000XM5", terms, False)
    assert not sh.matches("Acme WH1000XM50", terms, False)
    assert not sh.matches("Funda para Acme WH1000XM5", terms, False)
    assert pq.requirements(q, "Acme WH-1000XM5 Negro usado", strict=True) == "wrong_condition"
    assert pq.requirements(q, "Acme WH-1000XM5 Blanco nuevo", strict=True) == "wrong_variant"
    assert pq.requirements(q, "Acme WH-1000XM5 Negro", strict=True) == "condition_unconfirmed"
    assert not pq.requirements(q, "Acme WH-1000XM5 Negro nuevo", strict=True)


def test_capacity_and_type():
    q = "Acme Ultra 128 GB SDXC UHS-I"
    assert sh.matches("Acme Ultra SDXC 128GB UHS-1", [q], False)
    for title in (
        "Acme Ultra micro SDXC 128GB UHS-I",
        "Acme Ultra SDXC 128 GB UHS-II",
        "Acme Ultra SDXC 1280GB UHS-I",
    ):
        assert not sh.matches(title, [q], False)


def test_options_never_inferred_in_quote():
    a = args("Acme Z99 2 TB sin disipador")
    title = "Acme Z99 2TB"
    url = "https://store.example/test"
    q = dict(
        url=url,
        title=title,
        price=10,
        shipping=1,
        fees=0,
        total=11,
        method="home",
        postcode="28001",
        country="ES",
        currency="EUR",
        quantity=1,
        state="quoted",
    )
    check = lambda s: sh.check_quote({"url": url}, dict(q, title=title + s), a, sh.intent(a))
    assert check("")["state"] == "pending"
    assert check(" con disipador")["state"] == "excluded"
    assert check(" sin disipador")["total"] == 11


def test_ambiguous_size_and_destination():
    assert pq.requirements("Acme 2 TB", "Acme 1 TB / 2 TB", strict=True) == "variant_unconfirmed"
    assert not pq.requirements("Acme con envío a 12345 La Plata", "Acme", strict=True)
    with pytest.raises(sh.TantalusError):
        pq.isbn("ISBN-13: 12345")


@pytest.mark.parametrize(
    "query, title, state",
    [
        ("Acme X15 negro nuevo", "Acme X15 negro como nuevo", "excluded"),
        ("Acme X15 negro nuevo", "Acme X15 negro casi nuevo", "excluded"),
        ("Acme X15 negro nuevo", "Acme X15 negro no nuevo", "excluded"),
        ("Acme X15 en español 2 TB", "Acme X15 en español", "pending"),
        ("Acme 15 128GB negro nuevo", "Acme 15 Pro Max 128GB negro nuevo", "excluded"),
        ("Acme 15 Pro 128GB", "Acme 15 Pro Max 128GB", "excluded"),
        ("Acme 15 128GB", "Acme 15+ 128GB", "excluded"),
        ("Acme 15 Pro Max 128GB", "Acme 15 Pro Max 128 GB", "quoted"),
    ],
)
def test_exact_cart_model(query, title, state):
    a = args(query)
    url = "https://store.example/test"
    q = dict(
        url=url,
        title=title,
        price=10,
        shipping=1,
        fees=0,
        total=11,
        method="home",
        postcode="28001",
        country="ES",
        currency="EUR",
        quantity=1,
        state="quoted",
    )
    assert sh.check_quote({"url": url}, q, a, sh.intent(a))["state"] == state


def test_isbn_and_checksum():
    assert pq.isbn("ISBN 0-306-40615-2") == "9780306406157"
    assert pq.isbn("ISBN-13: 978-0-306-40615-7") == "9780306406157"
    assert pq.isbn("9780306406157") == "9780306406157"
    assert sh.matches("Original ISBN 978-0-306-40615-7", ["9780306406157"], False)
    with pytest.raises(sh.TantalusError):
        sh.intent(args("ISBN 9780306406158"))


def test_indexed_floor_not_a_quote(monkeypatch):
    hits = [
        dict(title=s + " desde 19,90 €", url="https://www.idealo.es/precios/" + str(i))
        for i, s in enumerate(
            (
                "Island - El juego básico",
                "Island: Nuevos horizontes",
                "Island - Juego de cartas",
                "Island Plus",
            )
        )
    ]
    monkeypatch.setattr(sh, "compare", lambda *_: dict(offers=[]))
    monkeypatch.setattr(sh, "magellan", lambda tool, _: dict(hits=hits) if tool == "discover" else {})
    r = sh.research(None, args("Island juego de mesa en español edición básica"))
    floors = [x for x in r["market"] if x.get("state") == "indexed"]
    assert len(floors) == 1 and floors[0]["price"] == 19.9 and not r["best"]
    assert not pq.indexed(dict(hits[0], url="https://www.idealo.es.fake/"))
    assert not pq.indexed(dict(hits[0], title="Island envío 5,00 €"))


def test_multiple_page_options(monkeypatch):
    url = "https://store.example/acme"
    a = args("Acme Z99").model_copy(update={"search": False, "urls": [url]})
    monkeypatch.setattr(sh, "magellan", lambda *_: dict(reason="unsupported_store"))
    offers = [
        SimpleNamespace(availability="IN_STOCK", title=t, currency="EUR", price=p)
        for t, p in [("Acme Z99", 9.99), ("Acme Z99", 0), ("Acme Z89", 8)]
    ]
    monkeypatch.setattr(sh, "inspect", lambda *_: (SimpleNamespace(offers=offers), ""))
    v = sh.research(None, a)
    assert not v["best"] and v["offers"][0]["price_options"] == [9.99]


@pytest.mark.parametrize("title,expected", [
    ("Island Básico (ES)", "quoted"),
    ("Island juego base en español", "quoted"),
    ("Island básico español extensión", "excluded"),
    ("Island juego base inglés", "excluded"),
    ("Island juego base", "pending"),
    ("Island castellano", "pending"),
    ("Island Junior español", "excluded"),
])
def test_board_language_and_edition(title, expected):
    a = args("Island juego de mesa básico castellano")
    terms, _, langs, _ = sh.intent(a)
    assert pq.core(terms[0]) == "island" and langs == {"es"}
    assert sh.store_queries(terms, False, "")[0] == '"island" juego de mesa'
    url = "https://shop.example/game"
    q = dict(url=url, title=title, price=10, shipping=2, fees=0, total=12, method="home",
             postcode=a.postcode, country="ES", currency="EUR", quantity=1, state="quoted")
    assert sh.check_quote({"url": url}, q, a, sh.intent(a))["state"] == expected


@pytest.mark.parametrize("title,ok", [
    ("Acme granos de café 1 kilo", True),
    ("Acme en granos 1000 gramos", True),
    ("Acme whole beans 1 kg", True),
    ("Acme grano molido 1000g", False),
    ("Acme café molido 1 kg", False),
    ("Acme 2 x 1 kg en grano", False),
    ("Acme en grano 1 kg x 2", False),
    ("Acme en grano 500g", False),
    ("Acme en grano 1kg / 2kg", False),
])
def test_weight_and_form(title, ok):
    a = args("Acme en grano 1 kg")
    names = sh.intent(a)[0]
    assert "1 kg" in sh.store_queries(names, False, "")[0]
    verified = sh.matches(title, names, False) and not pq.requirements(a.query, title, strict=True)
    assert verified == ok

@pytest.mark.parametrize("query,title", [
    ("Island juego de mesa básico castellano", "Island Navegantes requiere juego base español"),
    ("Island juego de mesa básico castellano", "Island Navegantes necesita el juego base español"),
    ("Island juego base en español", "Island sin el juego base español"),
    ("Island base game", "Island Expansion requires base game"),
    ("Acme en grano 1 kg", "Acme en grano 2 × 1 kg"),
    ("Acme en grano 1 kg", "Acme en grano 1 kg × 3"),
    ("Acme en grano 1 kg", "Acme granos de café 2×1 kilo"),
    ("Acme en grano 1 kg", "Acme en grano 1000 gramos ✕ 2"),
])
def test_unrelated_cart_cannot_win(monkeypatch, query, title):
    url = "https://shop.example/item"
    request = args(query).model_copy(update=dict(search=False, market=False, urls=[url]))
    quote = dict(url=url, title=title, price=10, shipping=2, fees=0, total=12, method="home",
                 postcode=request.postcode, country="ES", currency="EUR", quantity=1, state="quoted")
    monkeypatch.setattr(sh, "magellan", lambda *_: quote)
    result = sh.research(None, request)
    assert not result["best"] and result["offers"][0]["state"] == "excluded"
