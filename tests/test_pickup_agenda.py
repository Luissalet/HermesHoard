from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_pickup_agenda_keeps_its_identity_when_a_date_returns(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        shipment = svc.store.create_shipment(label="QA pickup", pickup_deadline="2099-12-01")["id"]
        project = {"uri": "hoard://atlas/project/sample", "revision": "2"}
        reminder = {"uri": "hoard://people/reminder/sample", "locator": "event:sample", "revision": "1"}
        writes = []

        def agenda(app, operation, args):
            assert (app, operation) == ("people", "agenda_put_milestone")
            writes.append(args)
            return {"ok": True, "result": {"status": "done", "request_id": args["request_id"],
                                           "result": reminder, "outputs": [], "details": {}}}

        monkeypatch.setattr(svc, "_hub_call", agenda)
        path = "/api/shipment-agenda"
        initial = client.post(path, json={"shipment": shipment, "project": project}).json()
        assert initial["result"] == reminder
        assert client.post(path, json={"shipment": shipment}).json() == initial
        [sent] = writes
        assert sent["payload"]["start"].startswith("2099-12-01")
        change = {"v": 1, "request_id": "people-edit", "flow_id": sent["flow_id"], "origin": reminder,
                  "scope": sent["scope"], "project": project,
                  "payload": {"key": sent["payload"]["key"], "original": sent["origin"],
                              "start": "2099-12-04T22:30:00+02:00", "state": "done"}}
        applied = client.post(path + "/change", json=change).json()
        assert applied["result"]["uri"] == sent["origin"]["uri"] and applied["result"]["locator"] == "pickup-agenda"
        assert applied["result"]["revision"] != sent["origin"]["revision"]
        assert client.post(path + "/change", json=change).json() == applied
        assert svc.store.shipment(shipment)["pickup_deadline"] == "2099-12-04"
        assert client.get(path, params={"shipment": shipment}).json()["change"]["state"] == "done"
        assert len(writes) == 1
