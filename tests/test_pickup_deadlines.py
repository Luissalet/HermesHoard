from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from phileas_hoard.model import AVAILABLE_FOR_PICKUP


def test_updating_the_pickup_date_preserves_its_linked_deadline(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    deadlines = {}

    def paperwork(app, tool, args):
        assert (app, tool) == ("kafka", "deadline_add")
        key = (args["source"], args["external_key"])
        old = deadlines.get(key)
        ident = old["id"] if old else "sample"
        deadlines[key] = {**args, "id": ident}
        return {"ok": True, "result": {"deadline_id": ident}}

    with TestClient(app, base_url="http://localhost:5221") as client:
        assert client.put("/api/modules/shipments", json={"enabled": True}).status_code == 200
        svc = app.state.modules["shipments"].app.state.services
        monkeypatch.setattr(svc, "_hub_call", paperwork)
        parcel = svc.store.create_shipment(item="Aurora test", status=AVAILABLE_FOR_PICKUP, pickup_deadline="2099-12-01")
        payload = {"shipment": parcel["id"]}
        first = client.post("/api/shipment-pickup-deadlines", json=payload).json()
        svc.store.update_shipment(parcel["id"], pickup_deadline="2099-12-02")
        updated = client.post("/api/agent/call", headers={"Authorization": "Bearer " + app.state.token},
                              json={"name": "shipment_pickup_deadline_save", "arguments": payload}).json()
        assert first["uri"] == updated["uri"] == "hoard://kafka/deadline/sample"
        assert updated["date"] == "2099-12-02"
        [deadline] = deadlines.values()
        assert deadline["due"] == updated["date"] and deadline["source_ref"] == f"hoard://hermes/shipment/{parcel['id']}"
        assert svc.detail(parcel["id"])["shipment"]["pickup_deadline_ref"] == updated
