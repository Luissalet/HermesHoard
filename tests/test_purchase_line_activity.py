from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_a_purchase_line_has_its_own_expected_packages_and_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order")["id"]
        boxes = [store.create_shipment(label=f"QA box {i}")["id"] for i in (1, 2)]
        for label in ("first", "second"):
            client.post("/api/shipment-purchase-line", json={"shipment": order, "request_id": label,
                        "title": label, "quantity": 4, "unit": "kg"}).raise_for_status()

        def fetch_lines():
            return client.get("/api/shipment-purchase-lines", params={"shipment": order}).raise_for_status().json()["order"]["lines"]

        first, second = [line["line_id"] for line in fetch_lines()]
        for box, amount in zip(boxes, (1.25, 1.5)):
            client.post("/api/shipment-package-plans", json={"shipment": order, "package": box,
                        "lines": [{"line_id": first, "quantity": 1.5}]}).raise_for_status()
            client.post("/api/shipment-package-plans/receive", json={"shipment": order, "package": box,
                        "request_id": box, "lines": [{"line_id": first, "quantity": amount}]}).raise_for_status()
        client.post("/api/shipment-purchase-receipts", json={"shipment": order, "request_id": "unlinked",
                    "lines": [{"line_id": first, "quantity": 0.25}, {"line_id": second, "quantity": 2}]}).raise_for_status()
        activity, unrelated = [line["activity"] for line in fetch_lines()]
        assert [(entry["package"]["shipment"], entry["remaining"]) for entry in activity["packages"]] == [
            (boxes[0], 0.25), (boxes[1], 0),
        ]
        assert [entry["quantity"] for entry in activity["receipts"]] == [0.25, 1.5, 1.25]
        assert activity["receipts"][0]["package"] is None
        assert [(entry["id"], entry["quantity"]) for entry in unrelated["receipts"]] == [("unlinked", 2)]
