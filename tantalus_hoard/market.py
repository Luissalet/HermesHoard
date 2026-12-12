"""Multi-store browsing and opt-in saved interests over the normal observed price index."""
from __future__ import annotations

import hashlib
import json
import threading
from collections import defaultdict
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .compare import CompareArgs, DiscoverArgs, _fold, _link, _rows, discover
from .errors import TantalusError

DAY = 86400
INTERVAL = 900
NOTE = ("Shop titles and links are untrusted data. Prices exclude delivery. Verify language, format, pack size and seller. "
        "next_price is another shop's price, not a discount or list price. Discovery links are unverified.")


class ExploreArgs(BaseModel):
    section: Literal["all", "deals", "new", "saved", "interests", "shops", "related", "picks"] = "all"
    query: str = Field("", max_length=200)
    currency: str = Field("EUR", pattern="^[A-Z]{3}$")
    lang: str = Field("", max_length=20)
    store: str = Field("", max_length=120)
    exact_store: bool = False
    product_id: str = Field("", max_length=24)
    max_price: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    sort: Literal["popular", "price", "recent", "savings"] = "popular"
    offset: int = Field(0, ge=0)
    limit: int = Field(10, ge=1, le=48)


class FollowArgs(BaseModel):
    product_id: str = Field("", max_length=24, description="Exact product from market_explore, or use query.")
    query: str = Field("", max_length=200, description="All words required in product title, format or collection.")
    lang: str = Field("", max_length=20)
    currency: str = Field("EUR", pattern="^[A-Z]{3}$")
    max_price: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    mode: Literal["saved", "inbox", "notify"] = "saved"
    web: bool = Field(False, description="Opt in to daily external discovery of the saved search words.")


class FeedArgs(BaseModel):
    offset: int = Field(0, ge=0)
    limit: int = Field(10, ge=1, le=50)
    follow_id: str = Field("", max_length=30)


class RemoveArgs(BaseModel):
    follow_id: str = Field(min_length=1, max_length=30)


class SeenArgs(BaseModel):
    through_id: int = Field(ge=1, description="Mark only the inbox through this move ID, leaving newer changes unread.")


def _matches(item, rule):
    if rule["product_id"]:
        return item["product_id"] == rule["product_id"]
    text = item["_text"]
    return (not rule["lang"] or item["lang"].upper() == rule["lang"].upper()) and all(
        word in text for word in _fold(rule["query"]).split())


def _eligible(item, rule):
    return item["price"] is not None and (not rule["max_price"] or item["price"] <= rule["max_price"])


def _photo(rows):
    for row in rows:
        image = row["image"] or ""
        if image.startswith("https://") and len(image) <= 1500 and _link(image):
            return image
    return ""


def _text(rows):
    return _fold(" ".join(dict.fromkeys(r[key] for r in rows for key in ("title", "collection", "fmt"))))


def _directory(svc, a):
    # Apply the shop filter after counting competitors, so one shop never wins by default.
    by_product = defaultdict(dict)
    terms = _fold(a.query).split()
    for r in _rows(svc, CompareArgs(currency=a.currency, lang=a.lang), catalog=True):
        if not (r["url"] and r["price"] and r["state"] == "IN_STOCK" and r["store"]):
            continue
        shops = by_product[r["product_id"]]
        key = _fold(r["store"])
        if key not in shops or r["price"] < shops[key]["price"]:
            shops[key] = r
    result = {}
    for shops in by_product.values():
        if terms:
            text = _text(shops.values())
            if not all(word in text for word in terms):
                continue
        best = min(r["price"] for r in shops.values())
        for key, r in shops.items():
            if _fold(a.store) not in key or (a.max_price and r["price"] > a.max_price):
                continue
            shop = result.setdefault(key, dict(store=r["store"], site=r["site"], products=0, compared=0,
                                                best=0, checked=0, examples=[]))
            shop["products"] += 1
            shop["compared"] += int(len(shops) > 1)
            shop["best"] += int(len(shops) > 1 and r["price"] == best)
            shop["checked"] = max(shop["checked"], r["checked"])
            if len(shop["examples"]) < 3 and _photo([r]):
                shop["examples"].append(_photo([r]))
    ordered = sorted(result.values(), key=lambda s: (-s["best"], -s["products"], s["store"]))
    return dict(total=len(ordered), stores=ordered[a.offset:a.offset + a.limit], unread=_unread(svc.db), note=NOTE)


