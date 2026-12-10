from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_plans_split_one_order_line_between_packages_before_receiving(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order")["id"]
        boxes = [store.create_shipment(label="QA box " + key)["id"] for key in ("A", "B")]
        line = client.post("/api/shipment-purchase-line", json={
            "shipment": order, "request_id": "qa-line", "title": "QA apples", "quantity": 0.3, "unit": "kg",
        }).raise_for_status().json()["details"]["line"]["line_id"]
        endpoint = "/api/shipment-package-plans"
        for package, quantity in zip(boxes, (0.1, 0.2)):
            body = {"shipment": order, "package": package, "lines": [{"line_id": line, "quantity": quantity}]}
            client.post(endpoint, json=body).raise_for_status()
            data = client.get("/api/shipment-receipt-packages", params={"shipment": package}).json()
            [plan] = data["plans"]
            assert plan["order"]["shipment"] == order and plan["lines"][0]["remaining"] == quantity
            assert data["items"] == []
        order_view = client.get("/api/shipment-purchase-lines", params={"shipment": order}).json()["order"]
        assert [plan["lines"][0]["quantity"] for plan in order_view["package_plans"]] == [0.1, 0.2]
        assert order_view["lines"][0]["pending"] == 0.3
        store.merge_into(*boxes)
        updated = client.get("/api/shipment-receipt-packages", params={"shipment": boxes[0]}).json()
        assert updated["plans"][0]["lines"][0]["quantity"] == 0.3
