from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from hermes_hoard.family_intake import fam_know


def test_reconciliation_sends_and_recovers_the_actual_supporting_document(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        shipment = svc.store.create_shipment(label="QA order")["id"]
        added = client.post("/api/shipment-purchase-line", json={
            "shipment": shipment, "request_id": "line", "title": "QA cable", "quantity": 2, "unit": "pcs",
        }).json()
        project = {"uri": "hoard://atlas/project/sample", "revision": "1"}
        client.post("/api/shipment-purchase-project", json={"shipment": shipment, "project": project}).raise_for_status()
        line = added["details"]["line"]["line_id"]
        client.post("/api/shipment-purchase-receipts", json={
            "shipment": shipment, "request_id": "receipt", "lines": [{"line_id": line, "quantity": 1}],
        }).raise_for_status()
        document = {"uri": "hoard://kafka/document/sample", "locator": "page:2", "revision": "5"}
        movement = {"uri": "hoard://ledger/tx/sample", "revision": "3"}
        monkeypatch.setattr(fam_know, "get", lambda *a, **k: {"ok": True, "result": {"items": [document]}})
        recorded = {}

        def ledger(app, tool, args):
            assert app == "ledger"
            ident = args["request_id"]
            if tool == "family_delivery_get":
                return {"ok": True, "result": recorded[ident]}
            assert tool == "reconcile_purchase"
            assert args["payload"]["document"] == document
            recorded[ident] = {"status": "done", "request_id": ident, "result": movement, "outputs": [], "details": {}}
            return {"ok": False}

        monkeypatch.setattr(svc, "_hub_call", ledger)
        first = client.post("/api/shipment-delivery-ledger", json={
            "shipment": shipment, "receipt": "receipt", "movement": movement, "payments": {line: 200},
            "document": {"uri": document["uri"]},
        }).json()
        assert first["retryable"]
        resumed = client.post("/api/shipment-transfers", json={"shipment": shipment, "request_id": first["request_id"]}).json()
        assert resumed["result"] == movement
        order = client.get("/api/shipment-purchase-lines", params={"shipment": shipment}).json()["order"]
        [handoff] = list(order["receipts"][0]["handoffs"].values())
        assert handoff["document"] == document and handoff["result"] == movement
