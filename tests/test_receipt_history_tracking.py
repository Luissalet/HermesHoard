from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_receipt_history_searches_tracking_and_keeps_family_status_filter(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        package = svc.store.create_shipment(label="QA box", tracking_number="QA123ABC")["id"]
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "1"}
        order = {"v": 1, "request_id": "qa-order", "flow_id": "qa-flow", "origin": item,
                 "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA order", "currency": "EUR",
                             "lines": [{"line_id": "qa-oats", "item": item, "quantity": 3, "unit": "kg"}]}}
        shipment = client.post("/api/shipment-purchase-lines", json=order).json()["result"]["uri"].rsplit("/", 1)[-1]
        for receipt in ("qa-first", "qa-second"):
            args = {"shipment": shipment, "request_id": receipt, "lines": [{"line_id": "qa-oats", "quantity": 1}]}
            client.post("/api/shipment-purchase-receipts", json=args).raise_for_status()
            args = {"shipment": shipment, "receipt": receipt, "package": package}
            client.post("/api/shipment-receipt-packages", json=args).raise_for_status()

        def receiver(app, tool, args):
            return {"ok": True, "result": {"request_id": args["request_id"], "status": "pending", "job_id": "qa-job"}}

        monkeypatch.setattr(svc, "_hub_call", receiver)
        place = {"uri": "hoard://homehoard/place/sample", "revision": "1"}
        client.post("/api/shipment-delivery-inventory", json={
            "shipment": shipment, "receipt": "qa-first", "place": place,
        }).raise_for_status()
        history = "/api/receipts/history"
        assert client.get(history, params={"query": "qa123abc box"}).json()["count"] == 2
        [result] = client.get(history, params={"query": "qa123abc", "view": "open"}).json()["items"]
        assert result["receipt"] == "qa-first"
        assert result["package"]["tracking_number"] == "QA123ABC"
        assert "/#/envio/" + package in result["package"]["url"]
        svc.store.update_shipment(shipment, tracking_number="QAORDER987")
        client.post("/api/shipment-receipt-packages", json={
            "shipment": shipment, "receipt": "qa-second", "package": "",
        }).raise_for_status()
        original = client.get(history, params={"query": "qaorder987"}).json()["items"]
        [unlinked] = [entry for entry in original if entry["receipt"] == "qa-second"]
        assert unlinked["package"] is None and unlinked["tracking_number"] == "QAORDER987"
