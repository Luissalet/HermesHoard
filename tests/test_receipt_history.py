from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_history_finds_both_partial_receipts_after_order_is_complete(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        shipment = store.create_shipment(label="QA order", order_ref="QA42")["id"]
        added = client.post("/api/shipment-purchase-line", json={
            "shipment": shipment, "request_id": "qa-line", "title": "QA cable", "quantity": 3, "unit": "m",
        }).raise_for_status().json()
        line = added["details"]["line"]["line_id"]
        endpoint = "/api/shipment-purchase-receipts"
        for receipt, quantity in (("qa-first", 1.25), ("qa-second", 1.75)):
            body = {"shipment": shipment, "request_id": receipt, "lines": [{"line_id": line, "quantity": quantity}]}
            reply = client.post(endpoint, json=body).raise_for_status().json()
            assert client.post(endpoint, json=body).json() == reply
        store.update_shipment(shipment, archived=1)
        query = {"query": "qa42 Cable", "limit": 1}
        history = client.get("/api/receipts/history", params=query).json()
        assert history["count"] == 2 and history["items"][0]["receipt"] == "qa-second"
        [first] = client.get("/api/receipts/history", params={**query, "offset": 1}).json()["items"]
        assert first["lines"][0]["quantity"] == 1.25
        assert first["url"].endswith("&panel=purchase-lines&receipt=qa-first")
