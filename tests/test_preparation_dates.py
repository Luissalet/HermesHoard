from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_preparation_dates_open_the_earliest_pending_task_from_today(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        assert client.put("/api/modules/shipments", json={"enabled": True}).status_code == 200
        svc = app.state.modules["shipments"].app.state.services
        trip = svc.tstore.create_trip(title="Rail sample", start_date="2099-12-01")["id"]
        edit = "/api/trip-preparations"
        client.post(edit, json={"trip": trip, "title": "Collect maps", "due": "2099-11-30"}).raise_for_status()
        listing = client.post(edit, json={"trip": trip, "title": "Print directions", "due": "2001-01-02"}).json()
        first = listing["items"][0]
        assert first["title"] == "Print directions" and listing["overdue"] == 1
        overview = client.get("/api/today/travel").json()["items"][0]
        assert overview["date"] == "2001-01-02" and overview["preparation"] == first["title"]
        assert overview["url"].endswith("&panel=preparations&preparation=" + first["id"])
        updated = client.post(edit, json={"trip": trip, "task": first["id"], "done": True}).json()
        assert updated["next_due"] == "2099-11-30" and updated["overdue"] == 0
        following = client.get("/api/today/travel").json()["items"][0]
        assert following["preparation"] == "Collect maps"
        assert following["url"].endswith("&preparation=" + updated["next_task"])
