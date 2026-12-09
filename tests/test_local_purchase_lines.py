from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_native_shipment_accepts_purchase_lines_and_keeps_its_tracking_and_project(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        shipment = svc.store.create_shipment(label="QA parcel", tracking_number="QA-DEMO", currency="GBP")["id"]
        args = {"shipment": shipment, "request_id": "line-qa", "title": "QA cable", "quantity": 3, "unit": "pcs"}
        added = client.post("/api/shipment-purchase-line", json=args).json()
        assert added["result"]["uri"] == f"hoard://hermes/shipment/{shipment}"
        assert client.post("/api/shipment-purchase-line", json=args).json() == added
        project = {"uri": "hoard://atlas/project/sample", "locator": "project:one", "revision": "2"}
        assert client.post("/api/shipment-purchase-project", json={"shipment": shipment, "project": project}).json()["project"] == project
        ident = added["details"]["line"]["line_id"]
        receipt = {"shipment": shipment, "request_id": "partial", "lines": [{"line_id": ident, "quantity": 1}]}
        assert client.post("/api/shipment-purchase-receipts", json=receipt).json()["status"] == "done"
        order = client.get("/api/shipment-purchase-lines", params={"shipment": shipment}).json()["order"]
        assert order["currency"] == "GBP" and order["project"] == project
        [line] = order["lines"]
        assert (line["line_id"], line["received"], line["pending"]) == (ident, 1, 2)
        assert svc.store.shipment(shipment)["tracking_number"] == "QA-DEMO"
