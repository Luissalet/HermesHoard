"""Local cross-module search. Results use the same addresses as family links."""
import asyncio

from phileas_hoard.action import fold

from .today import item


TOOL = {
    "name": "hermes_search",
    "description": "Search shipments, trips, segments, watchers and products in the active modules.",
    "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    "annotations": {"readOnlyHint": True},
}

QUERIES = {
    "shipments": {
        "shipment": """SELECT id, coalesce(nullif(label, ''), nullif(item, ''), nullif(merchant, ''), tracking_number) AS title,
                              item, merchant, tracking_number, order_ref FROM shipments""",
        "trip": "SELECT id, title, destination FROM trips",
        "segment": """SELECT id, trim(coalesce(from_name, '') || ' ' || coalesce(to_name, '')) AS title,
                             carrier, number, booking_ref, from_code, to_code, provider FROM segments""",
    },
    "products": {
        "watcher": "SELECT id, name AS title FROM watchers",
        "target": "SELECT id, coalesce(nullif(label, ''), nullif(last_title, ''), host) AS title, last_title, retailer, host, sku, ean FROM targets",
    },
}
LIMIT = 24


def matches(db, queries, phrase):
    words = phrase.split()
    hits = []
    for kind, sql in queries.items():
        for row in db.query(sql):
            title = fold(row["title"])
            text = " ".join(fold(row[key]) for key in row.keys() if key != "id")
            if all(word in text for word in words):
                rank = 0 if title == phrase else 1 if title.startswith(phrase) else 2 if phrase in title else 3
                hits.append((rank, title, item(kind, row["id"], row["title"])))
    return hits


async def module_matches(module, queries, phrase):
    app = module.app
    if app is None or module.stopping:
        return "off", []
    try:
        db = app.state.services.store.db
        return "ready", await asyncio.to_thread(matches, db, queries, phrase)
    except Exception:
        return ("off" if module.stopping or module.app is not app else "error"), []


async def search(modules, query):
    phrase = " ".join(fold(query).split())
    if not phrase:
        return {"items": [], "count": 0, "modules": {}}
    sections = await asyncio.gather(*(module_matches(modules[key], queries, phrase) for key, queries in QUERIES.items()))
    rows = sorted((row for _, hits in sections for row in hits), key=lambda hit: (hit[0], hit[1], hit[2]["uri"]))
    return {"items": [row[2] for row in rows[:LIMIT]], "count": len(rows),
            "modules": {key: state for key, (state, _) in zip(QUERIES, sections)}}


def install(app, modules):
    @app.get("/api/search")
    async def find(query: str = ""):
        return await search(modules, query)
