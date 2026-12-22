"""Stdio MCP bridge. Discovery reads the shipped catalogue; never starts an app."""
import asyncio
import json
import os
from pathlib import Path

import httpx
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import BlobResourceContents, CallToolResult, EmbeddedResource, ImageContent, TextContent, Tool

ROOT = Path(__file__).resolve().parent
PRODUCT = "talos" if (ROOT / "talos_hoard").exists() else "hermes"
DEFAULT_PORT = 5220 if PRODUCT == "talos" else 5221
app = Server(PRODUCT + "-hoard")


def agent_headers():
    """Who is calling, and whether its changes wait apart as a proposal (``HOARD_AGENT_MODE=propose``)."""
    names = {"HOARD_AGENT_ID": "X-Agent-Id", "HOARD_AGENT_SESSION": "X-Agent-Session", "HOARD_AGENT_MODE": "X-Hoard-Mode", "HOARD_PROPOSAL": "X-Hoard-Proposal"}
    return {header: value for name, header in names.items() if (value := os.environ.get(name, "").strip()) and value.isascii()}


def catalog():
    tools = json.loads((ROOT / (PRODUCT + "_hoard") / "catalog.json").read_text(encoding="utf-8"))
    from hermes_hoard.board import TOOL as board_tool
    from hermes_hoard.destination_search import TOOL as destination_tool
    from hermes_hoard.expenses import TOOL as expense_tool
    from hermes_hoard.family_intake import TOOLS as intake_tools
    from hermes_hoard.itinerary_archive import TOOL as itinerary_tool
    from hermes_hoard.journal.tools import TOOLS as notebook_tools
    from hermes_hoard.pickup_agenda import TOOLS as agenda_tools
    from hermes_hoard.pickup_deadlines import TOOL as pickup_deadline_tool
    from hermes_hoard.preparation_agenda import TOOL as preparation_agenda_tool
    from hermes_hoard.preparation_agenda import BATCH_TOOL as preparation_agenda_batch_tool
    from hermes_hoard.preparation_board import TOOL as preparation_board_tool
    from hermes_hoard.preparations import TOOLS as preparation_tools
    from hermes_hoard.product_memory import TOOLS as memory_tools
    from hermes_hoard.proposals import catalog as proposal_catalog
    from hermes_hoard.purchase_handoffs import TOOLS as purchase_handoff_tools
    from hermes_hoard.purchase_lines import TOOLS as purchase_line_tools
    from hermes_hoard.purchases import TOOL as purchase_tool
    from hermes_hoard.receipt_history import TOOL as receipt_history_tool
    from hermes_hoard.saved_searches import TOOLS as saved_search_tools
    from hermes_hoard.search import TOOL as search_tool
    from hermes_hoard.segment_departure import EDIT_TOOL as departure_edit_tool
    from hermes_hoard.segment_departure_agenda import TOOL as departure_agenda_tool
    from hermes_hoard.shipment_transfers import TOOLS as shipment_transfer_tools
    from hermes_hoard.today import TOOL as today_tool
    from hermes_hoard.today import PENDING_TOOL as pending_receipts_tool
    from hermes_hoard.trip_budget import TOOL as budget_tool
    from hermes_hoard.trip_sources import TOOLS as trip_source_tools
    from importlib import import_module
    specs = import_module(PRODUCT + "_hoard.native").SPECS
    link_health_definition = import_module(PRODUCT + "_hoard.runtime").link_health_definition
    return [
        link_health_definition(PRODUCT),
        {"name": PRODUCT + "_modules", "description": "List modules without starting any engine.", "inputSchema": {"type": "object", "properties": {}}},
        {"name": PRODUCT + "_set_module", "description": "Enable or disable one module explicitly. All modules default OFF; enable only on the user's request.",
         "inputSchema": {"type": "object", "properties": {"module": {"type": "string", "enum": [s["id"] for s in specs]}, "enabled": {"type": "boolean"}}, "required": ["module", "enabled"]}},
        purchase_tool,
        expense_tool,
        today_tool,
        board_tool,
        pending_receipts_tool,
        receipt_history_tool,
        search_tool,
        pickup_deadline_tool,
        preparation_agenda_tool,
        preparation_agenda_batch_tool,
        preparation_board_tool,
        departure_edit_tool,
        departure_agenda_tool,
        itinerary_tool,
        budget_tool,
        destination_tool,
    ] + notebook_tools + proposal_catalog() + preparation_tools + memory_tools + intake_tools + saved_search_tools + trip_source_tools + purchase_line_tools + purchase_handoff_tools + agenda_tools + shipment_transfer_tools + [
        {k: v for k, v in t.items() if k not in {"module", "native_name"}} for t in tools
    ]


