from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_search_ranks_local_records_and_keeps_partial_results(tmp_path, monkeypatch):
    for module in ("PHILEAS", "TANTALUS"):
        monkeypatch.setenv(module + "_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        for module in ("shipments", "products"):
            assert client.put(f"/api/modules/{module}", json={"enabled": True}).status_code == 200
        svc = app.state.modules["shipments"].app.state.services
        parcel = svc.store.create_shipment(item="Aurora test", tracking_number="QA12345678")
        trip = svc.tstore.create_trip(title="Viaje de caf\u00e9")
        products = app.state.modules["products"].app.state.services
        watcher = products.store.create_watcher(name="Caf\u00e9", mode="availability", config={})
        response = client.get("/api/search", params={"query": "CAFE"}).json()
        assert response["count"] == 2
        assert [row["uri"] for row in response["items"]] == [
            f"hoard://hermes/watcher/{watcher['id']}", f"hoard://hermes/trip/{trip['id']}"]
        assert client.put("/api/modules/products", json={"enabled": False}).status_code == 200
        result = client.post("/api/agent/call", headers={"Authorization": "Bearer " + app.state.token},
                             json={"name": "hermes_search", "arguments": {"query": "QA12345678"}}).json()
        assert result["count"] == 1 and result["items"][0]["uri"] == f"hoard://hermes/shipment/{parcel['id']}"
        assert result["modules"] == {"shipments": "ready", "products": "off"}
