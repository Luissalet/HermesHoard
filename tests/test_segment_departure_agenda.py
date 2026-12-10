from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_departure_reminder_reuses_trip_project_and_accepts_agenda_changes(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        project = {"uri": "hoard://atlas/project/example", "revision": "1"}
        trip = svc.tstore.create_trip(title="QA trip", extra={"preparation_agenda_context": {
            "scope": {"sphere": "personal"}, "project": project, "flow_id": "preparations:example",
        }})
        segment = svc.tstore.create_segment(kind="train", trip_id=trip["id"], dep_local="2099-12-10T09:30")["id"]
        client.post("/api/segment-departure-plan", json={"segment": segment, "start": "2099-12-10T08:30:00+01:00"}).raise_for_status()
        milestone = {"uri": "hoard://people/reminder/example", "locator": "milestone:part", "revision": "2"}
        calls = []

        def agenda(app, operation, args):
            assert (app, operation) == ("people", "agenda_put_milestone")
            calls.append(args)
            return {"ok": True, "result": {"status": "done", "request_id": args["request_id"], "result": milestone}}

        monkeypatch.setattr(svc, "_hub_call", agenda)
        path = "/api/segment-departure-agenda"
        assert client.post(path, json={"segment": segment}).json()["result"] == milestone
        assert client.post(path, json={"segment": segment}).json()["result"] == milestone
        [sent] = calls
        assert sent["project"] == project
        assert sent["origin"]["locator"] == sent["payload"]["key"] == "departure-plan"
        inbound = {"v": 1, "request_id": "edited-reminder", "flow_id": sent["flow_id"], "origin": milestone,
                   "scope": sent["scope"], "project": project,
                   "payload": {"key": "departure-plan", "original": sent["origin"], "state": "done",
                               "start": "2099-12-10T08:15:00+01:00"}}
        result = client.post(path + "/change", json=inbound).json()
        assert result["status"] == "done"
        assert client.post(path + "/change", json=inbound).json() == result
        assert result["result"]["uri"] == sent["origin"]["uri"]
        assert result["result"]["locator"] == sent["origin"]["locator"]
        row = svc.tstore.segment(segment)
        assert row["dep_local"] == "2099-12-10T09:30"
        assert row["extra"]["departure_plan"]["start"] == "2099-12-10T07:15:00+00:00"
        assert row["extra"]["departure_plan"]["state"] == "done"
        assert len(calls) == 1
