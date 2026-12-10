from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_receipt_history_returns_exact_order_origin_for_imported_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = {"uri": "hoard://cookhoard/order/sample", "locator": "order:parcel one", "revision": "4"}
        imported = {"v": 1, "request_id": "qa-order", "flow_id": "qa-flow", "origin": order,
                    "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                    "payload": {"order_ref": "QA imported", "currency": "EUR",
                                "lines": [{"line_id": "qa-line", "item": order, "quantity": 3, "unit": "kg"}]}}
        shipment = client.post("/api/shipment-purchase-lines", json=imported).json()["result"]["uri"].rsplit("/", 1)[-1]
        local_id = store.create_shipment(label="QA local")["id"]
        local = client.post("/api/shipment-purchase-line", json={
            "shipment": local_id, "request_id": "qa-own", "title": "QA flour", "quantity": 3, "unit": "kg",
        }).json()["details"]["line"]["line_id"]
        for sid, receipt, line_id in ((shipment, "qa-imported", "qa-line"), (local_id, "qa-local", local)):
            body = {"shipment": sid, "request_id": receipt, "lines": [{"line_id": line_id, "quantity": 1}]}
            assert client.post("/api/shipment-purchase-receipts", json=body).json()["status"] == "done"
        history = client.get("/api/receipts/history").json()["items"]
        assert {entry["receipt"]: entry["order_origin"] for entry in history} == {"qa-imported": order, "qa-local": None}
