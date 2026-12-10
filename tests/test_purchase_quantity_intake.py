from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_revised_family_order_updates_quantities_and_preserves_receipt_and_source(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        path = "/api/shipment-purchase-lines"
        origin = {"uri": "hoard://cookhoard/list/sample", "locator": "order:sample", "revision": "1"}
        order = {"v": 1, "request_id": "initial-order", "flow_id": "sample-order", "origin": origin,
                 "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"currency": "EUR", "order_ref": "QA order", "lines": [{"line_id": "apples", "quantity": 4,
                     "unit": "kg", "item": {"uri": "hoard://cookhoard/item/sample", "revision": "1"}}]}}
        tracked = client.post(path, json=order).raise_for_status().json()
        shipment = tracked["result"]["uri"].rsplit("/", 1)[-1]
        client.post("/api/shipment-purchase-receipts", json={"shipment": shipment, "request_id": "receipt",
                    "lines": [{"line_id": "apples", "quantity": 1.5}]}).raise_for_status()
        client.post("/api/shipment-purchase-quantity", json={"shipment": shipment, "line_id": "apples", "quantity": 2}).raise_for_status()
        revised = {**origin, "revision": "2"}
        order["request_id"] = "revised-order"
        order["origin"] = revised
        order["payload"]["lines"][0]["quantity"] = 0
        corrected = client.post(path, json=order).raise_for_status().json()
        assert corrected["result"]["uri"] == tracked["result"]["uri"]
        assert client.post(path, json=order).raise_for_status().json() == corrected
        [line] = client.get(path, params={"shipment": shipment}).raise_for_status().json()["order"]["lines"]
        assert (line["quantity"], line["received"], line["pending"]) == (0, 1.5, 0)
        first, second = line["activity"]["changes"]
        assert (first["before"], first["after"]) == (4, 2)
        assert (second["before"], second["after"], second["source"]) == (2, 0, revised)
        assert line["activity"]["receipts"][0]["quantity"] == 1.5
