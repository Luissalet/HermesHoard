"""Named, independent searches. External findings never enter the product index."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from ipaddress import ip_address
from typing import Literal, Optional
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, Field

from .compare import _fold, _link, _site
from .errors import TantalusError
from .store import host_of

log = logging.getLogger(__name__)


class SpaceArgs(BaseModel):
    space_id: str = Field(min_length=1, max_length=32)


class ListArgs(BaseModel):
    space_id: str = Field("", max_length=32)
    archived: bool = False
    section: Literal["all", "qualified", "pending", "deals", "starred", "inbox", "hidden"] = "all"
    text: str = Field("", max_length=120)
    sort: Literal["priority", "recent", "price", "travel"] = "priority"
    offset: int = Field(0, ge=0)
    limit: int = Field(10, ge=1, le=48)


class SaveArgs(BaseModel):
    space_id: str = Field("", max_length=32)
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["catalog", "web"]
    query: str = Field(min_length=2, max_length=200)
    context: str = Field("", max_length=160, description="Optional extra public search terms for web discovery.")
    exclude: str = Field("", max_length=200, description="Comma separated phrases excluded from automatic discovery.")
    notes: str = Field("", max_length=600)
    max_price: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    origin: str = Field("", max_length=100)
    minutes: Optional[int] = Field(None, ge=1, le=1440)
    daily: bool = False


class EntryArgs(SpaceArgs):
    title: str = Field(min_length=1, max_length=160)
    url: str = Field(max_length=1500)
    notes: str = Field("", max_length=600)
    location: str = Field("", max_length=120)
    minutes: Optional[int] = Field(None, ge=0, le=1440)
    price: Optional[float] = Field(None, ge=0, allow_inf_nan=False)
    preference: Literal["preferred", "normal", "last"] = "normal"
    verified: bool = False


class UpdateArgs(SpaceArgs):
    action: Literal["star", "unstar", "hide", "restore", "read", "archive", "reopen"]
    key: str = Field("", max_length=64)
    through: Optional[float] = Field(None, ge=0, allow_inf_nan=False)


def _space(row):
    if not row:
        raise TantalusError("not_found", "Búsqueda no encontrada.")
    return dict(json.loads(row["settings"]), space_id=row["id"], checked=row["checked"],
                issue=row["issue"], archived=bool(row["archived"]))


def _get(svc, sid, writable=False):
    s = _space(svc.db.one("SELECT * FROM search_spaces WHERE id=?", (sid,)))
    if writable and s["archived"]:
        raise TantalusError("invalid", "Reabre la búsqueda antes de modificarla.")
    return s


def _match(text, s):
    if not all(word in text for word in _fold(s["query"]).split()):
        return False
    return not any(x and (" " + x + " ") in (" " + text + " ") for x in map(_fold, s["exclude"].split(",")))


def _entries(svc, s):
    for row in svc.db.query("SELECT * FROM space_entries WHERE space=?", (s["space_id"],)):
        item = json.loads(row["detail"])
        price, minutes = item.get("price"), item.get("minutes")
        over = bool((s["max_price"] and price is not None and price > s["max_price"]) or
                    (s["minutes"] and minutes is not None and minutes > s["minutes"]))
        eligible = bool(row["present"] and item["verified"] and not over and
                        (not s["max_price"] or price is not None) and (not s["minutes"] or minutes is not None))
        yield dict(item, key=row["key"], starred=bool(row["starred"]), hidden=bool(row["hidden"]),
                   unread=bool(row["unread"]), present=bool(row["present"]), observed=row["seen_at"],
                   qualified=eligible, over=over, low=row["low"])


def _selection(svc, s, args):
    items = list(_entries(svc, s))
    visible = [i for i in items if not i["hidden"] and (i["present"] or i["starred"])]
    groups = dict(all=visible, hidden=[i for i in items if i["hidden"]],
                  qualified=[i for i in visible if i["qualified"]],
                  pending=[i for i in visible if not i["qualified"]],
                  deals=[i for i in visible if i["qualified"] and i.get("deal")],
                  starred=[i for i in visible if i["starred"]], inbox=[i for i in visible if i["unread"]])
    counts = {k: len(v) for k, v in groups.items()}
    terms = _fold(args.text).split()
    results = [i for i in groups[args.section] if not terms or
               all(word in _fold(" ".join(i.get(k) or "" for k in ("title", "location", "notes", "store"))) for word in terms)]
    def rank(i):
        if args.sort == "price":
            return (i["price"] is None, i["price"])
        if args.sort == "travel":
            return (i.get("minutes") is None, i.get("minutes"))
        if args.sort == "recent":
            return (-i["observed"],)
        return (not i["present"], i["over"], not i["qualified"], not i["starred"],
                {"preferred": 0, "normal": 1, "last": 2}[i["preference"]], not i["unread"],
                -i.get("shops", 0), -i["observed"])
    results.sort(key=lambda i: (rank(i), i["key"]))
    return dict(space=s, counts=counts, total=len(results), items=results[args.offset:args.offset+args.limit],
                through=max((i["observed"] for i in visible), default=0))


def read(svc, args):
    with svc.db.transaction():
        if args.space_id:
            return _selection(svc, _get(svc, args.space_id), args)
        rows = svc.db.query("SELECT * FROM search_spaces WHERE archived=? ORDER BY created DESC,id", (int(args.archived),))
        cards = []
        for row in rows[args.offset:args.offset+args.limit]:
            group = _selection(svc, _space(row), ListArgs(limit=3))
            cards.append(dict(group["space"], counts=group["counts"],
                              previews=[{k: i.get(k) for k in ("title","image","alternates","price","location","qualified")}
                                        for i in group["items"]]))
        return dict(total=len(rows), cards=cards)


def _refresh(svc, s, items, baseline=False):
    sid, now = s["space_id"], svc.clock()
    with svc.db.transaction():
        if _get(svc, sid) != s or s["archived"]:
            return
        prev = {r["key"]: r for r in svc.db.query("SELECT * FROM space_entries WHERE space=?", (sid,))}
        matched = set()
        for item in items:
            if not item["price"] or not _match(item["_text"], s):
                continue
            if s["max_price"] and item["price"] > s["max_price"]:
                continue
            pid = item["product_id"]
            matched.add(pid)
            old = prev.get(pid)
            low = min(item["price"], old["low"]) if old else item["price"]
            new = not baseline and (not old or low < old["low"])
            data = {k: item[k] for k in ("product_id","title","image","alternates","price","store","shops","url","lang","checked","pvp","next_price")}
            data.update(verified=True, preference="normal", deal=bool(
                (item["pvp"] and item["price"] < item["pvp"]) or
                (item["next_price"] and item["price"] < item["next_price"]) or
                (old and low < old["low"])))
            if old and item["price"] == old["low"]:
                prior = json.loads(old["detail"])
                if prior.get("was") and now - old["seen_at"] <= 2 * 86400:
                    data.update(was=prior["was"], deal=True)
            if old and low < old["low"]:
                data["was"] = old["low"]
            svc.db.execute("""INSERT INTO space_entries(space,key,detail,seen_at,low,unread) VALUES(?,?,?,?,?,?)
                ON CONFLICT(space,key) DO UPDATE SET detail=excluded.detail,low=excluded.low,present=1,
                seen_at=excluded.seen_at,unread=max(unread,excluded.unread)""",
                (sid, pid, json.dumps(data), now if new or not old else old["seen_at"], low, int(new)))
        for pid in prev.keys() - matched:
            svc.db.execute("UPDATE space_entries SET present=0 WHERE space=? AND key=?", (sid,pid))
        svc.db.execute("UPDATE search_spaces SET checked=? WHERE id=?", (now,sid))


def sync_catalog(svc, items):
    for row in svc.db.query("SELECT * FROM search_spaces WHERE archived=0 AND json_extract(settings,'$.kind')='catalog'"):
        try:
            s = _space(row)
            _refresh(svc, s, items, baseline=s["checked"] is None)
        except Exception:
            log.exception("Search card refresh failed")


def save(svc, args):
    cfg = args.model_dump(exclude={"space_id"})
    for key in ("name", "query", "context", "exclude", "notes", "origin"):
        cfg[key] = cfg[key].strip()
    if not cfg["name"] or len(_fold(cfg["query"])) < 2:
        raise TantalusError("invalid", "Falta el nombre o la consulta.")
    if args.kind == "catalog" and (args.daily or args.minutes or cfg["origin"]):
        raise TantalusError("invalid", "El catálogo no usa distancias ni búsquedas externas.")
    sid = args.space_id or uuid4().hex
    with svc.db.transaction():
        if args.space_id:
            old = _get(svc, sid, True)
            if (old["kind"], old["query"]) != (args.kind, cfg["query"]):
                raise TantalusError("invalid", "Crea otra tarjeta para cambiar de tema.")
            svc.db.execute("UPDATE search_spaces SET settings=?,issue=CASE WHEN issue='running' THEN 'changed' ELSE issue END WHERE id=?",
                           (json.dumps(cfg),sid))
        else:
            svc.db.execute("INSERT INTO search_spaces(id,settings,created) VALUES(?,?,?)",
                           (sid,json.dumps(cfg),svc.clock()))
    if args.kind == "catalog":
        from .market import _catalog
        _refresh(svc, _get(svc, sid), list(_catalog(svc, "EUR")), baseline=True)
    return _get(svc, sid)

def _url(raw):
    url = _link(raw.strip())
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").encode("idna").decode("ascii")
        if not host or parts.port == 0 or parts.username is not None or any(ord(c) < 32 for c in raw):
            raise ValueError
        if ":" in host or host.split(".")[-1].isdigit():
            ip_address(host)
        elif not all(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                     for label in host.split(".")):
            raise ValueError
    except (ValueError, UnicodeError) as exc:
        raise TantalusError("invalid", "Enlace no admitido.") from exc
    if _site(host_of(url)) == "flagged":
        raise TantalusError("invalid", "Enlace no admitido.")
    return parts._replace(fragment="").geturl()


def _add(svc, args, automatic=False, *, discovery=None):
    data = args.model_dump(exclude={"space_id"})
    data.update(url=_url(args.url), title=args.title.strip())
    if discovery:
        data['discovery'] = discovery
    if not data["title"]:
        raise TantalusError("invalid", "Falta el título.")
    key = hashlib.sha256(data["url"].encode()).hexdigest()[:32]
    with svc.db.transaction():
        if _get(svc, args.space_id, True)["kind"] != "web":
            raise TantalusError("invalid", "Usa una búsqueda web.")
        result = svc.db.execute("""INSERT OR IGNORE INTO space_entries(space,key,detail,seen_at,unread)
            VALUES(?,?,?,?,?)""", (args.space_id,key,json.dumps(data),svc.clock(),int(automatic)))
        created = result.rowcount == 1
        if not automatic and not created:
            old = svc.db.one("SELECT detail FROM space_entries WHERE space=? AND key=?", (args.space_id, key))
            source = json.loads(old["detail"]).get("discovery")
            if source:
                data["discovery"] = source
            svc.db.execute("UPDATE space_entries SET detail=? WHERE space=? AND key=?",
                           (json.dumps(data),args.space_id,key))
    return dict(key=key,created=created)


def add(svc, args):
    return _add(svc, args)


def update(svc, args):
    sid = args.space_id
    with svc.db.transaction():
        _get(svc, sid, args.action != "reopen")
        if args.action in ("archive","reopen"):
            svc.db.execute("UPDATE search_spaces SET archived=?,issue=CASE WHEN issue='running' THEN 'changed' ELSE issue END WHERE id=?",
                           (int(args.action == "archive"),sid))
        elif args.action == "read":
            if args.through is None:
                raise TantalusError("invalid", "Falta el límite de lectura.")
            svc.db.execute("UPDATE space_entries SET unread=0 WHERE space=? AND seen_at<=? AND hidden=0", (sid,args.through))
        else:
            field = "hidden" if args.action in ("hide","restore") else "starred"
            result = svc.db.execute(f"UPDATE space_entries SET {field}=? WHERE space=? AND key=?",
                                    (int(args.action in ("hide","star")),sid,args.key))
            if not result.rowcount:
                raise TantalusError("not_found", "Resultado no encontrado.")
    return dict(space_id=sid, action=args.action)


def _search(svc, sid, scheduled):
    if svc.config.offline:
        raise TantalusError("invalid", "Sin conexión.")
    now = svc.clock()
    with svc.db.transaction():
        s = _get(svc, sid, True)
        if s["issue"] == "running" and now - (s["checked"] or 0) < 300:
            return dict(added=0, issue="running")
        if scheduled and (not s["daily"] or s["checked"] and now - s["checked"] < 86400):
            return
        svc.db.execute("UPDATE search_spaces SET checked=?, issue='running' WHERE id=?", (now,sid))
        start = _get(svc, sid)
    try:
        if _get(svc, sid) != start:
            return dict(added=0, issue="changed")
        hits, errors = svc.websearch.search(" ".join(filter(None, (s["query"], s["context"]))), 24)
        issue = "partial" if errors and hits else "unavailable" if errors else ""
    except Exception:
        hits, issue = [], "unavailable"
    added = 0
    with svc.db.transaction():
        if _get(svc, sid) != start:
            svc.db.execute("UPDATE search_spaces SET issue='changed' WHERE id=? AND checked=? AND issue='running'", (sid,now))
            return dict(added=0, issue="changed")
        for hit in hits[:24]:
            if not hit.title or len(hit.url) > 1500 or not _match(_fold(hit.title + " " + (hit.snippet or "")), s):
                continue
            try:
                entry = EntryArgs(space_id=sid, url=hit.url, title=hit.title[:160], notes=(hit.snippet or "")[:450])
                added += int(_add(svc, entry, True)["created"])
            except TantalusError:
                continue
        svc.db.execute("UPDATE search_spaces SET issue=? WHERE id=?", (issue,sid))
    return dict(added=added, issue=issue)


def scan(svc, args):
    s = _get(svc, args.space_id, True)
    if s["kind"] == "web":
        return _search(svc, args.space_id, False)
    from .market import _catalog
    _refresh(svc, s, list(_catalog(svc, "EUR")), baseline=s["checked"] is None)
    return dict(issue="")


def daily(svc):
    if svc.config.offline:
        return
    row = svc.db.one("""SELECT id FROM search_spaces WHERE archived=0 AND json_extract(settings,'$.daily')=1
        AND (checked IS NULL OR checked<=?) ORDER BY checked,created LIMIT 1""", (svc.clock()-86400,))
    if row:
        _search(svc,row["id"],True)
