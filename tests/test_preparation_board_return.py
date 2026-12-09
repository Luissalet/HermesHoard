from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_board_return_finds_task_page_and_clamps_after_completion(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        trip = svc.tstore.create_trip(title="QA hiking")["id"]
        edit = "/api/trip-preparations"
        client.post(edit, json={"trip": trip, "title": "QA map", "due": "2001-12-01"}).raise_for_status()
        tasks = client.post(edit, json={"trip": trip, "title": "QA boots", "due": "2001-12-02"}).json()["items"]
        task = next(item["id"] for item in tasks if item["title"] == "QA boots")
        endpoint = "/api/preparations/board"
        params = {"view": "overdue", "limit": 1, "trip": trip, "task": task}
        result = client.get(endpoint, params=params).json()
        assert result["offset"] == 1 and result["items"][0]["task"] == task
        client.post(edit, json={"trip": trip, "task": task, "done": True}).raise_for_status()
        result = client.get(endpoint, params={**params, "offset": 1}).json()
        assert result["offset"] == 0 and result["items"][0]["title"] == "QA map"
