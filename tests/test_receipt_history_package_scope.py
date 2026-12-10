from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_receipt_history_package_filter_uses_package_id_without_tracking(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order")["id"]
        boxes = [store.create_shipment(label=f"QA box {key}")["id"] for key in ("A", "B")]
        line = client.post("/api/shipment-purchase-line", json={
            "shipment": order, "request_id": "qa-add", "title": "QA apples", "quantity": 3, "unit": "kg",
        }).raise_for_status().json()["details"]["line"]["line_id"]
        for package, receipt in zip(boxes, ("qa-first", "qa-second")):
            client.post("/api/shipment-package-plans/receive", json={
                "shipment": order, "package": package, "request_id": receipt, "lines": [{"line_id": line, "quantity": 1}],
            }).raise_for_status()

        endpoint = "/api/receipts/history"
        query = {"package": boxes[0], "query": "apples", "limit": 1, "receipt": "qa-second", "offset": 1}
        scoped = client.get(endpoint, params=query).raise_for_status().json()
        assert scoped["count"] == 1 and scoped["offset"] == 0
        assert scoped["items"][0]["receipt"] == "qa-first" and scoped["items"][0]["package"]["tracking_number"] == ""
        assert client.get(endpoint, params={"query": "apples"}).json()["count"] == 2
