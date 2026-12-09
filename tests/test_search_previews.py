from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_search_counts_every_match_before_filtering_the_preview_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        assert client.put("/api/modules/shipments", json={"enabled": True}).status_code == 200
        svc = app.state.modules["shipments"].app.state.services
        for n in range(26):
            svc.store.create_shipment(item=f"Aurora parcel {n}", merchant="Test shop")
        trip = svc.tstore.create_trip(title="Aurora journey", destination="Sample town", start_date="2099-12-01")
        result = client.get("/api/search", params={"query": "Aurora"}).json()
        assert len(result["items"]) == 24 and result["count"] == 27
        assert result["counts"] == {"shipment": 26, "trip": 1}
        filtered = client.get("/api/search", params={"query": "Aurora", "kind": "trip"}).json()
        assert filtered["count"] == 1 and filtered["counts"] == result["counts"]
        [item] = filtered["items"]
        assert item["uri"] == f"hoard://hermes/trip/{trip['id']}"
        assert item["preview"] == {"context": "Sample town", "date": "2099-12-01"}
