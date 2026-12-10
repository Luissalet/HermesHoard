from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_ordered_quantity_can_change_without_rewriting_deliveries_or_package_plans(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order")["id"]
        package = store.create_shipment(label="QA package")["id"]
        reply = client.post("/api/shipment-purchase-line", json={"shipment": order, "request_id": "line",
                            "title": "QA apples", "unit": "kg", "quantity": 3}).raise_for_status().json()
        line = reply["details"]["line"]["line_id"]
        body = {"shipment": order, "package": package, "lines": [{"line_id": line, "quantity": 1.25}]}
        client.post("/api/shipment-package-plans", json=body).raise_for_status()
        client.post("/api/shipment-package-plans/receive", json={**body, "request_id": "received"}).raise_for_status()

        route = "/api/shipment-purchase-quantity"
        args = {"shipment": order, "line_id": line, "quantity": 0}
        cancelled = client.post(route, json=args).raise_for_status().json()
        assert cancelled["reference"]["locator"] == "line:" + line
        assert client.post(route, json=args).raise_for_status().json() == cancelled
        client.post(route, json={**args, "quantity": 2}).raise_for_status()
        [view] = client.get("/api/shipment-purchase-lines", params={"shipment": order}).raise_for_status().json()["order"]["lines"]
        assert (view["quantity"], view["received"], view["pending"]) == (2, 1.25, 0.75)
        assert [(change["before"], change["after"]) for change in view["activity"]["changes"]] == [(3, 0), (0, 2)]
        assert view["activity"]["packages"][0]["quantity"] == 1.25
        assert view["activity"]["receipts"][0]["quantity"] == 1.25
