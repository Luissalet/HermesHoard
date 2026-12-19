"""Passive health tools for the two compatibility routes."""
import json

from fastapi.responses import JSONResponse

from tantalus_hoard.hoard_link.tokens import check_bearer


def _definition(identity):
    return {
        "name": identity + "_link_health",
        "description": "Check the HTTP tool connection. Comprobar la conexión HTTP de herramientas.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False},
    }


ALIAS_PROBES = {"products": _definition("tantalus"), "shipments": _definition("phileas")}
PROBE_NAMES = frozenset(tool["name"] for tool in ALIAS_PROBES.values())


def cold_alias_catalogue(root, key, probe, combined):
    identity = probe["name"].removesuffix("_link_health")
    bridge = root.parent / "compatibility" / identity / "bridge.json"
    if bridge.is_file():
        schemas = [item["schema"] for item in json.loads(bridge.read_text(encoding="utf-8"))["tools"]]
    else:
        # The installable package has the merged catalogue but no compatibility directory.
        schemas = [{**{k: v for k, v in row.items() if k not in ("module", "native_name")},
                    "name": row.get("native_name", row["name"])}
                   for row in combined if row["module"] == key]
    return {"app": identity, "tools": [probe] + [schema for schema in schemas if schema["name"] != probe["name"]]}


async def alias_probe_call(request, owner_token, modules):
    if request.method != "POST":
        return None
    key, _, route = request.url.path.lstrip("/").partition("/")
    probe = ALIAS_PROBES.get(key.lower())
    if probe is None or route.rstrip("/").lower() != "api/agent/call":
        return None
    try:
        body = await request.json()
    except ValueError:
        return None
    name = body.get("name") if isinstance(body, dict) else None
    if not isinstance(name, str) or name not in PROBE_NAMES:
        return None

    if key not in ALIAS_PROBES or route not in ("api/agent/call", "api/agent/call/") or name != probe["name"]:
        return JSONResponse({"error": "Unknown link health tool."}, status_code=404)
    auth = request.headers.get("authorization")
    if not check_bearer(auth, owner_token):
        # Existing alias registrations may still have the native token path.
        try:
            native_token = (modules[key].data_dir / "mcp-token").read_text(encoding="utf-8").strip() if auth else ""
        except (OSError, UnicodeError):
            native_token = ""
        if not check_bearer(auth, native_token):
            return JSONResponse({"error": "Invalid token."}, status_code=401)
    if body.get("arguments") not in (None, {}):
        return JSONResponse({"error": "Link health takes no arguments."}, status_code=400)
    return JSONResponse({"ok": True, "app": name.removesuffix("_link_health"), "status": "ready"})
