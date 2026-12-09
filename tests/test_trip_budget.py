from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_trip_budget_uses_converted_group_spending_and_can_be_cleared(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        trip = svc.tstore.create_trip(title="QA budget trip", currency="EUR", extra={"keep": True})["id"]
        response = client.post("/api/trip-budget", json={"trip": trip, "amount": 100})
        assert response.json()["budget"] == {"limit": 100, "remaining": 100}
        svc.travel.add_expense(trip, description="QA expense", amount=120, currency="USD", rate=0.9)
        assert svc.travel.expenses_view(trip)["budget"] == {"limit": 100, "remaining": -8}
        response = client.post("/api/trip-budget", json={"trip": trip, "amount": None})
        assert response.json() == {"budget": None, "total": 108, "currency": "EUR"}
        assert svc.tstore.trip(trip)["extra"]["keep"]
