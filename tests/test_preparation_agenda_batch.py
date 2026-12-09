from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_agenda_batch_sends_open_dated_tasks_and_recovers_pending_milestones(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        trip = svc.tstore.create_trip(title="QA city")["id"]
        endpoint = "/api/trip-preparations"
        for item in ({"title": "QA map", "due": "2099-12-01"}, {"title": "QA passport", "due": "2099-12-02"},
                     {"title": "QA packing"}, {"title": "QA completed", "due": "2099-12-03", "done": True}):
            client.post(endpoint, json={"trip": trip, **item}).raise_for_status()
        received = {}
        writes = []

        def agenda(app, operation, args):
            ident = args["request_id"]
            if operation == "family_delivery_get":
                return {"ok": True, "result": received[ident]}
            assert (app, operation) == ("people", "agenda_put_milestone")
            writes.append(args)
            ref = {"uri": f"hoard://people/reminder/{len(writes)}", "revision": "1"}
            received[ident] = {"status": "done", "request_id": ident, "result": ref, "outputs": [], "details": {}}
            result = received[ident] if len(writes) == 1 else {"status": "pending", "request_id": ident, "job_id": "qa-job"}
            return {"ok": True, "result": result}

        monkeypatch.setattr(svc, "_hub_call", agenda)
        path = "/api/trip-preparation-agenda/batch"
        first = client.post(path, json={"trip": trip, "project": {"uri": "hoard://atlas/project/example", "revision": "2"}}).json()
        assert first["counts"] == {"done": 1, "pending": 1, "failed": 0}
        second = client.post(path, json={"trip": trip}).json()
        assert second["counts"] == {"done": 2, "pending": 0, "failed": 0}
        assert [call["payload"]["caption"] for call in writes] == ["QA map", "QA passport"]
        assert second["items"][0]["result"] == first["items"][0]["result"]
        assert second["items"][1]["request_id"] == first["items"][1]["request_id"]
