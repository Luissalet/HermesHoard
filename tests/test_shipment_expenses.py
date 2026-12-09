from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_shipment_expense_recovers_a_completed_write_after_a_missing_reply(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    entries = {}
    writes = []

    def ledger(module, tool, args):
        assert module == "ledger"
        if tool == "list_entries":
            hit = entries.get(args["tag"])
            return {"ok": True, "result": {"items": [hit] if hit else []}}
        assert tool == "add_entry"
        writes.append(args)
        entries[args["tags"][0]] = {"id": "test entry"}
        return {"ok": False, "status": None, "error": "reply unavailable"}

    with TestClient(app, base_url="http://localhost:5221") as client:
        assert client.put("/api/modules/shipments", json={"enabled": True}).status_code == 200
        svc = app.state.modules["shipments"].app.state.services
        monkeypatch.setattr(svc, "_hub_call", ledger)
        parcel = svc.store.create_shipment(item="Aurora test", merchant="Test shop")
        payload = {"shipment": parcel["id"], "amount": "12,50", "account": "Demo"}
        assert client.post("/api/shipment-expenses", json=payload).status_code == 503
        reply = client.post("/api/agent/call", headers={"Authorization": "Bearer " + app.state.token},
                            json={"name": "shipment_expense_save", "arguments": payload})
        assert reply.status_code == 200
        assert reply.json() == {"uri": "hoard://ledger/tx/test%20entry", "created": False}
        assert client.get(f"/api/shipments/{parcel['id']}/expense").json()["uri"] == reply.json()["uri"]
        assert len(writes) == 1 and writes[0]["amount"] == "12,50" and writes[0]["note"] == "Aurora test"
