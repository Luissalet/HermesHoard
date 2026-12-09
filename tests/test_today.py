from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from phileas_hoard.model import AVAILABLE_FOR_PICKUP
from tantalus_hoard.model import IN_STOCK


def test_today_projects_the_three_areas_to_exact_destinations(tmp_path, monkeypatch):
    for module in ("PHILEAS", "TANTALUS"):
        monkeypatch.setenv(module + "_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        assert client.get("/api/today/products").json()["state"] == "off"
        for module in ("shipments", "products"):
            assert client.put(f"/api/modules/{module}", json={"enabled": True}).status_code == 200
        svc = app.state.modules["shipments"].app.state.services
        parcel = svc.store.create_shipment(item="Aurora lamp", status=AVAILABLE_FOR_PICKUP)
        trip = svc.tstore.create_trip(title="Blue train trip", start_date="2099-01-02")
        store = app.state.modules["products"].app.state.services.store
        watcher = store.create_watcher(name="Aurora lamp", mode="availability", config={})
        target = store.create_target(watcher["id"], "https://shop.invalid/aurora", label="Aurora lamp")
        store.update_target(target["id"], last_state=IN_STOCK)
        store.add_event({"type": "RESTOCK", "title": "Lamp back in stock", "target_id": target["id"], "watcher_id": watcher["id"]})
        reply = client.post("/api/agent/call", headers={"Authorization": "Bearer " + app.state.token},
                            json={"name": "hermes_today"}).json()
        assert reply["shipments"]["items"][0]["uri"] == f"hoard://hermes/shipment/{parcel['id']}"
        assert reply["shipments"]["items"][0]["reason"] == "pickup"
        assert reply["travel"]["items"][0]["uri"] == f"hoard://hermes/trip/{trip['id']}"
        assert reply["products"]["items"][0]["uri"] == f"hoard://hermes/target/{target['id']}"
