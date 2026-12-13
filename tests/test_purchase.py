import pytest
from tantalus_hoard import shopping as sh, product_query as pq, purchase

URL = "https://shop.example/p"


def options(query, **extra):
    return sh.ResearchArgs(
        query=query, postcode="28001", province="Madrid", urls=[URL], search=False, **extra
    )


@pytest.mark.parametrize(
    "wording,price,inclusive",
    [
        ("por menos de 99,90 €", 99.9, False),
        ("for under €300", 300, False),
        ("hasta 1.100,20 euros", 1100.2, True),
        ("at most EUR 50", 50, True),
        ("como máximo 80 EUR", 80, True),
        ("≤ 200 €", 200, True),
    ],
)
def test_maximum(wording, price, inclusive):
    term, limit = purchase.spending("Acme X15 " + wording)
    assert term.strip() == "Acme X15"
    assert limit == dict(currency="EUR", amount=price, inclusive=inclusive)
    assert purchase.within_budget(price, limit) is inclusive
    assert purchase.within_budget(price - 0.01, limit)


def test_no_implicit_currency_or_capacity():
    for q in ["Under Armour 41", "Acme T7 2TB", "Acme Max 99", "Acme up to 140 W", "Case under $99"]:
        assert purchase.spending(q) == (q, None)
    assert purchase.spending("Acme hasta 90 euros", 80)[1]["amount"] == 80
    with pytest.raises(sh.TantalusError):
        purchase.spending("Acme hasta 0 euros")
    with pytest.raises(sh.TantalusError):
        purchase.spending("Acme", 4.125)


def test_charges_count(monkeypatch):
    def call(tool, args):
        return dict(
            state="quoted",
            url=URL,
            title="Acme Z99",
            price=20,
            shipping=3,
            fees=2,
            total=25,
            method="Home",
            postcode="28001",
            country="ES",
            quantity=1,
            currency="EUR",
        )

    monkeypatch.setattr(sh, "magellan", call)
    v = sh.research(None, options("Acme Z99 por menos de 25 €"))
    assert not v["best"] and v["over_budget_count"] == 1 and not v["offers"][0]["within_budget"]
    assert v["offers"][0]["total"] == 25
    assert sh.research(None, options("Acme Z99 hasta 25 €"))["best"]["total"] == 25
    assert not sh.research(None, options("Acme Z99 under €30", max_total_eur=24))["best"]


def test_product_not_parentheses():
    names = sh.intent(options("Acme T7 Shield (2 TB) negro"))[0]
    assert len(names) == 1
    assert sh.matches("Acme T7 Shield black 2TB", names, False)
    for title in ["Other 2TB", "Otro negro", "Acme T7 Shield 1TB negro"]:
        assert not sh.matches(title, names, False)
    a = options(
        "Where can I buy the black Acme WH-1000XM5 headphones for under €300 with shipping to Madrid?"
    )
    assert sh.matches("Acme WH1000XM5 negro", sh.intent(a)[0], False)
    assert pq.requirements(a.query, "Acme WH1000XM5 plata", strict=True) == "wrong_variant"


def test_title_and_code_are_conjunctive():
    a = options("¿Cuánto cuesta el libro La isla ISBN 9780306406157 con envío a Madrid?")
    names = sh.intent(a)[0]
    assert sh.matches("La isla, isbn 9780306406157", names, False)
    assert not sh.matches("Otra historia 9780306406157", names, False)
    assert not sh.matches("La isla", names, False)
    with pytest.raises(sh.TantalusError):
        sh.intent(options("La isla ISBN 9780306406158"))


@pytest.mark.parametrize(
    "request_text,evidence",
    [
        ("Acme 16GB sin publicidad", "Acme 16 GB con anuncios"),
        ("Acme 16GB sin publicidad", "Acme 16 GB"),
        ("Acme 2 consola sin juego", "Acme 2 pack"),
        ("Acme 2 consola sin juego", "Acme 2"),
        ("Acme OG talla 42", "Acme OG talla 42 1/3"),
        ("Acme OG talla 42", "Acme OG talla 43"),
        ("Acme OG talla 42", "Acme OG"),
        ("Acme Q8 Max+", "Acme Q8 Max"),
        ("Acme 1kg", "Acme 1000g 500g"),
    ],
)
def test_unconfirmed_or_distinct(request_text, evidence):
    assert pq.requirements(request_text, evidence, strict=True)


def test_measure_and_variant():
    assert not pq.requirements("Acme OG talla 42", "Acme OG EU 42", strict=True)
    assert not pq.requirements("Acme Q8 Max+", "Acme Q8 Max Plus", strict=True)
    assert sh.matches("Acme grano 1000g", ["Acme en grano 1 kg"], False)


def test_decimal_weight_and_intervals():
    names = sh.intent(options("Acme grano 1,5 kg"))[0]
    assert sh.matches("Acme grano 1500g", names, False)
    assert not sh.matches("Acme grano 1,5 kg", ["Acme grano 5 kg"], False)
    assert pq.requirements("Acme talla 42", "Acme tallA 42-45", strict=True)


@pytest.mark.parametrize(
    "wording", ["no menos de 50 euros", "no inferior a 50 €", "not under €50", "at least €50"]
)
def test_minimum(wording):
    term, limit = purchase.spending("Acme " + wording)
    assert term.strip() == "Acme" and limit == dict(currency="EUR", minimum=50)
    assert not purchase.within_budget(49.99, limit)
    assert purchase.within_budget(50, limit)
    assert purchase.within_budget(60, limit)


def test_ranges_and_model_suffixes():
    _, limit = purchase.spending("Acme no más de 50 €")
    assert purchase.within_budget(50, limit) and not purchase.within_budget(51, limit)
    with pytest.raises(sh.TantalusError):
        purchase.spending("Acme no menos de 50 €", 45)
    assert pq.requirements("Acme OG talla 42", "Acme OG talla 42 o 43", strict=True)
    assert sh.matches("Acme Q8 Max+", ["Acme Q8 Max Plus"], False)
    assert not pq.requirements("Acme Q8 Max Plus", "Acme Q8 Max+", strict=True)


@pytest.mark.parametrize("wording", ["under €1,099.99", "menos de 1.099,99 €", "under EUR 1099.99"])
def test_grouping(wording):
    term, limit = purchase.spending("Acme " + wording)
    assert term.strip() == "Acme" and limit == dict(currency="EUR", amount=1099.99, inclusive=False)
    assert not purchase.within_budget(1099.99, limit)
