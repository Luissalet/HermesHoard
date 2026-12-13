import time
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
import pytest

from tantalus_hoard import shopping as sh, product_query
from tantalus_hoard.offer_batches import OfferBatches
from tantalus_hoard.errors import TantalusError


def test_cumulative_no_repeat(monkeypatch):
    svc = SimpleNamespace(offer_batches=OfferBatches())
    urls = [f"https://shop{i}.example/item" for i in range(3)]
    a = sh.ResearchArgs(query="Camera R100", postcode="28001", province="Madrid", urls=urls,
                        limit=1, search=False, resale=False, market=False, max_total_eur=27)
    calls = []

    def engine(tool, args):
        assert tool == "quote"
        calls.append(args["url"])
        price = [28, 22, 18][urls.index(args["url"])]
        return dict(state="quoted", url=args["url"], price=price, shipping=3, fees=1, total=price+4, method="Home",
                    postcode=a.postcode, country="ES", quantity=1, currency="EUR", title="Camera R100")

    monkeypatch.setattr(sh, "magellan", engine)
    first = sh.research(svc, a)
    assert first["checked"] == 1 and not first["best"] and first["remaining_count"] == 2
    first["offers"][0]["total"] = 1
    second = a.model_copy(update={"continuation": first["continuation"], "limit": 2})
    for changes in ({"city": "Other"}, {"query": "Camera R110"}, {"max_total_eur": 99}, {"urls": []}):
        with pytest.raises(TantalusError):
            sh.research(svc, second.model_copy(update=changes))
    monkeypatch.setattr(sh, "_discover", lambda *_: pytest.fail("rediscovered"))
    final = sh.research(svc, second)
    assert sorted(calls) == urls and final["checked"] == 3 and final["batch_checked"] == 2
    assert final["over_budget_count"] == 1 and final["best"]["total"] == 22
    assert final["continuation"] is None and not final["remaining"]
    with pytest.raises(TantalusError):
        sh.research(svc, second)


def test_cursor_is_single_use(monkeypatch):
    cache = OfferBatches()
    token = cache.save(time.monotonic()+10, b"key", {"test": 1})
    def take(_):
        try:
            return cache.take(token, b"key")[1]
        except TantalusError:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(take, range(2))).count({"test": 1}) == 1
    deadline = time.monotonic()+10
    token = cache.save(deadline, b"key", {})
    monkeypatch.setattr(time, "monotonic", lambda: deadline)
    with pytest.raises(TantalusError):
        cache.take(token, b"key")


@pytest.mark.parametrize("query, title", [
    ("Nintendo Switch 2 (consola) sin juego", "Nintendo Switch 2 Joy-Con 2 desde 45,00 €"),
    ("Nintendo Switch 2", "Mando para Nintendo Switch 2"),
    ("Sony WH-1000XM5", "Almohadillas de recambio para Sony WH-1000XM5"),
    ("iPhone 16", "Cable USB iPhone 16"),
    ("Kindle Paperwhite", "Screen protector Kindle Paperwhite"),
])
def test_accessories(query, title):
    for strict in (True, False):
        assert product_query.requirements(query, title, strict=strict) == "wrong_accessory"


@pytest.mark.parametrize("query, title", [
    ("Joy-Con 2", "Nintendo Switch 2 Joy-Con 2"),
    ("Nintendo Switch 2", "Nintendo Switch 2 con dos Joy-Con 2"),
    ("Auriculares Sony WH-1000XM5", "Sony WH-1000XM5 sin cables"),
    ("iPhone 16", "iPhone 16 con cable incluido"),
    ("Nintendo Switch 2", "Nintendo Switch 2 con mando"),
])
def test_accessory_requested_or_included(query, title):
    assert not product_query.requirements(query, title, strict=True)
