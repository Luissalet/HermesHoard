from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


ORIGIN = {"uri": "hoard://cookhoard/list/sample", "locator": "list:sample", "revision": "1"}
PROJECT = {"uri": "hoard://atlas/project/sample", "revision": "1"}
ITEM = {"uri": "hoard://cookhoard/item/sample", "locator": "line:a", "revision": "3"}


def test_order_and_two_idempotent_receipts_share_the_same_line(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        order = {"v": 1, "request_id": "order-a", "flow_id": "flow-a", "origin": ORIGIN,
                 "scope": {"sphere": "personal"}, "project": PROJECT,
                 "payload": {"order_ref": "QA order", "currency": "EUR",
                             "lines": [{"line_id": "a", "item": ITEM, "quantity": 3.5, "unit": "kg"}]}}
        path = "/api/shipment-purchase-lines"
        tracked = client.post(path, json=order).json()
        shipment = tracked["result"]["uri"].rsplit("/", 1)[-1]
        assert tracked["result"]["locator"] == "purchase-lines" and tracked["result"]["revision"]
        assert client.post(path, json=order).json() == tracked
        assert client.get("/api/family-deliveries/order-a").json() == tracked
        receipt_path = "/api/shipment-purchase-receipts"
        receipt = {"shipment": shipment, "request_id": "parcel-a", "lines": [{"line_id": "a", "quantity": 1.25}]}
        first = client.post(receipt_path, json=receipt).json()
        assert first["result"]["locator"] == "receipt:parcel-a"
        assert client.post(receipt_path, json=receipt).json() == first
        current = client.get(path, params={"shipment": shipment}).json()["order"]
        assert (current["lines"][0]["received"], current["lines"][0]["pending"]) == (1.25, 2.25)
        assert client.post(receipt_path, json={**receipt, "lines": [{"line_id": "a", "quantity": 2.25}]}).json()["code"] == "request_mismatch"
        second = client.post(receipt_path, json={**receipt, "request_id": "parcel-b", "lines": [{"line_id": "a", "quantity": 2.25}]}).json()
        assert second["result"]["revision"] != first["result"]["revision"]
        current = client.get(path, params={"shipment": shipment}).json()["order"]
        assert (current["lines"][0]["received"], current["lines"][0]["pending"]) == (3.5, 0)
        assert [row["lines"][0]["item"] for row in current["receipts"]] == [ITEM, ITEM]
