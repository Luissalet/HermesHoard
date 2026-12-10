from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_pending_receipt_links_keep_the_exact_line_after_a_partial_delivery(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "1"}
        order = {"v": 1, "request_id": "qa-order", "flow_id": "qa-flow", "origin": item,
                 "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA order", "currency": "EUR",
                             "lines": [{"line_id": line, "item": item, "quantity": 3, "unit": "kg"}
                                       for line in ("QA bread", "QA fruit & oats")]}}
        shipment = client.post("/api/shipment-purchase-lines", json=order).json()["result"]["uri"].rsplit("/", 1)[-1]
        args = {"shipment": shipment, "request_id": "qa-receipt", "lines": [{"line_id": "QA fruit & oats", "quantity": 2}]}
        assert client.post("/api/shipment-purchase-receipts", json=args).json()["status"] == "done"
        [pending] = client.get("/api/pending-receipts", params={"shipment": shipment}).json()["items"]
        assert pending["url"].endswith("&panel=purchase-lines")
        first, second = pending["lines"]
        assert first["quantity"] == 3 and second["quantity"] == 1
        _, _, query = urlsplit(second["url"]).fragment.partition("?")
        assert parse_qs(query)["line"] == ["QA fruit & oats"]