@app.list_tools()
async def list_tools():
    return [Tool.model_validate(t) for t in catalog()]


@app.call_tool()
async def call_tool(name, arguments):
    data_dir = Path(os.environ.get(PRODUCT.upper() + "_DATA_DIR") or ROOT / "data")
    token_file = Path(os.environ.get(PRODUCT.upper() + "_TOKEN_FILE") or data_dir / "mcp-token")
    url = os.environ.get(PRODUCT.upper() + "_URL") or f"http://127.0.0.1:{DEFAULT_PORT}"
    meta = next((t for t in catalog() if t["name"] == name), {})
    timeout = float(meta.get("x-timeout-s") or meta.get("inputSchema", {}).get("x-timeout-s") or 180)
    wait = (arguments or {}).get("wait_s")
    if isinstance(wait, (int, float)) and not isinstance(wait, bool):
        timeout = max(timeout, max(0, wait) + 90)
    context = app.request_context
    progress_token = context.meta.progressToken if context.meta else None

    async def progress():
        elapsed = 0
        while True:
            await asyncio.sleep(10)
            elapsed += 10
            await context.session.send_progress_notification(progress_token, progress=elapsed, message=name + " is running")

    beat = asyncio.create_task(progress()) if progress_token is not None else None
    try:
        token = token_file.read_text(encoding="utf-8").strip()
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10), trust_env=False) as client:
            response = await client.post(url.rstrip("/") + "/api/agent/call", json={"name": name, "arguments": arguments or {}},
                                          headers={"Authorization": "Bearer " + token, **agent_headers()})
        body = response.json()
        media = []
        if not response.is_error and name == "web_synthesis" and isinstance(body, dict):
            for file in body.get("report_files", []):
                media.append(EmbeddedResource(type="resource", resource=BlobResourceContents(
                    uri="urn:sha256:" + file["sha256"], mimeType=file["mime"], blob=file.pop("data"))))
        if not response.is_error and name == "web_citation_page" and isinstance(body, dict) and body.get("image"):
            media.append(ImageContent(type="image", mimeType="image/jpeg", data=body.pop("image")))
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(body, ensure_ascii=False)), *media],
                              structuredContent=body if isinstance(body, dict) else None, isError=response.is_error)
    except httpx.TimeoutException:
        body = {"error": "timeout", "tool": name, "outcome_unknown": not meta.get("annotations", {}).get("readOnlyHint", False),
                "message": "The request may still be running. Check its native status before retrying; it was not replayed."}
        return CallToolResult(content=[TextContent(type="text", text=json.dumps(body))], structuredContent=body, isError=True)
    except (OSError, httpx.HTTPError) as exc:
        raise RuntimeError(f"{PRODUCT}_unavailable: start {PRODUCT.title()}'s Hoard explicitly from Hoard Hub. {exc}") from exc
    finally:
        if beat is not None:
            beat.cancel()
            await asyncio.gather(beat, return_exceptions=True)


async def main():
    async with stdio_server() as (reader, writer):
        await app.run(reader, writer, app.create_initialization_options())


try:  # the skills this app carries, for the agent that connects
    from phileas_hoard.hoard_link import skills as _family_skills
    _family_skills.attach(app, 'hermes', root=__file__)
except Exception:  # noqa: BLE001 - the bridge works without them
    pass


if __name__ == "__main__":
    asyncio.run(main())