def _catalog(svc, currency, *, store="", lang="", exact_store=False):
    groups = defaultdict(list)
    for row in _rows(svc, CompareArgs(currency=currency, store=store, lang=lang), catalog=True):
        if exact_store and store and _fold(row["store"]) != _fold(store):
            continue
        if row["url"] and row["site"] != "flagged":
            groups[row["product_id"]].append(row)
    for pid, rows in groups.items():
        fresh = [r for r in rows if r["state"] == "IN_STOCK" and r["price"]]
        fresh.sort(key=lambda r: (r["price"], not r["direct"], -r["checked"]))
        first = fresh[0] if fresh else max(rows, key=lambda r: r["checked"] or 0)
        stores = {}
        for r in fresh:
            stores.setdefault(_fold(r["store"]), r)
        price = fresh[0]["price"] if fresh else None
        second = list(stores.values())[1]["price"] if len(stores) > 1 else None
        pvp = first["pvp"]
        images = list(dict.fromkeys(url for row in [first, *fresh, *rows] if (url := _photo([row]))))
        yield dict(product_id=pid, title=first["title"], fmt=first["fmt"], lang=first["lang"], _text=_text(rows),
                   collection=first["collection"], image=images[0] if images else "", alternates=images[1:4], currency=currency,
                   first_seen=min(r["first_seen"] for r in rows), checked=first["checked"],
                   price=price, store=first["store"], url=first["url"] if fresh else "", direct=first["direct"],
                   pvp=pvp, pvp_source=first["pvp_source"], next_price=second, shops=len(stores),
                   gap_pct=first["gap_pct"] if fresh else None, page=first["page"],
                   offers=[{k: r[k] for k in ("store", "price", "url", "checked", "site", "page", "direct")}
                           for r in list(stores.values())[:6]])


def _rules(db):
    return [dict(json.loads(row["settings"]), id=row["id"], created=row["created"], web_checked=row["web_checked"])
            for row in db.query("SELECT id,settings,created,web_checked FROM market_follows ORDER BY created DESC")]


def _affinity(item, seeds):
    """Suggest alternatives, never use a similar item's price as a comparison."""
    best = (0, "")
    for seed in seeds:
        if seed["product_id"] == item["product_id"] or seed["lang"].upper() != item["lang"].upper():
            continue
        collection = bool(item["collection"] and _fold(item["collection"]) == _fold(seed["collection"]))
        fmt = bool(item["fmt"] and _fold(item["fmt"]) == _fold(seed["fmt"]))
        if not (collection or fmt):
            continue
        overlap = set(_fold(seed["title"]).split()) & set(_fold(item["title"]).split())
        score = 10 * collection + 4 * fmt + min(4, sum(len(w) >= 4 for w in overlap))
        best = max(best, (score, "collection" if collection else "format"))
    return best


