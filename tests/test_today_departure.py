from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_today_opens_near_departure_reminders_until_they_are_completed(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        now = datetime.fromtimestamp(svc.clock(), tz=timezone.utc)
        path = "/api/segment-departure-plan"

        def create(name, hours):
            ident = svc.tstore.create_segment(kind="train", number=name)["id"]
            start = (now + timedelta(hours=hours)).isoformat()
            client.post(path, json={"segment": ident, "start": start}).raise_for_status()
            return ident, start

        expired, _ = create("QA0", -25)
        overdue, overdue_time = create("QA1", -1)
        upcoming, upcoming_time = create("QA2", 1)
        distant, _ = create("QA3", 25)

        def reminders():
            section = client.get("/api/today/travel").raise_for_status().json()
            assert section["state"] == "ready"
            return [item for item in section["items"] if item["reason"] == "departure_plan"]

        first, second = reminders()
        assert (first["url"], first["starts_at"], first["overdue"]) == (
            f"/shipments/#/tramo/{overdue}?from=family&panel=departure-plan", overdue_time, True,
        )
        assert (second["uri"], second["starts_at"], second["overdue"]) == (
            f"hoard://hermes/segment/{upcoming}", upcoming_time, False,
        )
        assert not any(item["uri"].endswith((expired, distant)) for item in (first, second))
        client.post(path, json={"segment": overdue, "state": "done"}).raise_for_status()
        assert reminders() == [second]
