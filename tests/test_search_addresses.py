from urllib.parse import quote

from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_search_resolves_an_exact_address_even_with_a_different_filter(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.tstore
        record = store.create_trip(title="QA island trip", id="sample/reference")
        record_id = quote(record["id"], safe="")
        response = client.get("/api/search", params={"query": f"hoard://phileas/trip/{record_id}", "kind": "shipment"})
        result = response.json()
        [item] = result["items"]
        assert result["direct"] is True and result["count"] == 1
        assert item["uri"] == f"hoard://hermes/trip/{record_id}"
        assert item["url"].endswith(f"/viaje/{record_id}?from=family")
