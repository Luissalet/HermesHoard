from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_board_filters_open_tasks_across_trips_and_reflects_completion(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        first = svc.tstore.create_trip(title="QA city")["id"]
        second = svc.tstore.create_trip(title="QA rail")["id"]
        archived = svc.tstore.create_trip(title="QA archive", history_only=True)["id"]
        edit = "/api/trip-preparations"
        overdue = client.post(edit, json={"trip": first, "title": "QA map", "due": "2001-12-01"}).json()["items"][0]
        client.post(edit, json={"trip": second, "title": "QA passport", "due": "2099-12-01"}).raise_for_status()
        client.post(edit, json={"trip": second, "title": "QA bags"}).raise_for_status()
        client.post(edit, json={"trip": archived, "title": "QA archived"}).raise_for_status()
        endpoint = "/api/preparations/board"
        page = client.get(endpoint, params={"limit": 1, "offset": 1}).json()
        assert page["count"] == 3 and page["items"][0]["title"] == "QA passport"
        result = client.get(endpoint, params={"view": "overdue"}).json()
        [notice] = result["items"]
        assert notice["trip_title"] == "QA city" and notice["url"].endswith("&preparation=" + overdue["id"])
        client.post(edit, json={"trip": first, "task": overdue["id"], "done": True}).raise_for_status()
        assert client.get(endpoint, params={"view": "overdue"}).json()["items"] == []
