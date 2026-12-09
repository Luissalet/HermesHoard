from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from hermes_hoard.family_intake import fam_know


def test_trip_family_source_is_searchable_and_saved_once_until_removed(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    record = {"uri": "hoard://kafka/document/demo", "title": "QA map"}
    monkeypatch.setattr(fam_know, "recall", lambda *a, **k: {"ok": True, "result": {"hits": [record, record]}})
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        trip = svc.tstore.create_trip(title="QA island trip", extra={"budget_cents": 1000})["id"]
        response = client.get("/api/trip-family-search", params={"query": "QA map"})
        assert response.json()["items"] == [record]
        endpoint = "/api/trip-family-sources"
        args = {"trip": trip, "source": record["uri"], "title": record["title"]}
        assert client.post(endpoint, json=args).json()["items"] == [record]
        assert client.post(endpoint, json={**args, "title": ""}).json()["items"] == [record]
        assert svc.travel.trip_detail(trip)["family_sources"] == [record]
        assert client.post(endpoint, json={**args, "remove": True}).json()["items"] == []
        assert svc.tstore.trip(trip)["extra"]["budget_cents"] == 1000
