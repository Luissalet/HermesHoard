from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_dated_preparation_opens_an_agenda_milestone_and_applies_its_change(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        trip = svc.tstore.create_trip(title="QA trip", start_date="2099-12-10")["id"]
        row = client.post("/api/trip-preparations", json={"trip": trip, "title": "QA packing", "due": "2099-12-08"}).json()["items"][0]
        client.post("/api/trip-preparations", json={"trip": trip, "title": "QA checklist", "due": "2099-12-09"}).raise_for_status()
        project = {"uri": "hoard://atlas/project/sample", "revision": "1"}
        milestone = {"uri": "hoard://people/reminder/sample", "locator": "reminder:sample", "revision": "2"}
        calls = []

        def agenda(app, operation, args):
            assert (app, operation) == ("people", "agenda_put_milestone")
            calls.append(args)
            return {"ok": True, "result": {"status": "done", "request_id": args["request_id"],
                                           "result": milestone, "outputs": [], "details": {}}}

        monkeypatch.setattr(svc, "_hub_call", agenda)
        path = "/api/trip-preparation-agenda"
        request = {"trip": trip, "task": row["id"], "project": project}
        assert client.post(path, json=request).json()["result"] == milestone
        assert client.post(path, json=request).json()["result"] == milestone
        [sent] = calls
        assert sent["payload"]["key"] == f"preparation:{row['id']}"
        assert sent["payload"]["start"].startswith("2099-12-08")
        inbound = {"v": 1, "request_id": "agenda-edit", "flow_id": sent["flow_id"], "origin": milestone,
                   "scope": sent["scope"], "project": project,
                   "payload": {"key": sent["payload"]["key"], "original": sent["origin"],
                               "state": "cancelled", "start": "2099-12-07T10:00:00+01:00"}}
        changed = client.post(path + "/change", json=inbound).json()
        assert client.post(path + "/change", json=inbound).json() == changed
        assert changed["result"]["uri"] == sent["origin"]["uri"]
        assert changed["result"]["locator"] == sent["origin"]["locator"]
        assert changed["result"]["revision"] != sent["origin"]["revision"]
        check, packing = client.get(f"/api/trips/{trip}/preparations").json()["items"]
        assert check["title"] == "QA checklist" and not check["done"]
        assert (packing["due"], packing["done"], packing["cancelled"]) == ("2099-12-07", True, True)
        assert len(calls) == 1
