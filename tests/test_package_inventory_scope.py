from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_inventory_batch_from_package_leaves_other_receipts_untouched(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        boxes = [svc.store.create_shipment(label=f"QA box {key}")["id"] for key in ("A", "B")]
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "1"}
        order = {"v": 1, "request_id": "qa-order", "flow_id": "qa-flow", "origin": item,
                 "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA order", "currency": "EUR",
                             "lines": [{"line_id": "qa-oats", "item": item, "quantity": 3, "unit": "kg"}]}}
        shipment = client.post("/api/shipment-purchase-lines", json=order).json()["result"]["uri"].rsplit("/", 1)[-1]
        for package, name, amount in zip(boxes, ("qa-first", "qa-second"), (1.25, 1.75)):
            client.post("/api/shipment-package-plans", json={
                "shipment": shipment, "package": package, "lines": [{"line_id": "qa-oats", "quantity": amount}],
            }).raise_for_status()
            client.post("/api/shipment-package-plans/receive", json={
                "shipment": shipment, "package": package, "request_id": name,
            }).raise_for_status()
        writes = []
        destination = {"uri": "hoard://homehoard/item/sample", "locator": "cell:one", "revision": "2"}

        def receiver(app, tool, args):
            assert (app, tool) == ("homehoard", "receive_delivery_lines")
            writes.append(args)
            return {"ok": True, "result": {"request_id": args["request_id"], "status": "done", "result": destination}}

        monkeypatch.setattr(svc, "_hub_call", receiver)
        body = {"shipment": shipment, "package": boxes[0], "place": {"uri": "hoard://homehoard/place/sample", "revision": "1"}}
        path = "/api/shipment-delivery-inventory/batch"
        result = client.post(path, json=body).raise_for_status().json()
        assert client.post(path, json=body).json() == result
        assert [outcome["receipt"] for outcome in result["items"]] == ["qa-first"]
        [sent] = writes
        assert sent["payload"]["lines"][0]["quantity"] == 1.25
        links = "/api/shipment-receipt-packages"
        assert client.get(links, params={"shipment": boxes[0]}).json()["items"][0]["inventory"] == [destination]
        assert client.get(links, params={"shipment": boxes[1]}).json()["items"][0]["inventory"] == []
