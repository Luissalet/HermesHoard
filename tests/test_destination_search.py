from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from hermes_hoard.destination_search import fam_know


def test_destination_search_returns_matching_family_refs_and_keeps_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("PHILEAS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    scope = {"sphere": "work", "project": "sample"}
    ref = {"uri": "hoard://homehoard/collection/sample", "locator": "shelf:2", "revision": "4"}

    def recall(query, **options):
        assert query == "QA stock"
        assert options["scope"] == scope
        location = {"title": "QA stock room", **ref}
        return {"ok": True, "result": {"hits": [location, location, {
            "title": "QA bookkeeping", "uri": "hoard://ledger/tx/sample", "revision": "3",
        }]}}

    monkeypatch.setattr(fam_know, "recall", recall)
    with TestClient(app, base_url="http://localhost:5221") as client:
        client.put("/api/modules/shipments", json={"enabled": True}).raise_for_status()
        svc = app.state.modules["shipments"].app.state.services
        shipment = svc.store.create_shipment(extra={"purchase_order": {"scope": scope, "key": "sample"}})["id"]
        response = client.get("/api/shipment-destinations", params={"shipment": shipment, "kind": "inventory", "query": "QA stock"})
        assert response.json() == {"items": [{"title": "QA stock room", "app": "homehoard", "ref": ref}]}
