from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_receipt_list_finds_returning_shipment_or_falls_back_to_available_page(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        ids = []
        for index in range(2):
            shipment = svc.store.create_shipment(label=f"QA order {index}", status="delivered")["id"]
            result = client.post("/api/shipment-purchase-line", json={
                "shipment": shipment, "request_id": f"line-{index}", "title": "QA cable", "quantity": 2, "unit": "m",
            }).json()
            ids.append((shipment, result["details"]["line"]["line_id"]))
        shipment, line = ids[0]
        path = "/api/pending-receipts"
        origin = {"shipment": shipment, "offset": 1, "limit": 1}
        second = client.get(path, params=origin).json()
        assert second["offset"] == 1 and second["items"][0]["shipment"] == shipment
        svc.store.update_shipment(shipment, label="QA updated")
        moved = client.get(path, params=origin).json()
        assert moved["offset"] == 0 and moved["items"][0]["shipment"] == shipment
        client.post("/api/shipment-purchase-receipts", json={
            "shipment": shipment, "request_id": "complete", "lines": [{"line_id": line, "quantity": 2}],
        }).raise_for_status()
        fallback = client.get(path, params=origin).json()
        assert fallback["offset"] == 0 and fallback["items"][0]["shipment"] == ids[1][0]