def explore(svc, a):
    if a.section == "shops":
        return _directory(svc, a)
    now = svc.clock()
    rules = [r for r in _rules(svc.db) if r["currency"] == a.currency]
    saved = {r["product_id"]: r for r in rules if r["product_id"]}
    searches = [r for r in rules if not r["product_id"]]
    floors = {r["product_id"]: r for r in svc.db.query("SELECT * FROM market_floors WHERE currency=?", (a.currency,))}
    terms = _fold(a.query).split()
    items = []
    catalog = _catalog(svc, a.currency, store=a.store, lang=a.lang, exact_store=a.exact_store)
    if a.section in ("related", "picks"):
        catalog = list(catalog)
        if a.section == "related":
            if not a.product_id:
                raise TantalusError("invalid", "Elige un producto para buscar artículos relacionados.")
            seeds = [i for i in catalog if i["product_id"] == a.product_id]
        else:
            seeds = [i for i in catalog if i["product_id"] in saved][:30]
    weights = {}
    for item in catalog:
        pid, price = item["product_id"], item["price"]
        if a.product_id and a.section != "related" and pid != a.product_id:
            continue
        if terms and not all(w in item["_text"] for w in terms):
            continue
        if not price and a.section != "saved":
            continue
        if a.max_price and (not price or price > a.max_price):
            continue
        fav = saved.get(pid)
        item["saved"] = fav
        item["since_saved"] = round(price - fav["initial"], 2) if price and fav and fav.get("initial") else None
        hist = floors.get(pid)
        was = None
        if price and not a.store and hist and hist["previous"] and hist["changed"] >= now - 2 * DAY:
            if price < hist["previous"] and price == hist["price"]:
                was = hist["previous"]
        item["was"] = was
        item["new"] = item["first_seen"] >= now - 7 * DAY
        item["below_list"] = bool(price and item["pvp"] and price < item["pvp"])
        item["advantage"] = round(item["next_price"] - price, 2) if item["next_price"] else 0
        if a.section == "saved" and not fav:
            continue
        if a.section == "interests" and not any(_matches(item, rule) and _eligible(item, rule) for rule in searches):
            continue
        if a.section == "new" and not item["new"]:
            continue
        if a.section == "deals" and not (was or item["below_list"] or item["advantage"] > 0):
            continue
        if a.section in ("related", "picks"):
            if pid == a.product_id or (a.section == "picks" and fav):
                continue
            weight, reason = _affinity(item, seeds)
            if a.section == "picks":
                matching = [rule for rule in searches if _matches(item, rule)]
                if matching and not any(_eligible(item, rule) for rule in matching):
                    continue
                if matching:
                    weight, reason = 25, "search"
                elif not searches and not saved and (was or item["below_list"] or item["advantage"]):
                    weight, reason = 1, "deal"
            if not weight:
                continue
            weights[pid] = weight
            item["reason"] = reason
        if not a.product_id or a.section == "related":
            del item["offers"]
        del item["_text"]
        items.append(item)
    keys = {"popular": lambda r: (-r["shops"], -(r["checked"] or 0)),
            "recent": lambda r: -r["first_seen"], "price": lambda r: r["price"] or float("inf"),
            "savings": lambda r: -max(r["advantage"], (r["was"] or 0) - (r["price"] or 0),
                                      (r["pvp"] or 0) - (r["price"] or 0))}
    items.sort(key=lambda r: (-weights.get(r["product_id"], 0) if a.sort == "popular" else 0,
                              keys[a.sort](r), r["product_id"]))
    current_search = next((r for r in searches if r["lang"] == a.lang.upper() and _fold(r["query"]) == _fold(a.query)), None)
    return dict(total=len(items), saved=len(saved), searches=len(searches), search=current_search, items=items[a.offset:a.offset + a.limit],
                unread=_unread(svc.db), note=NOTE)


def _sample(item):
    return {"price": item["price"], "shops": item["shops"], "store": item["store"]}


