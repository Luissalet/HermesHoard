"""Local cross-module search. Results use the same addresses as family links."""
import asyncio
from collections import Counter
from urllib.parse import unquote, urlsplit

from phileas_hoard.action import fold

from .today import item


TOOL = {
    "name": "hermes_search",
    "description": "Search local records by text or family address, with previews and counts by kind.",
    "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "kind": {"type": "string"}}, "required": ["query"]},
    "annotations": {"readOnlyHint": True},
}

QUERIES = {
    "shipments": {
        "shipment": """SELECT id, coalesce(nullif(label, ''), nullif(item, ''), nullif(merchant, ''), tracking_number) AS title,
                              item, merchant AS context, tracking_number, order_ref, status, eta_likely AS date FROM shipments""",
        "trip": "SELECT id, title, destination AS context, start_date AS date FROM trips",
        "segment": """SELECT id, trim(coalesce(from_name, '') || ' ' || coalesce(to_name, '')) AS title,
                             carrier, number, booking_ref, from_code, to_code, provider AS context,
                             coalesce(nullif(dep_local, ''), start_date) AS date FROM segments""",
    },
    "products": {
        "watcher": "SELECT id, name AS title, mode AS status FROM watchers",
        "target": """SELECT id, coalesce(nullif(label, ''), nullif(last_title, ''), host) AS title, last_title,
                            retailer AS context, host, sku, ean, last_state AS status, last_price AS price, last_currency AS currency FROM targets""",
    },
}
LIMIT = 24
PREVIEW = ("context", "date", "status", "price", "currency", "tracking_number")


def address(query):
    if not query.lower().startswith("hoard://"):
        return None
    try:
        uri = urlsplit(query)
    except ValueError:
        return None
    _, _, path = uri.path.partition("/")
    kind, _, ident = path.partition("/")
    for module, types in QUERIES.items():
        if ident and kind in types and uri.netloc.lower() in ("hermes", "phileas" if module == "shipments" else "tantalus"):
            return module, kind, unquote(ident)
    return None


def matches(db, queries, phrase, ident=None):
    words = phrase.split()
    hits = []
    for kind, sql in queries.items():
        rows = db.query(sql) if ident is None else db.query(sql + " WHERE id = ?", (ident,))
        for row in rows:
            title = fold(row["title"])
            text = " ".join(fold(row[key]) for key in row.keys() if key != "id")
            if ident is not None or all(word in text for word in words):
                rank = 0 if title == phrase else 1 if title.startswith(phrase) else 2 if phrase in title else 3
                preview = {key: row[key] for key in PREVIEW if key in row.keys() and row[key] not in (None, "")}
                hits.append((rank, title, item(kind, row["id"], row["title"], preview=preview)))
    return hits


async def module_matches(module, queries, phrase, ident=None):
    app = module.app
    if app is None or module.stopping:
        return "off", []
    try:
        db = app.state.services.store.db
        return "ready", await asyncio.to_thread(matches, db, queries, phrase, ident)
    except Exception:
        return ("off" if module.stopping or module.app is not app else "error"), []


async def search(modules, query, kind=""):
    direct = address(query.strip())
    if direct is not None:
        module, target, ident = direct
        state, rows = await module_matches(modules[module], {target: QUERIES[module][target]}, "", ident)
        return {"items": [row[2] for row in rows], "count": len(rows), "counts": {target: len(rows)} if rows else {},
                "modules": {module: state}, "direct": True}
    phrase = " ".join(fold(query).split())
    if not phrase:
        return {"items": [], "count": 0, "counts": {}, "modules": {}}
    sections = await asyncio.gather(*(module_matches(modules[key], queries, phrase) for key, queries in QUERIES.items()))
    hits = [row for _, section_hits in sections for row in section_hits]
    counts = Counter(row[2]["kind"] for row in hits)
    rows = sorted((row for row in hits if not kind or row[2]["kind"] == kind), key=lambda hit: (hit[0], hit[1], hit[2]["uri"]))
    return {"items": [row[2] for row in rows[:LIMIT]], "count": len(rows), "counts": dict(counts),
            "modules": {key: state for key, (state, _) in zip(QUERIES, sections)}}


def install(app, modules):
    @app.get("/api/search")
    async def find(query: str = "", kind: str = ""):
        return await search(modules, query, kind)
