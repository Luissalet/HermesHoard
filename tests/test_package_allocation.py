from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_unallocated_quantities_exclude_linked_and_unplanned_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order")["id"]
        package = store.create_shipment(label="QA package")["id"]
        line = client.post("/api/shipment-purchase-line", json={
            "shipment": order, "request_id": "qa-line", "title": "QA apples", "quantity": 10, "unit": "kg",
        }).raise_for_status().json()["details"]["line"]["line_id"]
        client.post("/api/shipment-package-plans", json={
            "shipment": order, "package": package, "lines": [{"line_id": line, "quantity": 7}],
        }).raise_for_status()
        client.post("/api/shipment-package-plans/receive", json={
            "shipment": order, "package": package, "request_id": "qa-linked", "lines": [{"line_id": line, "quantity": 2}],
        }).raise_for_status()
        client.post("/api/shipment-purchase-receipts", json={
            "shipment": order, "request_id": "qa-unplanned", "lines": [{"line_id": line, "quantity": 1}],
        }).raise_for_status()
        data = client.get("/api/shipment-purchase-lines", params={"shipment": order}).json()["order"]
        [allocation] = data["package_allocation"]
        assert allocation["line_id"] == line
        assert data["lines"][0]["pending"] == 7
        assert allocation["planned"] == 5 and allocation["unallocated"] == 2 and allocation["overplanned"] == 0
