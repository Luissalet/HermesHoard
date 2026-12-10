from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_today_opens_delivered_package_with_unrecorded_quantities(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order")["id"]
        delivered = store.create_shipment(label="QA delivered", status="delivered")["id"]
        travelling = store.create_shipment(label="QA on the way", status="in_transit")["id"]
        line = client.post("/api/shipment-purchase-line", json={
            "shipment": order, "request_id": "qa-line", "title": "QA apples", "quantity": 3, "unit": "kg",
        }).raise_for_status().json()["details"]["line"]["line_id"]
        for package in (delivered, travelling):
            client.post("/api/shipment-package-plans", json={
                "shipment": order, "package": package, "lines": [{"line_id": line, "quantity": 1.5}],
            }).raise_for_status()

        def arrivals():
            return [row for row in client.get("/api/today/shipments").json()["items"] if row["reason"] == "package_receipt"]

        body = {"shipment": order, "package": delivered, "request_id": "qa-partial",
                "lines": [{"line_id": line, "quantity": 0.75}]}
        receive = "/api/shipment-package-plans/receive"
        client.post(receive, json=body).raise_for_status()
        [row] = arrivals()
        assert row["shipment"] == delivered and row["quantity"] == 0.75 and row["unit"] == "kg"
        assert row["url"].endswith("&panel=package-plans")
        today = client.get("/api/today/shipments").json()["items"]
        [uncovered] = [item for item in today if item["reason"] == "purchase_receipt"]
        assert uncovered["quantity"] == 1.5
        store.update_shipment(travelling, status="delivered")
        today = client.get("/api/today/shipments").json()["items"]
        assert all(item["reason"] == "package_receipt" for item in today)
        client.post(receive, json={"shipment": order, "package": delivered, "request_id": "qa-rest"}).raise_for_status()
        assert [item["shipment"] for item in arrivals()] == [travelling]
