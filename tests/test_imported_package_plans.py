from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_imported_package_allocations_create_or_reuse_parcels_without_duplicates(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        existing = store.create_shipment(label="QA existing", tracking_number="QA123ABC")["id"]
        item = {"uri": "hoard://cookhoard/item/sample", "revision": "1"}
        order = {"v": 1, "request_id": "qa-order", "flow_id": "qa-flow", "origin": item,
                 "scope": {"sphere": "personal"}, "project": {"uri": "hoard://atlas/project/sample", "revision": "1"},
                 "payload": {"order_ref": "QA order", "currency": "EUR",
                             "lines": [{"line_id": "qa-oats", "item": item, "quantity": 3, "unit": "kg"}],
                             "packages": [
                                 {"tracking_number": "qa123 abc", "lines": [{"line_id": "qa-oats", "quantity": 1.25}]},
                                 {"tracking_number": "QA456DEF", "label": "QA new",
                                  "lines": [{"line_id": "qa-oats", "quantity": 1.75}]},
                             ]}}
        endpoint = "/api/shipment-purchase-lines"
        result = client.post(endpoint, json=order).raise_for_status().json()
        assert client.post(endpoint, json=order).json() == result
        first, second = result["details"]["packages"]
        assert first["uri"].endswith("/" + existing)
        assert second["tracking_number"] == "QA456DEF"
        shipment = result["result"]["uri"].rsplit("/", 1)[-1]
        update = {**order, "request_id": "qa-update", "payload": {
            key: value for key, value in order["payload"].items() if key != "packages"
        }}
        assert client.post(endpoint, json=update).raise_for_status().json()["result"]["uri"] == result["result"]["uri"]
        data = client.get(endpoint, params={"shipment": shipment}).json()["order"]
        assert [plan["lines"][0]["quantity"] for plan in data["package_plans"]] == [1.25, 1.75]
        assert len(store.shipments()) == 3 and data["lines"][0]["pending"] == 3
