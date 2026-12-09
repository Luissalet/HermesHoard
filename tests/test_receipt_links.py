from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_receipt_address_identifies_one_delivery_with_an_opaque_key(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        shipment = svc.store.create_shipment(label="QA order")["id"]
        added = client.post("/api/shipment-purchase-line", json={
            "shipment": shipment, "request_id": "line", "title": "QA cable", "quantity": 2, "unit": "pcs",
        }).json()
        line = {"line_id": added["details"]["line"]["line_id"], "quantity": 1}
        endpoint = "/api/shipment-purchase-receipts"
        first = "receipt/qa+#"
        client.post(endpoint, json={"shipment": shipment, "request_id": first, "lines": [line]}).raise_for_status()
        second = client.post(endpoint, json={"shipment": shipment, "request_id": "other", "lines": [line]}).json()
        receipts = client.get("/api/shipment-purchase-lines", params={"shipment": shipment}).json()["order"]["receipts"]
        a, b = [urlsplit(receipt["url"]) for receipt in receipts]
        assert receipts[1]["url"] == second["details"]["receipt"]["url"]
        assert a.path == b.path == "/shipments/"
        assert a.fragment.startswith(f"/envio/{shipment}?")
        query = parse_qs(a.fragment.split("?", 1)[1])
        assert query == {"from": ["family"], "panel": ["purchase-lines"], "receipt": [first]}
        assert parse_qs(b.fragment.split("?", 1)[1])["receipt"] == ["other"]