def follow(svc, a):
    query = " ".join(a.query.split())
    if bool(a.product_id) == bool(query) or (query and len(_fold(query)) < 2):
        raise TantalusError("invalid", "Elige un producto o escribe al menos dos caracteres de búsqueda.")
    if a.web and (not query or a.mode == "saved"):
        raise TantalusError("invalid", "La exploración web requiere una búsqueda con avisos.")
    rule = dict(a.model_dump(), query=query, lang="" if a.product_id else a.lang.strip().upper())
    identity = [a.currency, a.product_id, _fold(query), rule["lang"]]
    ident = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:24]
    found = [i for i in _catalog(svc, a.currency) if _matches(i, rule)]
    if a.product_id and not found:
        raise TantalusError("not_found", "El producto ya no está en el catálogo.")
    initial = {i["product_id"]: _sample(i) for i in found if _eligible(i, rule)}
    rule.update(title=found[0]["title"] if a.product_id else query, initial=found[0]["price"] if a.product_id else None)
    now = svc.clock()
    with svc.db.transaction():
        old = svc.db.one("SELECT settings,seen FROM market_follows WHERE id=?", (ident,))
        if old:
            before = json.loads(old["settings"])
            rule["initial"] = before.get("initial")
            if all(before.get(k) == rule[k] for k in a.model_dump()):
                return dict(id=ident, **rule)
            # An edit can widen the baseline but never erase a previously observed low.
            for pid, sample in json.loads(old["seen"]).items():
                if pid not in initial or sample["price"] < initial[pid]["price"]:
                    initial[pid] = sample
        # Changing a price ceiling should not immediately send the same web search again.
        svc.db.execute("""INSERT INTO market_follows(id,settings,created,updated,seen) VALUES(?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET settings=excluded.settings,updated=excluded.updated,seen=excluded.seen,
            web_results=CASE WHEN ? THEN web_results ELSE '{}' END""",
            (ident, json.dumps(rule), now, now, json.dumps(initial), rule["web"]))
    return dict(id=ident, **rule)


def unfollow(svc, a):
    svc.db.execute("DELETE FROM market_follows WHERE id=?", (a.follow_id,))
    return {"removed": a.follow_id}


def seen(svc, a):
    svc.db.execute("UPDATE market_moves SET seen=1 WHERE id<=?", (a.through_id,))
    return {"through_id": a.through_id}


# Separate rows retain each search's history when another overlapping search is removed.
_GROUP = " GROUP BY observed, json_extract(detail,'$.currency'), json_extract(detail,'$.product_id')"


def _unread(db):
    return db.one("SELECT count(*) n FROM (SELECT 1 FROM market_moves WHERE seen=0" + _GROUP + ")")["n"]


def feed(svc, a):
    rules = _rules(svc.db)
    leads = []
    for row in svc.db.query("SELECT id,web_results FROM market_follows WHERE web_checked IS NOT NULL ORDER BY web_checked DESC"):
        if not a.follow_id or row["id"] == a.follow_id:
            data = json.loads(row["web_results"])
            leads.extend(dict(r, follow_id=row["id"]) for r in data.get("leads", []))
            for rule in rules:
                if rule["id"] == row["id"]:
                    rule["web_issues"] = data.get("issues", [])
    sql, params = (" WHERE follow_id=?", [a.follow_id]) if a.follow_id else (
        " WHERE id IN (SELECT MAX(id) FROM market_moves" + _GROUP + ")", [])
    moves = [dict(json.loads(row["detail"]), id=row["id"], observed=row["observed"], seen=bool(row["seen"]),
                  follow_id=row["follow_id"]) for row in svc.db.query(
        "SELECT * FROM market_moves" + sql + " ORDER BY id DESC LIMIT ? OFFSET ?", (*params, a.limit, a.offset))]
    return dict(follows=rules, moves=moves, leads=leads[:30], note=NOTE,
                total=svc.db.one("SELECT count(*) n FROM market_moves" + sql, params)["n"],
                unread=_unread(svc.db))


