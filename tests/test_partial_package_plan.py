from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_package_can_record_actual_partial_quantities_without_closing_the_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order")["id"]
        package = store.create_shipment(label="QA package")["id"]
        line = client.post("/api/shipment-purchase-line", json={
            "shipment": order, "request_id": "qa-line", "title": "QA apples", "quantity": 3, "unit": "kg",
        }).raise_for_status().json()["details"]["line"]["line_id"]
        body = {"shipment": order, "package": package, "lines": [{"line_id": line, "quantity": 2}]}
        client.post("/api/shipment-package-plans", json=body).raise_for_status()
        path = "/api/shipment-package-plans/receive"
        partial = {**body, "request_id": "qa-partial", "lines": [{"line_id": line, "quantity": 0.75}]}
        first = client.post(path, json=partial).raise_for_status().json()
        assert client.post(path, json=partial).json() == first
        view = client.get("/api/shipment-receipt-packages", params={"shipment": package}).json()
        assert view["plans"][0]["lines"][0]["remaining"] == 1.25
        [receipt] = view["items"]
        assert receipt["lines"][0]["quantity"] == 0.75 and receipt["receipt"] == "qa-partial"
        totals = client.get("/api/shipment-purchase-lines", params={"shipment": order}).json()["order"]["lines"][0]
        assert totals["received"] == 0.75 and totals["pending"] == 2.25
