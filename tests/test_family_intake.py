from fastapi.testclient import TestClient

from hermes_hoard.app import create_app
from hermes_hoard.family_intake import fam_know


def test_family_card_creates_one_watcher_with_a_reciprocal_reference(tmp_path, monkeypatch):
    monkeypatch.setenv("TANTALUS_OFFLINE", "1")
    monkeypatch.setenv("HOARD_EVENTS", "0")
    app = create_app(tmp_path, port=5221)
    source = "hoard://links/link/sample"
    record = {"uri": source, "title": "Aurora desk lamp"}
    refs = []
    monkeypatch.setattr(fam_know, "recall", lambda *a, **k: {"ok": True, "result": {"hits": [record, record]}})
    monkeypatch.setattr(fam_know, "get", lambda *a, **k: {"ok": True, "result": {"items": [record]}})
    with TestClient(app, base_url="http://localhost:5221") as client:
        assert client.put("/api/modules/products", json={"enabled": True}).status_code == 200
        svc = app.state.modules["products"].app.state.services
        monkeypatch.setattr(svc, "refs_link", lambda *args, **kwargs: refs.append(args))
        monkeypatch.setattr(svc, "background", lambda operation: operation())
        found = client.get("/api/watcher-sources", params={"query": "desk lamp"})
        assert found.json()["items"] == [record]
        created = client.post("/api/watcher-sources", json={"source": source}).json()
        retried = client.post("/api/agent/call", headers={"Authorization": "Bearer " + app.state.token},
                              json={"name": "watcher_from_family", "arguments": {"source": source}}).json()
        ident = svc.store.watchers()[0]["id"]
        assert created["uri"] == retried["uri"] == f"hoard://hermes/watcher/{ident}"
        assert created["existing"] is False and retried["existing"] is True
        assert svc.store.watcher(ident)["config"]["source_ref"] == source
        assert refs == [(created["uri"], source, "source")]
