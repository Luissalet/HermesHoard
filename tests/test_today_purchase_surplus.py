from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_today_opens_the_exact_line_with_excess_and_removes_it_when_resolved(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order", status="delivered")["id"]
        line = client.post("/api/shipment-purchase-line", json={"shipment": order, "request_id": "line",
                         "title": "QA apples", "quantity": 3, "unit": "kg"}).raise_for_status().json()["details"]["line"]["line_id"]
        client.post("/api/shipment-purchase-receipts", json={"shipment": order, "request_id": "partial",
                    "lines": [{"line_id": line, "quantity": 2.25}]}).raise_for_status()
        args = {"shipment": order, "line_id": line, "quantity": 1.5}
        path = "/api/shipment-purchase-quantity"
        client.post(path, json=args).raise_for_status()

        def today():
            section = client.get("/api/today/shipments").raise_for_status().json()
            assert section["state"] == "ready"
            return section["items"]

        [notice] = today()
        assert (notice["reason"], notice["quantity"], notice["unit"]) == ("purchase_surplus", 0.75, "kg")
        assert notice["url"] == f"/shipments/#/envio/{order}?from=family&panel=purchase-lines&line={line}&activity=1"
        client.post(path, json={**args, "quantity": 2.25}).raise_for_status()
        assert today() == []
