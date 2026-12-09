from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_missing_reply_can_be_recovered_from_the_shipment_transfer_list(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        shipment = svc.store.create_shipment(label="QA pickup", pickup_deadline="2099-12-01")["id"]
        calls = []
        remote = {}

        def agenda(app, operation, args):
            assert app == "people"
            calls.append(operation)
            ident = args["request_id"]
            if operation == "agenda_put_milestone":
                remote[ident] = {"status": "done", "request_id": ident, "outputs": [], "details": {},
                                 "result": {"uri": "hoard://people/reminder/sample", "revision": "4"}}
                return {"ok": False}
            return {"ok": True, "result": remote[ident]}

        monkeypatch.setattr(svc, "_hub_call", agenda)
        project = {"uri": "hoard://atlas/project/sample", "revision": "1"}
        first = client.post("/api/shipment-agenda", json={"shipment": shipment, "project": project}).json()
        path = "/api/shipment-transfers"
        [transfer] = client.get(path, params={"shipment": shipment}).json()["items"]
        assert transfer["status"] == "unconfirmed" and transfer["request_id"] == first["request_id"]
        recovered = client.post(path, json={"shipment": shipment, "request_id": transfer["request_id"]}).json()
        assert recovered == remote[transfer["request_id"]]
        assert client.get(path, params={"shipment": shipment}).json()["items"] == []
        assert client.get("/api/shipment-agenda", params={"shipment": shipment}).json()["result"] == recovered["result"]
        assert calls == ["agenda_put_milestone", "family_delivery_get"]
