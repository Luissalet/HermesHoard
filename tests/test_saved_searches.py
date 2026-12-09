from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


def test_saved_search_keeps_its_filter_across_server_sessions(tmp_path):
    with TestClient(create_app(tmp_path, port=5221), base_url="http://localhost:5221") as client:
        entry = {"query": "Aurora lamp", "kind": "target"}
        first = client.post("/api/saved-searches", json=entry)
        assert first.json()["items"] == [entry]
        assert client.post("/api/saved-searches", json=entry).json()["items"] == [entry]
    with TestClient(create_app(tmp_path, port=5221), base_url="http://localhost:5221") as client:
        assert client.get("/api/saved-searches").json()["items"] == [entry]
        assert client.post("/api/saved-searches", json={**entry, "remove": True}).json()["items"] == []
