"""«Related across the family» and «family links» for the products and deals module.

The shared package asks the central memory (``hoard_link.fam_related``) and serves the ``<hoard-related>`` element and
the family-links script (``hoard_link.fam_open``). This module adds its own rules in front of the shared route:

* **The question is built here, from the stored record**, never from what the page sends. A watcher asks with its
  name. A watched product asks with its label (or the title last read from the shop) and the shop's name. The
  ``title`` and ``text`` parameters of the browser are ignored.
* **No price, budget, threshold, address or note travels**, and neither does the reference of a purchase or of the
  idea a watcher came from. :func:`scrub` also cuts e-mail addresses, web addresses and long numbers (barcodes) out of
  the words that do travel.
* **The scope is imposed** (the personal sphere) and the page's ``scope`` parameter is ignored. The host app and both
  of its modules are left out of the answer.
* **Anything else is refused** (``fam_related.DECLINE``): a URI that names no watcher or product of this module, a
  record that does not exist. The memory is not asked.

URIs (the forms a future importer of the central memory should write): ``hoard://hermes/watcher/<id>`` and
``hoard://hermes/target/<id>``. The older ``hoard://tantalus/...`` spelling of the same ids is read as well."""

from __future__ import annotations

import asyncio
import re
from typing import Any, Optional
from urllib.parse import quote, unquote

from .errors import TantalusError
from .hoard_link import fam_open, fam_related

APP = "hermes"
EXCLUDE = ("hermes", "phileas", "tantalus")
SCOPE = {"sphere": "personal"}
KINDS = ("watcher", "target")
OWNERS = ("hermes", "tantalus")
TITLE_CHARS = 120
TEXT_CHARS = 80

_URI = re.compile(r"^hoard://(" + "|".join(OWNERS) + r")/(" + "|".join(KINDS) + r")/([^/#?\s]+)$")
_EMAIL = re.compile(r"\S*@\S*")
_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_LONG_NUMBER = re.compile(r"(?<![\w])\d(?:[ .\-/]?\d){6,}(?![\w])")
_MONEY = re.compile(r"(?<![\w])(?:[€$£]\s?\d[\d.,]*|\d[\d.,]*\s?(?:€|\$|£|eur|euros?|usd|gbp)(?![\w]))", re.IGNORECASE)
_EDGES = " ·|,;:#/-–—.()[]"


def item_uri(kind: str, ident: Any) -> str:
    return f"hoard://{APP}/{kind}/" + quote(str(ident), safe="")


def parse_uri(uri: Any) -> Optional[tuple[str, str]]:
    """``(kind, id)`` of a watcher or product URI of this module; None for anything else."""
    m = _URI.match(str(uri or "").strip())
    if not m:
        return None
    ident = unquote(m.group(3)).strip()
    return (m.group(2), ident) if ident else None


def scrub(value: Any) -> str:
    """``value`` without e-mail or web addresses, amounts of money or long numbers."""
    text = " ".join(str(value or "").split())
    text = _URL.sub(" ", text)
    text = _EMAIL.sub(" ", text)
    text = _MONEY.sub(" ", text)
    text = _LONG_NUMBER.sub(" ", text)
    return " ".join(text.split()).strip(_EDGES)


def _clip(value: str, limit: int) -> str:
    return value[:limit].rstrip()


def question_for(svc: Any, uri: Any) -> Optional[dict[str, Any]]:
    """``{"uri", "title", "text"}`` for a watcher or a watched product; None when the URI names neither."""
    parsed = parse_uri(uri)
    if parsed is None:
        return None
    kind, ident = parsed
    try:
        if kind == "watcher":
            row = svc.store.watcher(ident)
            title, text = scrub(row.get("name")), ""
        else:
            row = svc.store.target(ident)
            title = scrub(row.get("label")) or scrub(row.get("last_title"))
            text = scrub(row.get("retailer"))
    except TantalusError:
        return None
    if not title:
        title, text = text, ""
    return {"uri": item_uri(kind, row["id"]), "title": _clip(title, TITLE_CHARS) or None, "text": _clip(text, TEXT_CHARS) or None}


def install(app: Any) -> dict[str, Any]:
    """The shared routes (open, element, family links) plus this module's ``GET /api/family/related`` in front."""
    from starlette.responses import JSONResponse

    installed = fam_related.install_fastapi(app, scope=SCOPE, exclude_app=list(EXCLUDE))
    links = fam_open.install_fastapi(app)

    async def related_route(request: Any) -> Any:
        q = request.query_params
        try:
            limit = int(q.get("limit") or fam_related.DEFAULT_LIMIT)
        except ValueError:
            limit = fam_related.DEFAULT_LIMIT
        svc = getattr(request.app.state, "services", None)
        asked = await asyncio.to_thread(question_for, svc, q.get("uri")) if svc is not None else None
        if asked is None:
            body = fam_related.declined("not_an_item")
        else:
            body = await asyncio.to_thread(fam_related.related, uri=asked["uri"], title=asked["title"], text=asked["text"],
                                           scope=SCOPE, exclude_app=list(EXCLUDE), limit=limit)
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    routes = app.router.routes
    before = len(routes)
    app.add_route(fam_related.RELATED_PATH, related_route, methods=["GET"], include_in_schema=False)
    ours = routes[before:]
    del routes[before:]
    routes[0:0] = ours                  # ahead of the shared route of the same path (and of the SPA catch-all)
    return {**installed, "links": links, "question": "record fields", "scope": SCOPE}