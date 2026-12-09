from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_receipt_list_reaches_shipments_outside_today_and_only_shows_pending_lines(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        ids = []
        for index in range(5):
            shipment = svc.store.create_shipment(label=f"QA order {index}", status="delivered")["id"]
            ids.append(shipment)
            for name in ("item", "complete"):
                result = client.post("/api/shipment-purchase-line", json={
                    "shipment": shipment, "request_id": f"{name}-{index}", "title": f"QA {name}",
                    "quantity": 3.5, "unit": "kg",
                }).json()
                if name == "complete":
                    line = result["details"]["line"]["line_id"]
                    client.post("/api/shipment-purchase-receipts", json={
                        "shipment": shipment, "request_id": f"receipt-{index}",
                        "lines": [{"line_id": line, "quantity": 3.5}],
                    }).raise_for_status()
        today = client.get("/api/today/shipments").json()
        assert len(today["items"]) == 4 and today["count"] == 5
        all_pending = client.get("/api/pending-receipts", params={"offset": 4, "limit": 1}).json()
        [oldest] = all_pending["items"]
        assert all_pending["count"] == 5 and all_pending["offset"] == 4
        assert oldest["uri"].endswith(ids[0]) and oldest["url"].endswith("&panel=purchase-lines")
        [line] = oldest["lines"]
        assert (line["title"], line["quantity"], line["unit"]) == ("QA item", 3.5, "kg")
