from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_departure_reminder_has_its_own_time_and_state(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        booking = "2099-12-10T09:30"
        segment = svc.tstore.create_segment(kind="train", dep_local=booking, extra={"fixture": True})["id"]
        path = "/api/segment-departure-plan"
        reply = client.post(path, json={"segment": segment, "start": "2099-12-10T08:30:00+01:00"})
        assert reply.raise_for_status().json() == {"start": "2099-12-10T07:30:00+00:00", "state": "planned"}
        assert client.post(path, json={"segment": segment, "state": "done"}).raise_for_status().json()["state"] == "done"
        row = svc.tstore.segment(segment)
        assert row["dep_local"] == booking
        assert row["extra"] == {"fixture": True, "departure_plan": {"start": "2099-12-10T07:30:00+00:00", "state": "done"}}
