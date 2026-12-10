from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_partial_receipts_link_to_separate_packages_and_survive_package_merge(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        store = app.state.modules["shipments"].app.state.services.store
        order = store.create_shipment(label="QA order")["id"]
        package_a = store.create_shipment(label="QA box A")["id"]
        package_b = store.create_shipment(label="QA box B")["id"]
        created = client.post("/api/shipment-purchase-line", json={
            "shipment": order, "request_id": "qa-line", "title": "QA apples", "quantity": 3, "unit": "kg",
        }).raise_for_status().json()
        line = created["details"]["line"]["line_id"]
        links = "/api/shipment-receipt-packages"
        for receipt, amount, package in (("qa-first", 1.25, package_a), ("qa-second", 1.75, package_b)):
            body = {"shipment": order, "request_id": receipt, "lines": [{"line_id": line, "quantity": amount}]}
            client.post("/api/shipment-purchase-receipts", json=body).raise_for_status()
            args = {"shipment": order, "receipt": receipt, "package": package}
            linked = client.post(links, json=args).raise_for_status().json()
            assert client.post(links, json=args).json() == linked
            assert linked["package"]["shipment"] == package
            [reverse] = client.get(links, params={"shipment": package}).json()["items"]
            assert reverse["url"].endswith("&receipt=" + receipt)
        store.merge_into(package_a, package_b)
        assert len(client.get(links, params={"shipment": package_a}).json()["items"]) == 2
        data = client.get("/api/shipment-purchase-lines", params={"shipment": order}).json()["order"]
        assert [receipt["package"]["shipment"] for receipt in data["receipts"]] == [package_a, package_a]
        assert data["lines"][0]["received"] == 3 and data["lines"][0]["pending"] == 0
