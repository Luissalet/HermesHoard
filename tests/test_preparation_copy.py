from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_trip_preparations_copy_reopens_tasks_and_aligns_dates_once(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        old = svc.tstore.create_trip(title="QA source", start_date="2099-12-10")["id"]
        new = svc.tstore.create_trip(title="QA trip", start_date="2100-01-03")["id"]
        client.post("/api/trip-preparations", json={"trip": old, "title": "QA packing", "due": "2099-12-08", "done": True}).raise_for_status()
        client.post("/api/trip-preparations", json={"trip": old, "title": "QA checklist"}).raise_for_status()
        options = client.get(f"/api/trips/{new}/preparation-sources").json()
        assert options["items"] == [{"trip": old, "title": "QA source", "start": "2099-12-10", "count": 2}]
        request = {"trip": new, "source": old}
        result = client.post("/api/trip-preparations/copy", json=request).json()
        assert result["copied"] == 2 and result["pending"] == 2
        packing, checklist = result["items"]
        assert packing["due"] == "2100-01-01" and not packing["done"]
        assert "due" not in checklist
        repeat = client.post("/api/trip-preparations/copy", json=request).json()
        assert repeat["copied"] == 0 and repeat["items"] == result["items"]
