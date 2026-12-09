from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from hermes_hoard.product_memory import fam_know


def test_product_card_can_be_written_and_read_by_family_address(tmp_path, monkeypatch):
    monkeypatch.setenv("TANTALUS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    records = {}

    def remember(item, **_):
        records[item["uri"]] = item
        return {"ok": True}

    def get(uri, **_):
        return {"ok": True, "result": {"items": [records[uri]] if uri in records else []}}

    monkeypatch.setattr(fam_know, "remember", remember)
    monkeypatch.setattr(fam_know, "get", get)
    with TestClient(app, base_url="http://localhost:5221") as client:
        assert client.put("/api/modules/products", json={"enabled": True}).status_code == 200
        svc = app.state.modules["products"].app.state.services
        row = svc.store.create_watcher(name="Aurora test", mode="availability", config={}, notes="local only")
        uri = f"hoard://hermes/watcher/{row['id']}"
        endpoint = "/api/products/memory"
        assert client.get(endpoint, params={"source": uri}).json()["item"] is None
        pushed = client.post(endpoint, json={"source": uri}).json()
        assert pushed["saved"] is True and pushed["uri"] == uri
        read = client.post("/api/agent/call", headers={"Authorization": "Bearer " + app.state.token},
                           json={"name": "product_memory_get", "arguments": {"source": uri}})
        assert read.status_code == 200
        assert read.json()["item"] == {"uri": uri, "kind": "watcher", "title": "Aurora test", "by_app": "hermes",
                                      "meta": {"state": "enabled"}, "scope": {"sphere": "personal"}}
