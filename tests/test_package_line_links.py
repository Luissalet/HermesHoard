from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_a_package_links_its_expected_and_received_items_to_the_same_order_line(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order")["id"]
        expected = store.create_shipment(label="QA expected")["id"]
        extra = store.create_shipment(label="QA extra")["id"]
        body = {"shipment": order, "request_id": "line", "title": "QA apples", "quantity": 3, "unit": "kg"}
        line = client.post("/api/shipment-purchase-line", json=body).raise_for_status().json()["details"]["line"]["line_id"]
        amount = [{"line_id": line, "quantity": 1}]
        client.post("/api/shipment-package-plans", json={"shipment": order, "package": expected,
                    "lines": amount}).raise_for_status()
        client.post("/api/shipment-package-plans/receive", json={"shipment": order, "package": expected,
                    "request_id": "planned", "lines": amount}).raise_for_status()
        receipt = {"shipment": order, "request_id": "extra", "lines": amount}
        client.post("/api/shipment-purchase-receipts", json=receipt).raise_for_status()
        client.post("/api/shipment-receipt-packages", json={"shipment": order, "package": extra,
                    "receipt": "extra"}).raise_for_status()

        def package(ident):
            return client.get("/api/shipment-receipt-packages", params={"shipment": ident}).raise_for_status().json()

        first, second = package(expected), package(extra)
        target = f"/shipments/#/envio/{order}?from=family&panel=purchase-lines&line={line}&activity=1"
        assert first["plans"][0]["lines"][0]["url"] == target
        assert first["items"][0]["lines"][0]["url"] == second["items"][0]["lines"][0]["url"] == target
        assert second["plans"] == []
