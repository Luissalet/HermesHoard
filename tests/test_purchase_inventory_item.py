from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from hermes_hoard.destination_search import fam_know


def test_linked_inventory_item_is_used_on_new_transfers_from_an_existing_receipt(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        shipment = svc.store.create_shipment(label="QA order")["id"]
        added = client.post("/api/shipment-purchase-line", json={
            "shipment": shipment, "request_id": "line", "title": "QA cable", "quantity": 3.5, "unit": "m",
        }).json()
        project = {"uri": "hoard://atlas/project/example", "revision": "1"}
        client.post("/api/shipment-purchase-project", json={"shipment": shipment, "project": project}).raise_for_status()
        original_line = added["details"]["line"]
        line = original_line["line_id"]
        client.post("/api/shipment-purchase-receipts", json={
            "shipment": shipment, "request_id": "parcel", "lines": [{"line_id": line, "quantity": 1.25}],
        }).raise_for_status()
        item = {"uri": "hoard://homehoard/item/sample", "locator": "item:example", "revision": "4"}
        monkeypatch.setattr(fam_know, "recall", lambda *a, **k: {"ok": True, "result": {"hits": [{"title": "QA cable", **item}]}})
        result = client.get("/api/shipment-destinations", params={
            "shipment": shipment, "kind": "inventory_item", "query": "QA cable",
        }).json()
        assert result["items"][0]["ref"] == item
        linked = client.post("/api/shipment-purchase-item", json={"shipment": shipment, "line_id": line, "item": item})
        assert linked.json()["inventory_item"] == item
        destination = {"uri": "hoard://homehoard/collection/example", "revision": "1"}
        calls = []

        def inventory(app, operation, args):
            calls.append(args)
            return {"ok": True, "result": {"status": "done", "request_id": args["request_id"],
                                           "result": destination, "outputs": [], "details": {}}}

        monkeypatch.setattr(svc, "_hub_call", inventory)
        client.post("/api/shipment-delivery-inventory", json={
            "shipment": shipment, "receipt": "parcel", "place": destination,
        }).raise_for_status()
        assert calls[0]["payload"]["lines"] == [{"line_id": line, "item": item, "quantity": 1.25, "unit": "m", "label": "QA cable"}]
        order = client.get("/api/shipment-purchase-lines", params={"shipment": shipment}).json()["order"]
        assert order["receipts"][0]["lines"][0]["item"] == original_line["item"]
        assert order["lines"][0]["inventory_item"] == item and order["lines"][0]["pending"] == 2.25
