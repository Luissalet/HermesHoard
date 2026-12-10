from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_history_return_anchors_exact_receipt_and_keeps_filter_after_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "1"}
        order = {"v": 1, "request_id": "qa-order", "flow_id": "qa-flow", "origin": item,
                 "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA apples", "currency": "EUR",
                             "lines": [{"line_id": "qa", "item": item, "quantity": 3, "unit": "kg"}]}}
        shipment = client.post("/api/shipment-purchase-lines", json=order).json()["result"]["uri"].rsplit("/", 1)[-1]

        def receiver(app, tool, args):
            ident = args["request_id"]
            if tool == "family_delivery_get":
                return {"ok": True, "result": {"request_id": ident, "status": "done",
                                               "result": {"uri": "hoard://homehoard/item/sample", "revision": "2"}}}
            return {"ok": True, "result": {"request_id": ident, "status": "pending", "job_id": "qa-job"}}

        monkeypatch.setattr(svc, "_hub_call", receiver)
        transfers = {}
        for receipt in ("qa-first", "qa-second"):
            args = {"shipment": shipment, "request_id": receipt, "lines": [{"line_id": "qa", "quantity": 1}]}
            assert client.post("/api/shipment-purchase-receipts", json=args).json()["status"] == "done"
            place = {"uri": "hoard://homehoard/place/sample", "revision": "1"}
            transfers[receipt] = client.post("/api/shipment-delivery-inventory", json={
                "shipment": shipment, "receipt": receipt, "place": place,
            }).json()["request_id"]

        endpoint = "/api/receipts/history"
        query = {"query": "apples", "view": "open", "limit": 1, "shipment": shipment, "receipt": "qa-first"}
        result = client.get(endpoint, params=query).json()
        assert result["offset"] == 1 and result["items"][0]["receipt"] == "qa-first"
        client.post("/api/shipment-transfers", json={
            "shipment": shipment, "request_id": transfers["qa-first"],
        }).raise_for_status()
        result = client.get(endpoint, params={**query, "offset": 1}).json()
        assert result["offset"] == 0 and result["items"][0]["receipt"] == "qa-second"
