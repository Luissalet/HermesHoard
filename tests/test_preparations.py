from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_preparations_persist_and_follow_a_merged_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("PHILEAS_BROWSER", "0")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        assert client.put("/api/modules/shipments", json={"enabled": True}).status_code == 200
        svc = app.state.modules["shipments"].app.state.services
        first = svc.tstore.create_trip(title="First sample journey")
        second = svc.tstore.create_trip(title="Second sample journey", extra={"manual": True})
        edit = "/api/trip-preparations"
        assert client.get(f"/api/trips/{second['id']}/preparations").json()["items"] == []
        created = client.post(edit, json={"trip": second["id"], "title": "Collect the tickets"}).json()
        item = created["items"][0]
        assert created["pending"] == 1 and item["done"] is False
        listing = client.post("/shipments/api/ui/call", json={"name": "trips_list", "arguments": {"filter": "all"}})
        card = next(trip for trip in listing.json()["trips"] if trip["id"] == second["id"])
        assert card["preparations_pending"] == 1
        reply = client.post("/api/agent/call", headers={"Authorization": "Bearer " + app.state.token},
                            json={"name": "trip_preparation_set",
                                  "arguments": {"trip": second["id"], "task": item["id"], "done": True}})
        assert reply.status_code == 200 and reply.json()["pending"] == 0
        response = client.post("/shipments/api/ui/call", json={"name": "trip_update",
                               "arguments": {"trip": first["id"], "merge_from": second["id"], "confirm": True}})
        assert response.status_code == 200 and response.json()["done"] == [f"merged {second['id']}"]
        stored = client.get(f"/api/trips/{first['id']}/preparations").json()
        assert stored["items"] == [{**item, "done": True}]
