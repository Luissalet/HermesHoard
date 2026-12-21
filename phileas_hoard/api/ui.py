"""Routes for the bundled web UI.

The dashboard has its own endpoint (it is what the app shows on entry); everything else goes through
``POST /api/ui/call`` with ``{name, arguments}``, which runs the same tool handlers the assistant uses, uncapped.
The request guard (same-origin JSON only) protects these routes; the Bearer token is for the MCP bridge.
"""

from __future__ import annotations

import time
from datetime import date
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from ..agent_tools import TOOLS_BY_NAME, tool_catalog
from ..hoard_link import family
from .deps import services, tool

router = APIRouter(prefix="/api")


class CallBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    arguments: dict[str, Any] | None = None


@router.get("/dashboard")
def dashboard(request: Request):
    return services(request).dashboard()


@router.post("/dashboard/visit")
def visit(request: Request):
    return services(request).mark_visit()


@router.get("/ui/tools")
def ui_tools():
    return {"tools": [t["name"] for t in tool_catalog()]}


@router.post("/ui/call")
def ui_call(request: Request, body: CallBody):
    if body.name not in TOOLS_BY_NAME:
        return {"error": f"Unknown tool: {body.name}"}
    t0 = time.monotonic()
    ok, error = False, ""
    try:
        result = tool(request, body.name, body.arguments)
        ok = True
        return result
    except Exception as exc:  # noqa: BLE001 — re-raised: the app's exception handlers shape the response
        error = str(exc)[:200]
        raise
    finally:
        family.record_call(body.name, ok, int((time.monotonic() - t0) * 1000), caller="ui", error=error)


@router.get("/shipments/ics")
def shipments_ics_file(request: Request, date_from: date | None = None, date_to: date | None = None):
    from ..shipment_calendar import calendar
    return _ics_response(calendar(services(request), date_from, date_to))


@router.get("/shipments/{sid}")
def shipment_detail(request: Request, sid: str):
    return services(request).detail(sid)


@router.get("/trip-files/{fid}")
def trip_file(request: Request, fid: str, download: bool = False):
    """The file itself. Its address never changes content, so a phone can keep it for when there is no network."""
    row = services(request).trip_files.get(fid)
    return FileResponse(row["path"], media_type=row["mime"], filename=row["name"],
                        content_disposition_type="inline" if row["opens"] and not download else "attachment",
                        headers={"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})


@router.get("/trip-files/{fid}/page/{number}")
def trip_file_page(request: Request, fid: str, number: int):
    return FileResponse(services(request).trip_files.page(fid, number), media_type="image/png",
                        headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.post("/trip-files")
async def trip_file_add(request: Request, name: str = "", trip: str = "", segment: str = ""):
    """The body is the file (what a phone's file or camera picker gives)."""
    data = await request.body()
    return await run_in_threadpool(lambda: {"file": services(request).trip_files.add(
        data, name, trip=trip, segment=segment, mime=request.headers.get("content-type", ""), source="upload")})


@router.get("/stats")
def stats(request: Request):
    return services(request).stats()


def _ics_response(out: dict[str, Any]) -> Response:
    return Response(out["ics"].encode("utf-8"), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{out["filename"]}"', "Cache-Control": "no-store"})


@router.get("/trips/ics")
def trips_ics(request: Request, trip: str = ""):
    """The calendar file of every upcoming trip (or of ``?trip=<id or title>``)."""
    return _ics_response(services(request).travel.ics(trip))


@router.get("/trips/{tid}/ics")
def trip_ics_file(request: Request, tid: str):
    return _ics_response(services(request).travel.ics(tid))
