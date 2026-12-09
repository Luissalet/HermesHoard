from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_correcting_a_receipt_reopens_quantities_and_keeps_confirmed_transfers(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        shipment = svc.store.create_shipment(label="QA order", status="delivered")["id"]
        added = client.post("/api/shipment-purchase-line", json={
            "shipment": shipment, "request_id": "line", "title": "QA cable", "quantity": 3.5, "unit": "m",
        }).json()
        project = {"uri": "hoard://atlas/project/example", "revision": "1"}
        client.post("/api/shipment-purchase-project", json={"shipment": shipment, "project": project}).raise_for_status()
        line = added["details"]["line"]["line_id"]
        original = client.post("/api/shipment-purchase-receipts", json={
            "shipment": shipment, "request_id": "parcel", "lines": [{"line_id": line, "quantity": 3.5}],
        }).json()
        destination = {"uri": "hoard://homehoard/collection/example", "revision": "1"}
        calls = []

        def inventory(app, operation, args):
            calls.append(operation)
            return {"ok": True, "result": {"status": "done", "request_id": args["request_id"],
                                           "result": destination, "outputs": [], "details": {}}}

        monkeypatch.setattr(svc, "_hub_call", inventory)
        handoff = {"shipment": shipment, "receipt": "parcel", "place": destination}
        sent = client.post("/api/shipment-delivery-inventory", json=handoff).json()
        correction = {"shipment": shipment, "receipt": "parcel", "request_id": "fix",
                      "lines": [{"line_id": line, "quantity": 0}]}
        endpoint = "/api/shipment-purchase-receipts/correction"
        edited = client.post(endpoint, json=correction).json()
        assert client.post(endpoint, json=correction).json() == edited
        assert edited["result"]["uri"] == original["result"]["uri"]
        assert edited["result"]["locator"] == original["result"]["locator"]
        assert edited["result"]["revision"] != original["result"]["revision"]
        assert edited["details"]["receipt"]["url"] == original["details"]["receipt"]["url"]
        assert edited["details"]["receipt"]["corrections"][0]["previous"][0]["quantity"] == 3.5
        order = client.get("/api/shipment-purchase-lines", params={"shipment": shipment}).json()["order"]
        assert order["lines"][0]["pending"] == 3.5 and len(order["receipts"]) == 1
        assert client.post("/api/shipment-delivery-inventory", json=handoff).json() == sent
        assert calls == ["receive_delivery_lines"]