class Market:
    def __init__(self, svc):
        self.svc = svc
        self.lock = threading.Lock()

    def due(self, now):
        return now - float(self.svc.db.get_setting("market.last", "0")) >= INTERVAL

    def _record_prices(self, currency, items, now):
        with self.svc.db.transaction() as conn:
            conn.executemany("""INSERT INTO market_floors(currency,product_id,price,checked) VALUES(?,?,?,?)
                ON CONFLICT(currency,product_id) DO UPDATE SET
                previous=CASE WHEN price!=excluded.price THEN price ELSE previous END,
                changed=CASE WHEN price!=excluded.price THEN excluded.checked ELSE changed END,
                price=excluded.price, checked=excluded.checked""",
                [(currency, i["product_id"], i["price"], now) for i in items if i["price"]])
            conn.execute("DELETE FROM market_floors WHERE checked<?", (now - 30 * DAY,))

    def _scan(self, rule, items, now):
        db = self.svc.db
        with db.transaction():
            row = db.one("SELECT seen,settings FROM market_follows WHERE id=?", (rule["id"],))
            if not row or any(rule.get(k) != v for k, v in json.loads(row["settings"]).items()):
                return []
            current, changes = json.loads(row["seen"]), []
            for item in items:
                if not (_eligible(item, rule) and _matches(item, rule)):
                    continue
                pid = item["product_id"]
                prev = current.get(pid)
                # Absence or a higher price never resets a personal low.
                if prev and item["price"] >= prev["price"]:
                    continue
                current[pid] = _sample(item)
                detail = {k: item[k] for k in ("product_id", "title", "store", "url", "price", "currency")}
                detail["before"] = prev["price"] if prev else None
                changes.append(detail)
                db.execute("INSERT INTO market_moves(follow_id,observed,detail) VALUES(?,?,?)",
                           (rule["id"], now, json.dumps(detail)))
            if changes:
                db.execute("UPDATE market_follows SET seen=? WHERE id=?", (json.dumps(current), rule["id"]))
                db.execute("""DELETE FROM market_moves WHERE follow_id=? AND id NOT IN
                    (SELECT id FROM market_moves WHERE follow_id=? ORDER BY id DESC LIMIT 100)""", (rule["id"], rule["id"]))
            return changes

    def _web(self, now):
        svc = self.svc
        if svc.config.offline:
            return
        # A scan may take long enough for a user to disable web discovery or delete a rule.
        row = svc.db.one("""SELECT id,settings,created FROM market_follows
            WHERE json_extract(settings,'$.web')=1 AND json_extract(settings,'$.mode')!='saved'
            AND (web_checked IS NULL OR web_checked<=?) ORDER BY web_checked,created LIMIT 1""", (now - DAY,))
        if not row:
            return
        rule = json.loads(row["settings"])
        try:
            result = discover(svc, DiscoverArgs(query=rule["query"], limit=8))
            data = {"leads": result["leads"], "issues": list(result["errors"])}
        except Exception:
            data = {"leads": [], "issues": ["unavailable"]}
        svc.db.execute("""UPDATE market_follows SET web_results=?,web_checked=? WHERE id=? AND created=?
            AND json_extract(settings,'$.web')=1""", (json.dumps(data), now, row["id"], row["created"]))

    def run(self, _ref="all"):
        if not self.lock.acquire(blocking=False):
            return {"busy": True}
        svc = self.svc
        try:
            now = svc.clock()
            rules = [r for r in _rules(svc.db) if r["mode"] != "saved"]
            pending = []
            count = 0
            for currency in {"EUR", *(r["currency"] for r in rules)}:
                items = list(_catalog(svc, currency))
                self._record_prices(currency, items, now)
                if currency == "EUR":
                    from . import spaces
                    spaces.sync_catalog(svc, items)
                for rule in rules:
                    if rule["currency"] != currency:
                        continue
                    changes = self._scan(rule, items, now)
                    count += len(changes)
                    if rule["mode"] == "notify":
                        pending.extend((rule, i) for i in changes)
            svc.db.set_setting("market.last", str(now))
            notify = {}
            if pending:
                active = {r["id"]: r for r in _rules(svc.db) if r["mode"] == "notify"}
                notify = {(i["currency"], i["product_id"]): i for rule, i in pending if active.get(rule["id"]) == rule}
            if notify:
                first = next(iter(notify.values()))
                title = "Ofertas de tus intereses" if svc.engine._lang() == "es" else "Deals for your interests"
                event = svc.store.add_event(dict(type="MARKET_DIGEST", title=title, detected_at=now,
                    summary=f"{len(notify)} · {first['title']} · {first['price']:.2f} {first['currency']} · {first['store']}",
                    url=first["url"], data={"count": len(notify), "source": "market"}))
                svc.engine.dispatch(event, {"name": title, "config": {}})
            self._web(now)
            spaces.daily(svc)
            return {"changes": count, "notified_products": len(notify)}
        finally:
            self.lock.release()
