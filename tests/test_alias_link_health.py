import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
import pytest


@pytest.mark.parametrize(("key", "identity", "other"), [
    ("products", "tantalus", "phileas"),
    ("shipments", "phileas", "tantalus"),
])
def test_compatibility_link_health_with_module_off_and_on(tmp_path, monkeypatch, key, identity, other):
    from hermes_hoard import app as shell
    from phileas_hoard.hoard_link import family as phileas_family
    from tantalus_hoard.hoard_link import family as tantalus_family

    def forbidden(*args, **kwargs):
        raise AssertionError("Alias probe started a module or emitted an event")

    monkeypatch.setattr(shell, "factory", forbidden)
    for family in (phileas_family, tantalus_family):
        monkeypatch.setattr(family, "record_call", forbidden)
    app = shell.create_app(tmp_path, port=59129)
    prefix = f"/{key}/api/agent"
    owner_auth = {"Authorization": "Bearer " + app.state.token}
    native = FastAPI()
    native_calls = []
    native_catalogue = {"app": identity, "tools": [{"name": "existing"}], "instructions": "Existing"}

    @native.get("/api/agent/tools")
    async def native_tools():
        return native_catalogue

    @native.post("/api/agent/call")
    async def ordinary_call(request: Request):
        native_calls.append(await request.json())
        return {"ok": True}

    manifest = Path(__file__).resolve().parents[1] / "compatibility" / identity / "faustus-plugin.json"
    metadata = json.loads(manifest.read_text(encoding="utf-8"))
    tool_name = metadata["x-family"]["link_check"]["health_tool"]
    assert tool_name == f"{identity}_link_health"
    assert metadata["defaults"]["TOKEN_FILE"] == "{HERMES_DIR}/data/mcp-token"
    with TestClient(app, base_url="http://127.0.0.1:59129") as client:
        before = sorted(tmp_path.rglob("*"))
        response = client.get(prefix + "/tools")
        assert response.status_code == 200
        served = response.json()["tools"]
        declarations = json.loads(manifest.with_name("bridge.json").read_text(encoding="utf-8"))["tools"]
        assert {tool["name"] for tool in served} == {item["schema"]["name"] for item in declarations}
        probe = next(tool for tool in served if tool["name"] == tool_name)
        declaration = next(item for item in declarations if item["schema"]["name"] == tool_name)
        assert declaration == {"schema": probe, "module": key, "token_file": "data/mcp-token", "token_scope": "owner"}
        assert probe["annotations"]["readOnlyHint"] is True
        assert not probe["inputSchema"].get("required")
        body = {"name": tool_name}
        assert client.post(prefix + "/call", json=body).status_code == 401
        assert client.post(prefix + "/call", json=body, headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.post(prefix + "/call", json={**body, "arguments": {"extra": 1}}, headers=owner_auth).status_code == 400
        assert client.post(prefix + "/call", json={"name": f"{other}_link_health"}, headers=owner_auth).status_code == 404
        assert client.post(prefix + "/call", json={"name": "existing"}, headers=owner_auth).status_code == 409
        for suffix in ("/call", "/call/"):
            assert client.post(prefix + suffix, json=body, headers=owner_auth).json() == {
                "ok": True, "app": identity, "status": "ready",
            }
        for suffix in ("/CALL", "/CALL/", "/call//"):
            assert client.post(prefix + suffix, json=body, headers=owner_auth).status_code == 404
        assert all(module.app is None for module in app.state.modules.values())
        assert sorted(tmp_path.rglob("*")) == before

        # Compatibility MCP uses the same route and the owner's credential even
        # if module settings are absent or malformed.
        monkeypatch.setenv("HOARD_COMPAT_ID", identity)
        monkeypatch.setenv("HOARD_COMPAT_URL", "http://127.0.0.1:59129")
        monkeypatch.setenv("HERMES_DATA_DIR", str(tmp_path))
        spec = importlib.util.spec_from_file_location("alias_bridge", manifest.parents[1] / "mcp_server.py")
        bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge)
        bridge.app = SimpleNamespace(request_context=SimpleNamespace(meta=None))

        class LocalClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                pass

            async def post(self, url, *, json, headers):
                assert url == f"http://127.0.0.1:59129{prefix}/call"
                assert headers["Authorization"] == owner_auth["Authorization"]
                return client.post(prefix + "/call", json=json, headers=headers)

        bridge.httpx = SimpleNamespace(AsyncClient=LocalClient, Timeout=bridge.httpx.Timeout)
        (tmp_path / "modules.json").write_text("not JSON", encoding="utf-8")
        result = asyncio.run(bridge.call_tool(tool_name, {}))
        assert not result.isError
        assert result.structuredContent == {"ok": True, "app": identity, "status": "ready"}

        module = app.state.modules[key]
        token_file = module.data_dir / "mcp-token"
        token_file.parent.mkdir(parents=True)
        token_file.write_text("synthetic-existing-token", encoding="utf-8")
        legacy_auth = {"Authorization": "Bearer " + token_file.read_text(encoding="utf-8")}
        assert client.post(prefix + "/call", json=body, headers=legacy_auth).status_code == 200
        module.app = native
        try:
            response = client.get(prefix + "/tools")
            assert response.json() == {**native_catalogue, "tools": [*native_catalogue["tools"], probe]}
            assert client.post(prefix + "/call", json=body, headers=owner_auth).status_code == 200
            assert client.post(prefix + "/call/", json=body, headers=legacy_auth).status_code == 200
            assert native_calls == []
            ordinary = {"name": "existing", "arguments": {"sample": "preserved"}}
            assert client.post(prefix + "/call", json=ordinary, headers=legacy_auth).status_code == 200
            assert native_calls == [ordinary]
        finally:
            module.app = None
