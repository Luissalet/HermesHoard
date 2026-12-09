from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from phileas_hoard.model import DELIVERED


def test_today_links_to_outstanding_order_lines_even_after_the_carrier_delivery(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "1"}
        response = client.post("/api/shipment-purchase-lines", json={
            "v": 1, "request_id": "order", "flow_id": "order", "origin": item, "scope": {"sphere": "personal"},
            "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
            "payload": {"order_ref": "QA order", "currency": "EUR",
                        "lines": [{"line_id": "a", "item": item, "quantity": 3.5, "unit": "kg"}]},
        }).json()
        shipment = response["result"]["uri"].rsplit("/", 1)[-1]
        svc.store.update_shipment(shipment, status=DELIVERED)
        endpoint = "/api/shipment-purchase-receipts"
        receipt = {"shipment": shipment, "request_id": "a", "lines": [{"line_id": "a", "quantity": 1.25}]}
        assert client.post(endpoint, json=receipt).json()["status"] == "done"
        [notice] = client.get("/api/today/shipments").json()["items"]
        assert notice["quantity"] == 2.25 and notice["unit"] == "kg"
        assert notice["url"].endswith("&panel=purchase-lines")
        receipt["request_id"] = "b"
        receipt["lines"][0]["quantity"] = 2.25
        assert client.post(endpoint, json=receipt).json()["status"] == "done"
        assert client.get("/api/today/shipments").json()["items"] == []
