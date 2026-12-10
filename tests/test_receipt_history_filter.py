from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_history_combines_search_and_unresolved_transfer_filter(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "1"}
        order = {"v": 1, "request_id": "qa-order", "flow_id": "qa-flow", "origin": item,
                 "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA filter", "currency": "EUR",
                             "lines": [{"line_id": "qa-oats", "item": item, "quantity": 3, "unit": "kg"}]}}
        shipment = client.post("/api/shipment-purchase-lines", json=order).json()["result"]["uri"].rsplit("/", 1)[-1]
        for receipt in ("qa-first", "qa-second"):
            args = {"shipment": shipment, "request_id": receipt, "lines": [{"line_id": "qa-oats", "quantity": 1}]}
            assert client.post("/api/shipment-purchase-receipts", json=args).json()["status"] == "done"

        def receiver(app, tool, args):
            ident = args["request_id"]
            if tool == "family_delivery_get":
                return {"ok": True, "result": {"request_id": ident, "status": "done",
                                               "result": {"uri": "hoard://homehoard/item/sample", "revision": "2"}}}
            return {"ok": True, "result": {"request_id": ident, "status": "pending", "job_id": "qa-job"}}

        monkeypatch.setattr(svc, "_hub_call", receiver)
        place = {"uri": "hoard://homehoard/place/sample", "revision": "1"}
        pending = client.post("/api/shipment-delivery-inventory", json={
            "shipment": shipment, "receipt": "qa-first", "place": place,
        }).json()
        history = "/api/receipts/history"
        assert client.get(history, params={"view": "open", "query": "filter oats"}).json()["count"] == 1
        assert client.get(history, params={"view": "open", "query": "unmatched"}).json()["count"] == 0
        client.post("/api/shipment-transfers", json={"shipment": shipment, "request_id": pending["request_id"]}).raise_for_status()
        assert client.get(history, params={"view": "open"}).json()["count"] == 0
        [confirmed] = client.get(history, params={"view": "confirmed"}).json()["items"]
        assert confirmed["receipt"] == "qa-first"
