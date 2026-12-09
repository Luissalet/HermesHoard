from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from tantalus_hoard.model import IN_STOCK, OUT_OF_STOCK


def test_watcher_compares_available_offers_within_each_currency(tmp_path, monkeypatch):
    monkeypatch.setenv("TANTALUS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        assert client.put("/api/modules/products", json={"enabled": True}).status_code == 200
        svc = app.state.modules["products"].app.state.services
        watcher = svc.store.create_watcher(name="QA Lamp", mode="availability", config={})
        for i, (state, value, currency) in enumerate(((IN_STOCK, 12, "EUR"), (IN_STOCK, 9, "EUR"),
                                                      (IN_STOCK, 14, "GBP"), (OUT_OF_STOCK, 2, "EUR"))):
            target = svc.store.create_target(watcher["id"], f"https://shop.invalid/lamp/{i}", label=f"Lamp {i}")
            svc.store.update_target(target["id"], last_state=state, last_price=value, last_currency=currency, last_check_ts=i + 1)
        result = client.post("/products/api/ui/call", json={"name": "watcher_get", "arguments": {"watcher_id": watcher["id"]}})
        assert result.status_code == 200
        best = result.json()["best_prices"]
        assert [(row["currency"], row["price"], row["label"], row["checked_at"]) for row in best] == [
            ("EUR", 9, "Lamp 1", 2), ("GBP", 14, "Lamp 2", 3)]
