from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from hermes_hoard.family_intake import fam_know


def test_inventory_batch_reuses_partial_receipt_ids_and_skips_another_location(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "1"}
        order = {"v": 1, "request_id": "qa-order", "flow_id": "qa-flow", "origin": item,
                 "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA batch", "currency": "EUR",
                             "lines": [{"line_id": "qa", "item": item, "quantity": 3, "unit": "kg"}]}}
        shipment = client.post("/api/shipment-purchase-lines", json=order).json()["result"]["uri"].rsplit("/", 1)[-1]
        for receipt, quantity in (("qa-one", 0.75), ("qa-two", 1.0), ("qa-three", 1.25)):
            args = {"shipment": shipment, "request_id": receipt, "lines": [{"line_id": "qa", "quantity": quantity}]}
            assert client.post("/api/shipment-purchase-receipts", json=args).json()["status"] == "done"

        writes = []
        replies = {}

        def receiver(app, tool, args):
            ident = args["request_id"]
            if tool == "family_delivery_get":
                return {"ok": True, "result": replies[ident]}
            writes.append(args)
            replies[ident] = {"request_id": ident, "status": "done",
                              "result": {"uri": f"hoard://homehoard/item/qa-{len(writes)}", "revision": "2"}}
            answer = {"request_id": ident, "status": "pending", "job_id": "qa-job"} if len(writes) == 3 else replies[ident]
            return {"ok": True, "result": answer}

        monkeypatch.setattr(svc, "_hub_call", receiver)
        already_sent = {"shipment": shipment, "receipt": "qa-one",
                        "place": {"uri": "hoard://homehoard/place/qa-one", "revision": "1"}}
        client.post("/api/shipment-delivery-inventory", json=already_sent).raise_for_status()
        resolved = {"uri": "hoard://homehoard/place/qa-two", "locator": "shelf:qa", "revision": "1"}
        monkeypatch.setattr(fam_know, "get", lambda *args, **kwargs: {"result": {"items": [resolved]}})
        body = {"shipment": shipment, "place": {"uri": resolved["uri"]}}
        path = "/api/shipment-delivery-inventory/batch"
        first = client.post(path, json=body).raise_for_status().json()
        assert first["counts"] == {"done": 1, "pending": 1, "failed": 0, "skipped": 1}
        second = client.post(path, json={**body, "place": resolved}).raise_for_status().json()
        assert second["counts"] == {"done": 2, "pending": 0, "failed": 0, "skipped": 1}
        assert [(entry["origin"]["locator"], entry["payload"]["lines"][0]["quantity"]) for entry in writes] == [
            ("receipt:qa-one", 0.75), ("receipt:qa-two", 1.0), ("receipt:qa-three", 1.25),
        ]
        for confirmed in second["items"][1:]:
            assert confirmed["result"] == replies[confirmed["request_id"]]["result"]
