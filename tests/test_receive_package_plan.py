from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_record_package_plan_uses_only_remaining_and_keeps_other_package_open(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order")["id"]
        box_a, box_b = [store.create_shipment(label="QA box " + key)["id"] for key in ("A", "B")]
        line = client.post("/api/shipment-purchase-line", json={
            "shipment": order, "request_id": "qa-line", "title": "QA apples", "quantity": 3, "unit": "kg",
        }).raise_for_status().json()["details"]["line"]["line_id"]
        for package, quantity in ((box_a, 1.25), (box_b, 1.75)):
            client.post("/api/shipment-package-plans", json={
                "shipment": order, "package": package, "lines": [{"line_id": line, "quantity": quantity}],
            }).raise_for_status()
        partial = {"shipment": order, "request_id": "qa-partial", "lines": [{"line_id": line, "quantity": 0.75}]}
        assert client.post("/api/shipment-purchase-receipts", json=partial).json()["status"] == "done"
        links = "/api/shipment-receipt-packages"
        client.post(links, json={"shipment": order, "receipt": "qa-partial", "package": box_a}).raise_for_status()

        endpoint = "/api/shipment-package-plans/receive"
        body = {"shipment": order, "package": box_a, "request_id": "qa-remainder"}
        recorded = client.post(endpoint, json=body).raise_for_status().json()
        assert client.post(endpoint, json=body).json() == recorded
        assert recorded["details"]["receipt"]["lines"][0]["quantity"] == 0.5
        assert recorded["details"]["receipt"]["package"]["shipment"] == box_a
        assert client.post(endpoint, json={**body, "request_id": "qa-repeat"}).json()["code"] == "no_pending_package_lines"
        assert client.get(links, params={"shipment": box_b}).json()["plans"][0]["lines"][0]["remaining"] == 1.75
        data = client.get("/api/shipment-purchase-lines", params={"shipment": order}).json()["order"]
        assert data["lines"][0]["received"] == 1.25 and data["lines"][0]["pending"] == 1.75
