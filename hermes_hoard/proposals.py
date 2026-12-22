"""Hermes's proposals: one store for the whole app, over the trips and shipments of its module."""
import asyncio

from fastapi import Request
from fastapi.responses import JSONResponse

from phileas_hoard.agent_tools import TOOLS, call_tool, uncapped
from phileas_hoard.errors import PhileasError
from phileas_hoard.family_proposals import build
from phileas_hoard.hoard_link import fam_proposals, fam_undo
from phileas_hoard.hoard_link.agentkit import AppError

CHANGES = "/api/agent/changes"
HOST_TOOLS = ("trip_preparation_set",)          # tools of the host whose changes are proposed place by place


def _uncapped(svc, name, arguments):
    with uncapped():
        return call_tool(svc, name, arguments)


def create(data_dir):
    """The store. The runtime hangs its ``modules`` on it once they exist."""
    def services():
        app = proposals.modules["shipments"].app
        if app is None:
            raise AppError("module_disabled", "Shipments and trips are off.", hint="Turn them on in Hermes.", status=409)
        return app.state.services
    proposals = build(data_dir, services, call=_uncapped, tools=TOOLS)
    proposals.modules = {}
    return proposals


def install(app, proposals, authorize):
    fam_proposals.install_fastapi(app, proposals)

    async def answer(request, verb, asked):
        """What agents changed in trips and shipments, and undoing any of it: the Hub asks (``docs/commons/undo.md`` of the Hub)."""
        authorize(request)
        body, status = await asyncio.to_thread(lambda: fam_undo.answer(proposals.changes, verb, asked))
        return JSONResponse(body, status_code=status)

    @app.get(CHANGES)
    async def listed(request: Request):
        return await answer(request, "list", dict(request.query_params))

    @app.post(CHANGES + "/{verb}")
    async def undone(request: Request, verb: str):
        if verb not in ("plan", "apply"):
            return JSONResponse({"ok": False, "error": "Not found.", "code": "not_found"}, status_code=404)
        body = await request.json()
        return await answer(request, verb, body if isinstance(body, dict) else {})


def catalog():
    """The common tools without opening any store: for the bridge, which lists them with the app stopped."""
    return build(".", lambda: None, call=_uncapped, tools=()).catalog()
