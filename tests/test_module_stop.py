"""Turning a module off never waits forever behind an agent call that hangs inside it."""
import asyncio
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI

from hermes_hoard import runtime
from hermes_hoard.runtime import Module


def native_app(release: asyncio.Event, started: asyncio.Event, finished: list):
    app = FastAPI()

    @app.post("/api/agent/call")
    async def call():
        started.set()
        await release.wait()
        finished.append("done")
        return {"ok": True}

    return app


@pytest.mark.asyncio
async def test_off_is_not_held_forever_by_a_hanging_call(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "DRAIN_S", 0.2, raising=False)
    release, started, finished = asyncio.Event(), asyncio.Event(), []
    module = Module({"id": "stock", "name": "Stock"}, tmp_path, lambda *a: native_app(release, started, finished))
    await module.set_enabled(True)
    call = asyncio.create_task(module.request("POST", "/api/agent/call", json={}))
    await asyncio.wait_for(started.wait(), 2)
    await asyncio.wait_for(module.set_enabled(False), 2)       # bounded: the hung call is cancelled after the grace period
    assert module.app is None and not module.requests
    assert call.cancelled() and finished == []


@pytest.mark.asyncio
async def test_off_lets_a_short_call_finish_first(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "DRAIN_S", 5, raising=False)
    release, started, finished = asyncio.Event(), asyncio.Event(), []
    module = Module({"id": "stock", "name": "Stock"}, tmp_path, lambda *a: native_app(release, started, finished))
    await module.set_enabled(True)
    call = asyncio.create_task(module.request("POST", "/api/agent/call", json={}))
    await asyncio.wait_for(started.wait(), 2)
    stopping = asyncio.create_task(module.set_enabled(False))
    await asyncio.sleep(0.05)
    assert not stopping.done()                                  # draining, not refusing
    release.set()
    await asyncio.wait_for(stopping, 2)
    assert (await call).status_code == 200 and finished == ["done"] and module.app is None


@pytest.mark.asyncio
async def test_a_call_while_stopping_is_refused(tmp_path):
    release, started, finished = asyncio.Event(), asyncio.Event(), []
    module = Module({"id": "stock", "name": "Stock"}, tmp_path, lambda *a: native_app(release, started, finished))
    await module.set_enabled(True)
    await module.set_enabled(False)
    with pytest.raises(Exception) as error:
        await module.request("POST", "/api/agent/call", json={})
    assert getattr(error.value, "status_code", None) == 409

@pytest.mark.asyncio
async def test_off_clears_the_module_when_native_shutdown_raises(tmp_path):
    @asynccontextmanager
    async def lifespan(app):
        yield
        raise RuntimeError("native shutdown failed")

    module = Module({"id": "shipments"}, tmp_path, lambda *_: FastAPI(lifespan=lifespan))
    await module.set_enabled(True)
    with pytest.raises(RuntimeError, match="native shutdown failed"):
        await module.set_enabled(False)
    assert module.status()["enabled"] is False
    assert "native shutdown failed" in module.status()["error"]
    assert module.app is module.stack is None
    with pytest.raises(Exception) as error:
        await module.request("GET", "/api/health")
    assert getattr(error.value, "status_code", None) == 409
