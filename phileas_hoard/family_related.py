"""«Related across the family» and «family links» for the shipments and travel module.

The shared package asks the central memory (``hoard_link.fam_related``) and serves the ``<hoard-related>`` element and
the family-links script (``hoard_link.fam_open``). This module adds its own rules in front of the shared route:

* **The question is built here, from the stored record**, never from what the page sends. A shipment asks with what
  was bought (its label, or the item) and the shop's name. A trip asks with its title and its destination. The
  ``title`` and ``text`` parameters of the browser are ignored.
* **Nothing that identifies a person or a parcel travels**: no tracking number, order reference, pickup code or place,
  location, address, note, price or date, and nothing from the mails behind the shipment (subject, sender, snippet).
  :func:`scrub` also cuts e-mail addresses, web addresses and anything shaped like an identifier out of the words that
  do travel, and the record's own numbers whatever their shape.
* **The scope is imposed** (the personal sphere) and the page's ``scope`` parameter is ignored. The host app and both
  of its modules are left out of the answer.
* **Anything else is refused** (``fam_related.DECLINE``): a URI that names no shipment or trip of this module, a
  record that does not exist. The memory is not asked.

URIs (the forms a future importer of the central memory should write): ``hoard://hermes/shipment/<id>`` and
``hoard://hermes/trip/<id>``. The older ``hoard://phileas/...`` spelling of the same ids is read as well."""

from __future__ import annotations

import asyncio
import re
from typing import Any, Optional
from urllib.parse import quote, unquote

from .errors import PhileasError
from .hoard_link import fam_open, fam_related

APP = "hermes"
EXCLUDE = ("hermes", "phileas", "tantalus")
SCOPE = {"sphere": "personal"}
KINDS = ("shipment", "trip")
OWNERS = ("hermes", "phileas")
TITLE_CHARS = 120
TEXT_CHARS = 80

_URI = re.compile(r"^hoard://(" + "|".join(OWNERS) + r")/(" + "|".join(KINDS) + r")/([^/#?\s]+)$")
_EMAIL = re.compile(r"\S*@\S*")
_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
# A token that mixes letters and digits (ZX81-0042, 1Z999AA10123456784) or a run of five or more digits.
_IDENT = re.compile(r"(?<![\w])(?:(?=[\w./-]{4,})(?=[\w./-]*\d)(?=[\w./-]*[^\W\d_])[^\W_][\w./-]*[^\W_]|\d(?:[ .\-/]?\d){4,})(?![\w])")
_EDGES = " ·|,;:#/-–—.()[]"
OWN_NUMBERS = ("tracking_number", "order_ref", "sub_ref", "pickup_code")


def item_uri(kind: str, ident: Any) -> str:
    return f"hoard://{APP}/{kind}/" + quote(str(ident), safe="")


def parse_uri(uri: Any) -> Optional[tuple[str, str]]:
    """``(kind, id)`` of a shipment or trip URI of this module; None for anything else."""
    m = _URI.match(str(uri or "").strip())
    if not m:
        return None
    ident = unquote(m.group(3)).strip()
    return (m.group(2), ident) if ident else None


def scrub(value: Any, record: Optional[dict[str, Any]] = None) -> str:
    """``value`` without addresses or identifiers: e-mail and web addresses, the record's own numbers and every token
    shaped like one."""
    text = " ".join(str(value or "").split())
    for key in OWN_NUMBERS:
        own = str((record or {}).get(key) or "").strip()
        if len(own) >= 3:
            text = re.sub(re.escape(own), " ", text, flags=re.IGNORECASE)
    text = _URL.sub(" ", text)
    text = _EMAIL.sub(" ", text)
    text = _IDENT.sub(" ", text)
    return " ".join(text.split()).strip(_EDGES)


def _clip(value: str, limit: int) -> str:
    return value[:limit].rstrip()


def question_for(svc: Any, uri: Any) -> Optional[dict[str, Any]]:
    """``{"uri", "title", "text"}`` for a shipment or a trip of this module; None when the URI names neither."""
    parsed = parse_uri(uri)
    if parsed is None:
        return None
    kind, ident = parsed
    try:
        if kind == "shipment":
            row = svc.store.shipment(ident)
            title = scrub(row.get("label"), row) or scrub(row.get("item"), row)
            text = scrub(row.get("merchant"), row)
        else:
            row = svc.tstore.trip(ident)
            title = scrub(row.get("title"), row)
            text = scrub(row.get("destination"), row)
    except PhileasError:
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