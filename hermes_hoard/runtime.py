"""One ASGI process with explicit, independently owned module lifetimes.

Catalog discovery never imports an engine. A disabled module has no database
connection, worker, collector, watcher or listening socket.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, StrictBool, ValidationError


DRAIN_S = 10.0     # how long turning a module off waits for calls in flight before cancelling them

from . import offline, shell
from .link_health import ALIAS_PROBES, alias_probe_call, cold_alias_catalogue


def without_codes(data):
    """The board for an agent: the pickup codes stay on the page (``shipment_get`` gives one when the person asks)."""
    for row in data["shipments"]["needs"]:
        if row.pop("code", ""):
            row["has_code"] = True
    return data


PASSED = ("x-agent-id", "x-agent-session", "x-hoard-mode", "x-hoard-proposal")     # who calls, and whether its changes wait apart


class Compress(GZipMiddleware):
    """Text goes compressed (a phone on mobile data loads a page with a third of the bytes); files keep their exact bytes and ranges."""

    async def __call__(self, scope, receive, send):
        whole = scope["type"] == "http" and (re.search(r"/(trip-files|material|asset|image|file|media)\b", scope["path"]) or scope["path"].endswith((".png", ".ico", ".woff2", ".jpg", ".pdf", ".zip")))
        await (self.app if whole else super().__call__)(scope, receive, send)


class Forever(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


class Toggle(BaseModel):
    enabled: StrictBool


class Module:
    def __init__(self, spec, data_dir, factory):
        self.spec = spec
        self.data_dir = Path(data_dir)
        self.factory = factory
        self.app = None
        self.stack = None
        self.lock = asyncio.Lock()
        self.error = ""
        self.requests = {}
        self.stopping = False
        self.desired = False
        self.revision = 0

    def status(self):
        return {**self.spec, "enabled": self.app is not None,
                "data_dir": str(self.data_dir), "error": self.error}

    async def set_enabled(self, enabled, revision=None):
        async with self.lock:
            if revision is not None and revision != self.revision:
                return self.status()
            if enabled == (self.app is not None):
                return self.status()
            self.error = ""
            if enabled:
                stack = AsyncExitStack()
                try:
                    app = await asyncio.to_thread(self.factory, self.spec["id"], self.data_dir)
                    await stack.enter_async_context(app.router.lifespan_context(app))
                except Exception as exc:
                    await stack.aclose()
                    self.error = f"{type(exc).__name__}: {exc}"
                    raise
                self.app, self.stack = app, stack
            else:
                # Close before reporting OFF; calls share this lock and cannot
                # resume or queue new work while shutdown is in progress.
                self.stopping = True
                try:
                    pending = list(self.requests)
                    for task in pending:
                        if self.requests.get(task):
                            task.cancel()
                    if pending:
                        # calls in flight get a grace period; one that hangs must not keep the module on forever
                        _, late = await asyncio.wait(pending, timeout=DRAIN_S)
                        for task in late:
                            task.cancel()
                        if late:
                            await asyncio.gather(*late, return_exceptions=True)
                    await self.stack.aclose()
                except Exception as exc:
                    self.error = f"{type(exc).__name__}: {exc}"
                    raise
                finally:
                    self.app = self.stack = None
                    self.stopping = False
            return self.status()

    async def request(self, method, path, **kwargs):
        # the lock only covers the check: held for the whole call, a slow call would keep OFF waiting behind it
        task = asyncio.current_task()
        async with self.lock:
            if self.app is None or self.stopping:
                raise HTTPException(409, detail={"error": "module_disabled", "module": self.spec["id"]})
            app = self.app
            self.requests[task] = False
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
                return await client.request(method, path, **kwargs)
        finally:
            self.requests.pop(task, None)


def _local_path(stored, data_dir, windows=os.name == "nt"):
    """A module's saved data folder, usable on this computer, or None (= the default). ``modules.json`` keeps absolute paths;
    when the data folder was copied to another operating system (the Hub moves Hermes between Windows and a Linux Spark),
    a foreign path is re-rooted under this data folder from its ``native`` part, and anything else foreign is ignored."""
    if not stored:
        return None
    text = str(stored)
    drive = len(text) > 2 and text[1] == ":" and text[0].isalpha()
    foreign = (not windows and drive) or (windows and text.startswith("/"))
    if not foreign:
        return Path(text)
    parts = [p for p in text.replace("\\", "/").split("/") if p]
    return data_dir.joinpath(*parts[parts.index("native"):]) if "native" in parts else None


def _text(path):
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def link_health_definition(product):
    return {"name": product + "_link_health",
            "description": "Check the HTTP tool connection. Comprobar la conexión HTTP de herramientas.",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
            "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False}}


def create_runtime(*, name, product, root, data_dir, specs, factory, port, proposals=None):
    root, data_dir = Path(root), Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    token_path = data_dir / "mcp-token"
    if not token_path.exists():
        token_path.write_text(secrets.token_hex(32), encoding="utf-8")
    token = token_path.read_text(encoding="utf-8").strip()
    os.environ["HERMES_FAMILY_TOKEN_FILE"] = str(token_path)              # the modules speak to the Hub with it (their manifests say so)
    settings_path = data_dir / "modules.json"
    saved = json.loads(settings_path.read_text(encoding="utf-8")) if settings_path.exists() else {}
    paths = saved.get("data_paths", {})
    modules = {s["id"]: Module(s, _local_path(paths.get(s["id"]), data_dir) or data_dir / s["id"], factory) for s in specs}
    from . import family_materials, proposals as proposal_kit
    proposals = proposals or proposal_kit.create(data_dir)
    proposals.modules = modules
    for key, module in modules.items():
        module.desired = key in saved.get("enabled", [])
    catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    by_name = {t["name"]: t for t in catalog}

    if product == "talos":
        from funes_hoard.sources import NATIVE_SOURCES, SourceCallError
        for source, target in (("argus", "screen"), ("echo", "clipboard"), ("scribe", "audio")):
            async def native_source(path, payload, key=target):
                module = modules[key]
                if module.app is None:
                    raise SourceCallError("disabled")
                native_token = (module.data_dir / "mcp-token").read_text(encoding="utf-8").strip()
                try:
                    response = await module.request("GET" if payload is None else "POST", path,
                        json=payload, headers={"Host": f"127.0.0.1:{port}", "Authorization": "Bearer " + native_token})
                except HTTPException as exc:
                    raise SourceCallError("disabled") from exc
                if response.status_code >= 400:
                    raise SourceCallError(f"http_{response.status_code}")
                return response.json()
            NATIVE_SOURCES[source] = native_source

    def persist():
        payload = {"enabled": [k for k, m in modules.items() if m.desired], "data_paths": paths}
        temp = settings_path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(settings_path)

    @asynccontextmanager
    async def lifespan(app):
        try:
            for key in saved.get("enabled", []):
                if key in modules:
                    try:
                        await modules[key].set_enabled(True)
                    except Exception:
                        pass  # The dashboard displays the module's error; others remain usable.
            notebook.start()
            yield
        finally:
            await asyncio.to_thread(notebook.close)
            for module in reversed(list(modules.values())):
                if module.app is not None:
                    await module.set_enabled(False)
            proposals.close()

    app = FastAPI(title=name, lifespan=lifespan)
    app.add_middleware(Compress)
    # Besides loopback, the names listed in HERMES_ALLOWED_HOSTS ("*.ts.net" when the Hub publishes Hermes on a tailnet).
    from tantalus_hoard.hoard_link.guard import parse_allowed_hosts
    from phileas_hoard.hoard_link import fam_gestures
    allowed_hosts = tuple(parse_allowed_hosts(os.environ.get("HERMES_ALLOWED_HOSTS", "")))
    app.state.modules = modules
    app.state.token = token
    app.state.data_dir = data_dir
    from . import (
        board, destination_search, expenses, family_intake, itinerary_archive, journal, pickup_agenda, pickup_deadlines, preparation_agenda,
        preparation_board, preparations,
        product_memory, purchase_handoffs, purchase_lines, purchases,
        receipt_history, saved_searches, search, segment_departure, segment_departure_agenda, shipment_transfers, today, trip_budget, trip_sources,
    )
    expense_lock = asyncio.Lock()
    pickup_lock = asyncio.Lock()
    itinerary_lock = asyncio.Lock()
    handoff_lock = asyncio.Lock()
    expenses.install(app, modules, expense_lock)
    purchases.install(app, modules)
    purchase_lines.install(app, modules)
    purchase_handoffs.install(app, modules, handoff_lock)
    destination_search.install(app, modules)
    shipment_transfers.install(app, modules, handoff_lock)
    preparations.install(app, modules)
    preparation_board.install(app, modules)
    preparation_agenda.install(app, modules, handoff_lock)
    segment_departure.install(app, modules)
    segment_departure_agenda.install(app, modules, handoff_lock)
    product_memory.install(app, modules)
    board.install(app, modules)
    today.install(app, modules)
    receipt_history.install(app, modules)
    family_intake.install(app, modules)
    search.install(app, modules)
    pickup_deadlines.install(app, modules, pickup_lock)
    pickup_agenda.install(app, modules, handoff_lock)
    itinerary_archive.install(app, modules, itinerary_lock)
    trip_budget.install(app, modules)
    trip_sources.install(app, modules)
    saved_search_path = data_dir / "saved-searches.json"
    saved_searches.install(app, saved_search_path)
    notebook = journal.install(app, modules, data_dir, proposals)
    family_materials.install(app, modules, notebook.family)
    fam_gestures.install_fastapi(app, app_id=product, name=name, root=root)

    @app.middleware("http")
    async def local_request_guard(request, call_next):
        # Reuse the family's established host/origin protection.
        from .native import check_request
        verdict = check_request(request.method, dict(request.headers), port, allowed_hosts, strict_ports=True)
        if verdict:
            return JSONResponse({"error": verdict[1]}, status_code=verdict[0])
        probe_response = await alias_probe_call(request, token, modules)
        if probe_response is not None:
            return probe_response
        if request.url.path in ("/api/copilot/info", "/api/copilot/proxy"):
            # The canonical launcher uses root URLs; keep each native page's
            # original assistant identity and persisted conversation space.
            try:
                referer = urlsplit(request.headers.get("referer", ""))
            except ValueError:
                referer = None
            if referer is not None and (referer.scheme, referer.netloc.lower()) == (request.url.scheme, request.url.netloc.lower()):
                key = referer.path.split("/", 2)[1] if referer.path.startswith("/") else ""
                if key in modules and referer.path.startswith("/" + key + "/"):
                    from .native_response import NativeResponse
                    return NativeResponse(modules[key], request.url.path.lstrip("/"), name=name, product=product, on_quit=persist)
        return await call_next(request)

    def authorize(request):
        auth = request.headers.get("authorization", "")
        if not secrets.compare_digest(auth, "Bearer " + token):
            raise HTTPException(401, "Invalid token")

    proposal_kit.install(app, proposals, authorize)

    def module_for(key):
        if key not in modules:
            raise HTTPException(404, "Unknown module")
        return modules[key]

    @app.get("/api/health")
    async def health():
        return {"service": product + "-hoard", "name": name, "version": "1.0.0", "status": "healthy",
                "modules": [m.status() for m in modules.values()]}

    @app.get("/api/modules")
    async def module_list():
        return {"name": name, "modules": [m.status() for m in modules.values()]}

    @app.put("/api/modules/{key}")
    async def toggle_module(key: str, body: Toggle):
        module = module_for(key)
        module.revision += 1
        revision = module.revision
        module.desired = body.enabled
        persist()
        try:
            result = await module.set_enabled(body.enabled, revision)
        except Exception as exc:
            if module.revision == revision:
                module.desired = False
            persist()
            raise HTTPException(503, f"No se pudo activar el modulo: {exc}") from exc
        persist()
        return result

    @app.post("/api/modules/stop-all")
    async def stop_all():
        requests = []
        for module in modules.values():
            module.revision += 1
            module.desired = False
            requests.append((module, module.revision))
        persist()
        for module, revision in requests:
            await module.set_enabled(False, revision)
        persist()
        return await module_list()

    link_health = link_health_definition(product)
    controls = [
        link_health,
        {"name": product + "_modules", "description": "List modules, their enabled state and data locations. Does not start engines.",
         "inputSchema": {"type": "object", "properties": {}}},
        {"name": product + "_set_module", "description": "Explicitly enable or disable one module. All modules default OFF. Enable only when the user requests this function.",
         "inputSchema": {"type": "object", "properties": {"module": {"type": "string", "enum": list(modules)}, "enabled": {"type": "boolean"}}, "required": ["module", "enabled"]}},
    ]

    @app.get("/api/agent/tools")
    async def tools():
        return {"service": product + "-hoard", "tools": tools_list(),
                "instructions": "Independent modules, all OFF on first use. Never enable a collector merely to discover its tools. Existing tool names and schemas are preserved."}

    def tools_list():
        return (controls
                + [purchases.TOOL, expenses.TOOL, today.TOOL, board.TOOL, search.TOOL, pickup_deadlines.TOOL, itinerary_archive.TOOL, trip_budget.TOOL,
                   preparation_agenda.TOOL, preparation_agenda.BATCH_TOOL, preparation_board.TOOL,
                   segment_departure.EDIT_TOOL, segment_departure_agenda.TOOL]
                + preparations.TOOLS + product_memory.TOOLS + family_intake.TOOLS + saved_searches.TOOLS + trip_sources.TOOLS
                + purchase_lines.TOOLS + purchase_handoffs.TOOLS + pickup_agenda.TOOLS + shipment_transfers.TOOLS
                + [destination_search.TOOL, today.PENDING_TOOL, receipt_history.TOOL] + journal.TOOLS + proposals.catalog()
                + [{k: v for k, v in t.items() if k not in ("module", "native_name")} for t in catalog])

    host_writes = None

    def _apart(tool, args, payload, headers):
        """A call that belongs to a proposal: the common ``proposal_*`` tools, and the host's own writes when the agent works apart.
        None = run it as always. The modules' tools go through the same store in their own router."""
        nonlocal host_writes
        said = lambda key, header: str(payload.get(key) or headers.get(header) or "").strip()  # noqa: E731
        agent, session = said("agent", "x-agent-id"), said("session", "x-agent-session")
        mode, wanted = str(args.pop("_mode", "") or said("mode", "x-hoard-mode")).lower(), str(args.pop("_proposal", "") or said("proposal", "x-hoard-proposal"))
        try:
            if proposals.has_tool(tool):
                return proposals.call_tool(tool, args, agent=agent, session=session)
            if "shipments" not in modules or modules["shipments"].app is None or not (mode or wanted or session):
                return None
            if host_writes is None:
                host_writes = {t["name"] for t in tools_list() if t["name"] not in by_name and not (t.get("annotations") or {}).get("readOnlyHint")}
            if tool in host_writes:
                if tool in proposal_kit.HOST_TOOLS:
                    run = proposals.plan(tool, args, write=True, agent=agent, session=session, mode=mode, proposal=wanted, reason=str(payload.get("reason") or ""))
                    return run() if run is not None else None
                if mode == "propose" or wanted:
                    return JSONResponse({"error": f"{tool} cannot be kept as a proposal, so it was not run.", "code": "proposals_unsupported",
                                         "hint": "Tell the person what you would change, or repeat it without the proposal if they agree."}, status_code=409)
            return None
        except (proposal_kit.AppError, proposal_kit.PhileasError) as error:
            return JSONResponse(error.to_dict(), status_code=int(getattr(error, "status", 400)))

    @app.post("/api/agent/call")
    async def call(request: Request):
        authorize(request)
        payload = await request.json()
        tool, args = payload.get("name"), payload.get("arguments") or {}
        if proposals.has_tool(tool) or tool not in by_name:
            apart = await asyncio.to_thread(_apart, tool, args, payload, request.headers)
            if apart is not None:
                return apart
        if tool == link_health["name"]:
            if payload.get("arguments") not in (None, {}):
                raise HTTPException(400, "Link health takes no arguments.")
            return {"ok": True, "app": product, "status": "ready"}
        if tool == product + "_modules":
            return await module_list()
        if tool in journal.NAMES:
            return await asyncio.to_thread(journal.call, notebook, tool, args)
        if tool == product + "_set_module":
            return await toggle_module(args.get("module"), Toggle(enabled=args.get("enabled")))
        if tool == today.TOOL["name"]:
            return await today.all_sections(modules)
        if tool == board.TOOL["name"]:
            return without_codes(await board.board(modules))
        if tool == preparation_board.TOOL["name"]:
            try:
                return await preparation_board.board(modules, preparation_board.BoardQuery.model_validate(args))
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_preparation_board") from exc
        if tool == receipt_history.TOOL["name"]:
            try:
                query = receipt_history.HistoryQuery.model_validate(args)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_receipt_history") from exc
            return await receipt_history.history(modules, query)
        if tool == today.PENDING_TOOL["name"]:
            try:
                return await today.receipt_page(modules, today.ReceiptPage.model_validate(args))
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_receipt_page") from exc
        if tool in purchase_lines.OPERATIONS:
            try:
                return purchase_lines.call(modules, tool, args)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_purchase_lines") from exc
        if tool == purchase_lines.PROJECT_TOOL["name"]:
            try:
                return await purchase_lines.set_project(modules, purchase_lines.ProjectEdit.model_validate(args))
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_purchase_project") from exc
        if tool == purchase_lines.ITEM_TOOL["name"]:
            try:
                return await purchase_lines.set_inventory_item(modules, purchase_lines.InventoryItemEdit.model_validate(args))
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_purchase_item") from exc
        if tool in purchase_handoffs.OPERATIONS or tool == purchase_handoffs.BATCH_TOOL["name"]:
            try:
                return await purchase_handoffs.call(modules, handoff_lock, tool, args)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_purchase_handoff") from exc
        if tool == segment_departure.EDIT_TOOL["name"]:
            try:
                return segment_departure.edit(modules, segment_departure.DepartureEdit.model_validate(args))
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_departure_plan") from exc
        if tool == segment_departure_agenda.TOOL["name"]:
            try:
                return await segment_departure_agenda.publish(modules, handoff_lock, segment_departure_agenda.DepartureSend.model_validate(args))
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_departure_agenda") from exc
        if tool in pickup_agenda.SCHEMAS:
            try:
                return await pickup_agenda.call(modules, handoff_lock, tool, args)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_pickup_agenda") from exc
        if tool == preparation_agenda.TOOL["name"]:
            try:
                return await preparation_agenda.publish(modules, handoff_lock, preparation_agenda.PreparationSend.model_validate(args))
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_preparation_agenda") from exc
        if tool == preparation_agenda.BATCH_TOOL["name"]:
            try:
                body = preparation_agenda.PreparationBatch.model_validate(args)
                return await preparation_agenda.publish_batch(modules, handoff_lock, body)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_preparation_agenda") from exc
        if tool in ("shipment_transfers", "shipment_transfer_resume"):
            try:
                if tool == "shipment_transfers":
                    return shipment_transfers.list_transfers(modules, purchase_lines.ShipmentQuery.model_validate(args))
                return await shipment_transfers.resume(modules, handoff_lock, shipment_transfers.TransferRef.model_validate(args))
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_shipment_transfer") from exc
        if tool == destination_search.TOOL["name"]:
            try:
                return await destination_search.search(modules, destination_search.DestinationQuery.model_validate(args))
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_destination_search") from exc
        if tool == search.TOOL["name"]:
            return await search.search(modules, str(args.get("query") or ""), str(args.get("kind") or ""))
        if tool == "hermes_saved_searches":
            return saved_searches.listing(saved_search_path)
        if tool == "hermes_saved_search_set":
            body = saved_searches.SavedSearch(query=str(args.get("query") or ""), kind=str(args.get("kind") or ""),
                                             remove=args.get("remove") is True)
            return saved_searches.change(saved_search_path, body)
        if tool == pickup_deadlines.TOOL["name"]:
            return await pickup_deadlines.save(modules, str(args.get("shipment") or ""), pickup_lock)
        if tool == itinerary_archive.TOOL["name"]:
            return await itinerary_archive.archive(modules, str(args.get("trip") or ""), itinerary_lock)
        if tool == trip_budget.TOOL["name"]:
            try:
                body = trip_budget.BudgetEdit.model_validate(args)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_trip_budget") from exc
            return trip_budget.save(modules, body)
        if tool == "watcher_family_search":
            return await family_intake.search(modules, str(args.get("query") or ""))
        if tool == "trip_family_search":
            return await family_intake.search(modules, str(args.get("query") or ""), module="shipments")
        if tool == "trip_family_source_set":
            try:
                body = trip_sources.SourceEdit.model_validate(args)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_trip_source") from exc
            return trip_sources.change(modules, body)
        if tool == "watcher_from_family":
            return await family_intake.create(modules, str(args.get("source") or ""))
        if tool == purchases.TOOL["name"]:
            try:
                body = purchases.PurchaseShipment.model_validate(args)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_purchase_shipment") from exc
            return purchases.register(modules, body)
        if tool in ("trip_preparations", "trip_preparation_set", "trip_preparation_sources", "trip_preparations_copy"):
            schema, run = {
                "trip_preparations": (preparations.TripRef, preparations.run),
                "trip_preparation_set": (preparations.PreparationEdit, preparations.run),
                "trip_preparation_sources": (preparations.TripRef, preparations.sources),
                "trip_preparations_copy": (preparations.PreparationCopy, preparations.copy_tasks),
            }[tool]
            try:
                body = schema.model_validate(args)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_preparation") from exc
            return run(modules, body)
        if tool in ("product_memory_get", "product_memory_save"):
            try:
                body = product_memory.ProductRef.model_validate(args)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_product_address") from exc
            return await product_memory.run(modules, body.source, save=tool == "product_memory_save")
        if tool == expenses.TOOL["name"]:
            try:
                body = expenses.Expense.model_validate(args)
            except ValidationError as exc:
                raise HTTPException(422, detail="invalid_shipment_expense") from exc
            return await expenses.save(modules, body, expense_lock)
        if tool not in by_name:
            raise HTTPException(404, "Unknown tool")
        module = modules[by_name[tool]["module"]]
        payload["name"] = by_name[tool].get("native_name", tool)
        module_token_file = module.data_dir / "mcp-token"
        module_token = module_token_file.read_text(encoding="utf-8").strip() if module_token_file.exists() else ""
        response = await module.request("POST", "/api/agent/call", json=payload,
                                        headers={"Host": f"127.0.0.1:{port}", "Authorization": "Bearer " + module_token,
                                                 **{h: request.headers[h] for h in PASSED if h in request.headers}})
        return JSONResponse(response.json(), status_code=response.status_code)

    mark = offline.build_mark(root / "web", root.parent / "phileas_hoard" / "static", root.parent / "tantalus_hoard" / "static")
    app.state.build = mark
    page = shell.page(_text(root / "web" / "index.html"), mark)
    worker = offline.worker(_text(root / "web" / "sw.js"), mark, catalog)

    @app.get("/")
    async def index():
        return HTMLResponse(page, headers={"Cache-Control": "no-cache"})

    @app.get("/sw.js")
    @app.get("/shipments/sw.js")
    @app.get("/products/sw.js")
    async def service_worker(request: Request):
        scope = request.url.path.removesuffix("sw.js")
        return Response(worker, media_type="application/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": scope})

    @app.get("/manifest.webmanifest")
    async def web_manifest():
        return JSONResponse(shell.MANIFEST, media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})

    from .native import install_copilot
    install_copilot(app, product, str(data_dir), app_name=name, inject=False)

    # the same files under a name that changes with every build: a phone keeps them for good and never mixes two builds
    app.mount(f"/static/v-{mark}", Forever(directory=root / "web"), name="static-build")
    app.mount("/static", StaticFiles(directory=root / "web"), name="static")

    @app.api_route("/{key}/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"])
    async def module_route(key: str, path: str, request: Request):
        module = module_for(key)
        if module.app is None and not path.startswith("api/"):
            return RedirectResponse("/#" + key, status_code=303)
        from .native_response import NativeResponse
        probe = ALIAS_PROBES.get(key) if request.method == "GET" and path.rstrip("/") == "api/agent/tools" else None
        if probe and module.app is None:
            return JSONResponse(cold_alias_catalogue(root, key, probe, catalog))
        return NativeResponse(module, path, name=name, product=product, on_quit=persist, append_tool=probe)

    return app
