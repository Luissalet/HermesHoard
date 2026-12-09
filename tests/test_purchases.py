from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_purchase_becomes_a_linked_shipment_and_can_be_retried(tmp_path, monkeypatch):
    for module in ("PHILEAS", "TANTALUS"):
        monkeypatch.setenv(module + "_OFFLINE", "1")
        monkeypatch.setenv(module + "_BROWSER", "0")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        for module in ("products", "shipments"):
            assert client.put(f"/api/modules/{module}", json={"enabled": True}).status_code == 200
        products = app.state.modules["products"].app.state.services.store
        watcher = products.create_watcher(name="Aurora test", mode="availability", config={})
        target = products.create_target(watcher["id"], "https://shop.invalid/aurora", label="Aurora lamp", retailer="Test shop")
        origin = f"hoard://hermes/target/{target['id']}"
        endpoint = "/api/purchases/shipment"

        preview = client.get(endpoint, params={"source": origin}).json()
        assert preview["item"] == "Aurora lamp" and preview["merchant"] == "Test shop"
        first = client.post(endpoint, json={"source": origin}).json()
        assert first["created"] is True
        tracking = {"source": origin, "tracking_number": "1Z999AA10123456784"}
        reply = client.post("/api/agent/call", headers={"Authorization": "Bearer " + app.state.token},
                            json={"name": "shipment_from_purchase", "arguments": tracking})
        assert reply.status_code == 200
        second = reply.json()
        assert second["created"] is False and second["shipment_id"] == first["shipment_id"]
        ident = second["shipment_id"]
        assert second["uri"] == f"hoard://hermes/shipment/{ident}"
        assert client.get(f"/api/purchases/origins/{ident}").json() == {"sources": [origin]}
        store = app.state.modules["shipments"].app.state.services.store
        row = store.shipment(ident)
        assert row["merchant_url"] == "https://shop.invalid/aurora"
        assert row["tracking_number"] == tracking["tracking_number"]
        assert len(store.shipments()) == 1
