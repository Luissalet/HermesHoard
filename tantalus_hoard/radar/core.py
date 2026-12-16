"""The aggregator radar: shop-by-shop stock and the release calendar for availability watchers.

Some shops cannot be read directly (Carrefour answers Cloudflare 403 even to a headless browser; Toys R Us, Fnac and
PcComponentes too), and a product page per shop never says that something new comes out today. Public stock aggregators
already watch ~190 Spanish and European TCG shops, the big chains included, and publish a release calendar. The radar
reads them for every availability watcher that turns it on (``config.radar.enabled``):

* every cycle: the live feeds (stocktcg.net ``/api/pulse.json``, stocktcg.es home), the pages of the chains the watcher
  cares about (``/tiendas/game``, ``/tiendas/carrefour``...) and the release calendar;
* the release pages of matching releases from a week before to a week after their date (every cycle on release day);
* the product pages (``/p/<slug>``) of the matching products, a few per cycle, oldest first.

Each (shop, product link) is one ``radar_offers`` row. A row that turns buyable raises ``RESTOCK`` / ``PREORDER_OPEN``
with the shop as the retailer; a chain always alerts, any other shop only at a sane price (what the chains normally ask,
see ``Radar.reference``, or the watcher's MSRP × the scalper multiplier) and in an allowed edition language. A chain offer on a site the fetcher
can read (GAME, El Corte Inglés) is checked on the shop's own page before alerting. Releases raise ``RELEASE``: when a
matching release enters the calendar, three days before, and on the day (with where to buy and where it is already gone).
The first cycle of a watcher records everything quietly except a release that is today or within three days.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from statistics import median, median_low
from typing import Any, Callable, Optional

from ..hoard_link.money import format_money
from ..engine import fold, offer_matches
from ..extract import extract, profile_for_host
from ..mail.parse import madrid_offset
from ..model import (BUYABLE, IN_STOCK, MODE_AVAILABILITY, OUT_OF_STOCK, PREORDER, PREORDER_OPEN, RELEASE, RESTOCK, SOLD_OUT,
                     UNKNOWN, Offer)
from ..store import host_of
from .. import rules
from . import direct as dr
from . import mafia as mf
from . import stocktcg as st

log = logging.getLogger("tantalus.radar")

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "sources": [st.SOURCE_NET, st.SOURCE_ES, mf.SOURCE, dr.SOURCE],
    "direct_pages": None,                    # the chains' own listings read directly (None = radar/direct.DEFAULT_PAGES)
    "chains": list(st.CHAIN_SLUGS),          # shop slugs whose stock always alerts
    "languages": ["ES", "EN"],               # edition languages that may alert ("" = unknown is accepted for chains)
    "alert_other_shops": True,               # small shops alert too, at a sane price
    "price_multiplier": None,                # None = the watcher's scalper_multiplier
    "max_products": 24,                      # product pages followed per watcher
    "release_days_before": 3,
    "track_chain_products": True,            # chain products on readable sites become direct targets
    "chains_at_shelf_price": False,          # a chain alerts only near the shelf price (its marketplace sellers resell too)
    "chain_price_slack": 1.15,               # ... up to this much over the usual shelf price of the format
    "min_price": None,                       # offers cheaper than this only log (loose boosters on a watcher of every product)
}
# The usual shelf price in Spain of the formats whose price hardly varies between sets (the dearest of the big chains).
# Collection boxes, decks and displays vary too much: for those only another chain's price for the same product counts.
SHELF_PRICE = {"etb": 69.99, "elite trainer box": 69.99, "booster bundle": 34.99, "mini tin": 16.99, "tin": 29.99, "lata": 29.99,
               "blister": 19.99, "sobre": 6.99, "sobre / pack": 6.99}


def shelf_price(fmt: str) -> Optional[float]:
    return SHELF_PRICE.get(fold(fmt or "").strip())
REFERENCE_SPREAD = 1.35                 # a price this much over the usual one is an outside seller's, not the product's
REFERENCE_MAX_AGE_S = 120 * 86400       # older prices only count when there is nothing newer
# Sealed TCG stock sells out in minutes: a cycle reads only the shop pages that changed signals (about eight requests, one
# every POLITE_INTERVAL_S), so a short cycle stays light for the aggregator. ``radar.interval_min`` /
# ``radar.release_interval_min`` override these.
INTERVAL_MIN = 3           # normal cycle
ENDED_FRESH_S = 3600       # an alert whose offer ended within this window gets the "se acabó" follow-up
RELEASE_DAY_INTERVAL_MIN = 2   # a matching release is today or tomorrow
PRODUCT_REFRESH_MIN = 10   # a product page is fetched at most this often
HOT_PRODUCT_REFRESH_MIN = 5   # ... and this often for a set released today or tomorrow
RELEASE_PAGE_REFRESH_MIN = 60
ES_CALENDAR_REFRESH_MIN = 120
PRODUCTS_PER_CYCLE = 8
MIN_INTERVAL_MIN = 1
POLITE_INTERVAL_S = 4.0    # between two requests to the same aggregator
READABLE_CHAIN_HOSTS = ("game.es", "elcorteingles.es", "carrefour.es")  # carrefour.es through a normal browser window
SLOW_HOSTS = {"carrefour.es": 60}  # check interval (min) for direct targets read through the window

_STATE_ES = {IN_STOCK: "en stock", PREORDER: "preventa", OUT_OF_STOCK: "agotado", UNKNOWN: "sin datos"}
_WEEKDAYS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
_MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def radar_config(watcher: dict[str, Any]) -> dict[str, Any]:
    raw = (watcher.get("config") or {}).get("radar")
    raw = raw if isinstance(raw, dict) else {}
    return {**DEFAULTS, **{k: v for k, v in raw.items() if v is not None}}


def local_today(ts: float) -> date:
    moment = datetime.fromtimestamp(ts, timezone.utc)
    return (moment + timedelta(hours=madrid_offset(moment))).date()


def nice_date(iso: str) -> str:
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{_WEEKDAYS[d.weekday()]} {d.day} {_MONTHS[d.month - 1]}"


def money(price: Optional[float], currency: str = "EUR") -> str:
    """'1.234,56 €' (other currencies by symbol or code); '' without a price."""
    return format_money(price, currency or "EUR") if price is not None else ""


def _augment(text: str, source: str = "", game: str = "") -> str:
    """Matching text: the aggregators write English set names ("30th Celebration"), the watchers Spanish terms."""
    low = fold(text)
    extra = []
    if re.search(r"\b30\s*(?:th|º|o|\.º)\b|30th", low):
        extra.append("30 aniversario")
    if "anniversary" in low or "celebration" in low:
        extra.append("aniversario")
    if source == st.SOURCE_NET or game == "pokemon":
        extra.append("pokemon")
    return " ".join([text, *extra])


class Radar:
    def __init__(self, db: Any, store: Any, engine: Any, fetcher: Any, settings_get: Callable[[str, Optional[str]], Optional[str]],
                 set_setting: Callable[[str, str], None], clock: Callable[[], float] = time.time):
        self.db = db
        self.store = store
        self.engine = engine
        self.fetcher = fetcher
        self.get = settings_get
        self.set = set_setting
        self.clock = clock
        self._lock = threading.Lock()
        self.last_summary: dict[str, Any] = {}
        self._merge_category_links()

    def _merge_category_links(self) -> None:
        """Consolidate existing materialized rows before the first scan, without replaying alerts."""
        with self.db.transaction():
            rows = self.db.query("SELECT * FROM radar_offers WHERE url LIKE '%hipercor.es/%?%' "
                                 "OR url LIKE '%elcorteingles.es/%?%'")
            for old in rows:
                url = st.shop_url(old["url"])
                if url == old["url"] or old["okey"] != old["store_slug"] + "|" + old["url"]:
                    continue
                wid, key = old["watcher_id"], old["store_slug"] + "|" + url
                other = self.db.one("SELECT * FROM radar_offers WHERE watcher_id = ? AND okey = ?", (wid, key))
                keep = old
                if other:
                    # A missing link and its replacement can be recorded in the same scan.
                    def rank(r):
                        return (max(r["last_seen_ts"], r["last_change_ts"]), r["state"] in BUYABLE)

                    keep, drop = sorted((old, other), key=rank, reverse=True)
                    extra = json.loads(drop["extra"] or "{}")
                    views = dict(extra.get("views") or {})
                    extra.update(json.loads(keep["extra"] or "{}"))
                    for page, view in (extra.get("views") or {}).items():
                        if page not in views or view[1] >= views[page][1]:
                            views[page] = view
                    extra["views"] = views
                    self.db.execute("UPDATE radar_offers SET first_seen_ts=?, last_buyable_ts=?, extra=? WHERE id=?",
                                    (min(old["first_seen_ts"], other["first_seen_ts"]),
                                     max(old["last_buyable_ts"] or 0, other["last_buyable_ts"] or 0) or None,
                                     json.dumps(extra, ensure_ascii=False), keep["id"]))
                    self.db.execute("DELETE FROM radar_offers WHERE id=?", (drop["id"],))
                self.db.execute("UPDATE radar_offers SET url=?, okey=? WHERE id=?", (url, key, keep["id"]))
                self.db.execute("UPDATE events SET url=? WHERE watcher_id=? AND url=? AND target_id='' "
                                "AND json_extract(data, '$.expired_at') IS NULL", (url, wid, old["url"]))

    # ================================================================================== scheduling
    def watchers(self) -> list[dict[str, Any]]:
        return [w for w in self.store.watchers(mode=MODE_AVAILABILITY, enabled=True) if radar_config(w)["enabled"]]

    def interval_min(self) -> float:
        today = local_today(self.clock())
        soon = {today.isoformat(), (today + timedelta(days=1)).isoformat()}
        row = self.db.one("SELECT COUNT(*) AS n FROM radar_releases WHERE date IN (?, ?)", tuple(sorted(soon)))
        release = bool(row and row["n"])
        key, default = ("radar.release_interval_min", RELEASE_DAY_INTERVAL_MIN) if release else ("radar.interval_min", INTERVAL_MIN)
        try:
            value = float(self.get(key, "") or default)
        except (TypeError, ValueError):
            value = default
        return max(MIN_INTERVAL_MIN, value)

    def due(self, now: float) -> bool:
        if self.get("radar.paused", "0") == "1" or not self.watchers():
            return False
        nxt = float(self.get("radar.next_run_ts", "0") or 0)
        return now >= nxt

    def run_job(self, _ref: str = "all") -> dict[str, Any]:
        return self.run()

    def status(self) -> dict[str, Any]:
        ws = self.watchers()
        counts = self.db.one("SELECT COUNT(*) AS n, SUM(CASE WHEN state IN ('IN_STOCK','PREORDER') THEN 1 ELSE 0 END) AS b "
                             "FROM radar_offers") or {"n": 0, "b": 0}
        return {"watchers": [{"id": w["id"], "name": w["name"]} for w in ws], "paused": self.get("radar.paused", "0") == "1",
                "last_run_ts": float(self.get("radar.last_run_ts", "0") or 0) or None,
                "next_run_ts": float(self.get("radar.next_run_ts", "0") or 0) or None, "interval_min": self.interval_min(),
                "offers": int(counts["n"] or 0), "buyable": int(counts["b"] or 0), "last": self.last_summary}

    # ================================================================================== the cycle
    def run(self, watcher_id: str = "") -> dict[str, Any]:
        with self._lock:
            now = self.clock()
            run_id = self.store.start_run("radar", watcher_id=watcher_id)
            cache: dict[str, Any] = {}
            summaries = []
            errors: list[str] = []
            for watcher in self.watchers():
                if watcher_id and watcher["id"] != watcher_id:
                    continue
                try:
                    summaries.append(self._run_watcher(watcher, cache))
                except Exception as error:  # noqa: BLE001 - one broken watcher never stops the others
                    log.exception("radar for %s failed", watcher["id"])
                    errors.append(f"{watcher['name']}: {type(error).__name__}: {error}")
            errors += [f"{url}: {err}" for url, err in cache.get("_errors", {}).items()]
            summary = {"watchers": summaries, "errors": errors[:10], "fetched": cache.get("_fetched", 0)}
            self.last_summary = {"ts": now, **{k: summary[k] for k in ("errors", "fetched")},
                                 "events": sum(s.get("events", 0) for s in summaries)}
            self.set("radar.last_run_ts", str(now))
            self.set("radar.next_run_ts", str(now + self.interval_min() * 60))
            self.store.finish_run(run_id, not errors or bool(summaries), summary)
            return summary

    def _run_watcher(self, watcher: dict[str, Any], cache: dict[str, Any]) -> dict[str, Any]:
        cfg = radar_config(watcher)
        now = self.clock()
        today = local_today(now)
        baseline = not (watcher.get("config") or {}).get("radar_baseline_done") and not self.db.one(
            "SELECT 1 FROM radar_offers WHERE watcher_id = ? LIMIT 1", (watcher["id"],))
        sources = set(cfg["sources"])
        chains = [str(c) for c in cfg["chains"]]
        offers: list[st.RadarOffer] = []
        complete_lists: dict[str, set[str]] = {}   # store_slug -> okeys of the in-stock list we read entirely
        releases: list[st.Release] = []
        stats = {"offers": 0, "matched": 0, "events": 0, "releases": 0, "products": 0}

        if st.SOURCE_NET in sources:
            data = self._json(f"{st.NET}/api/pulse.json", cache)
            if data is not None:
                offers += self._tag(f"{st.NET}/api/pulse.json", st.parse_pulse(data), cache)
            for slug in chains:
                html = self._html(f"{st.NET}/tiendas/{slug}", cache)
                if html is None:
                    continue
                _head, rows = st.parse_store_page(html, slug)
                offers += self._tag(f"{st.NET}/tiendas/{slug}", rows, cache)
                complete_lists[slug] = {r.key for r in rows if r.state in BUYABLE}
            html = self._html(f"{st.NET}/lanzamientos", cache)
            if html is not None:
                releases += st.parse_releases(html, today=today)
        if st.SOURCE_ES in sources:
            html = self._html(f"{st.ES}/", cache)
            if html is not None:
                offers += self._tag(f"{st.ES}/", st.parse_es_feed(html), cache)
            if self._page_due(f"{st.ES}/lanzamientos", ES_CALENDAR_REFRESH_MIN, now, cache):
                html = self._html(f"{st.ES}/lanzamientos", cache)
                if html is not None:
                    releases += st.parse_es_releases(html)

        if mf.SOURCE in sources:
            # the second aggregator, for the chains: its page of each (stock first), a few pages while all of it is stock
            for slug in [*chains, *(c for c in mf.EXTRA_CHAINS if c not in chains)]:
                theirs = mf.CHAINS.get(slug)
                first = mf.store_url(theirs) if theirs else ""
                if not theirs or not (first in cache or self._page_due(first, mf.REFRESH_MIN, now, cache)):
                    continue
                rows: list[st.RadarOffer] = []
                complete = False
                for page in range(1, mf.MAX_PAGES + 1):
                    html = self._html(mf.store_url(theirs, page), cache)
                    if html is None:
                        break
                    found, all_buyable = mf.parse_store_page(html, slug, now=now)
                    rows += found
                    if not (found and all_buyable):
                        complete = True
                        break
                # one view per shop whatever page a row was on: rows move between pages as stock comes and goes
                offers += self._tag(first, rows, cache)
                if complete:
                    complete_lists[f"url:{first}"] = {r.key for r in rows if r.state in BUYABLE}

        if dr.SOURCE in sources:
            # the chains' own listings: every product a chain puts up, without waiting for an aggregator to add it
            for spec in dr.pages_for(cfg):
                urls = dr.page_urls(spec)
                # read once per cycle; every watcher gets the rows (a page already read this cycle comes from the cache)
                if not (urls[0] in cache or self._page_due(urls[0], float(spec.get("refresh_min") or 5), now, cache)):
                    continue
                rows, complete = [], False
                for n, url in enumerate(urls):
                    html = self._html(url, cache, tier="auto", min_interval_s=float(spec.get("min_interval_s") or 8))
                    if html is None:
                        break
                    listing = dr.parse(spec, html, url)
                    if not listing.offers and n == 0:
                        cache.setdefault("_errors", {})[url] = "no products read on the page"
                        break
                    rows += listing.offers
                    if not listing.full:
                        complete = True                # the last page of the listing was reached
                        break
                offers += self._tag(urls[0], rows, cache)
                # Ranked Amazon search results rotate. Only an explicit unavailable
                # card proves a sale ended. Missing results lapse quietly.
                if complete and rows and spec.get("parser") != "amazon":
                    complete_lists[f"url:{urls[0]}"] = {r.key for r in rows if r.state in BUYABLE}

        # ------------------------------------------------------------------ releases
        for r in releases:
            if r.date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r.date):
                r.date = ""   # the calendar only gives the month ("2027-01"): no day to count down to yet
        matched_releases = [r for r in releases if self._release_matches(r, watcher)]
        window_lo, window_hi = today - timedelta(days=10), today + timedelta(days=120)
        matched_releases = [r for r in matched_releases if not r.date or window_lo <= date.fromisoformat(r.date) <= window_hi]
        detailed: list[st.Release] = []
        for rel in matched_releases:
            if rel.source != st.SOURCE_NET or not rel.date or not rel.url:
                continue
            days = (date.fromisoformat(rel.date) - today).days
            if -7 <= days <= 14:
                refresh = 0 if abs(days) <= 1 else RELEASE_PAGE_REFRESH_MIN
                if refresh == 0 or self._page_due(rel.url, refresh, now, cache):
                    html = self._html(rel.url, cache)
                    if html is not None:
                        full = st.parse_release_page(html, rel.url, today=today)
                        full.date = full.date or rel.date
                        detailed.append(full)
                        offers += self._tag(rel.url, full.offers, cache)
        stats["releases"] = len(matched_releases)

        # ------------------------------------------------------------------ product pages
        keys = self._product_keys(watcher, offers, cfg)
        due_keys = []
        hot = {o.product_key for r in detailed for o in r.offers if r.date and abs((date.fromisoformat(r.date) - today).days) <= 1}
        for key in keys:
            url = f"{st.NET}/p/{key}"
            if self._page_due(url, HOT_PRODUCT_REFRESH_MIN if key in hot else PRODUCT_REFRESH_MIN, now, cache):
                due_keys.append(key)
        for key in due_keys[:PRODUCTS_PER_CYCLE]:
            url = f"{st.NET}/p/{key}"
            html = self._html(url, cache)
            if html is None:
                continue
            _head, rows = st.parse_product_page(html, url)
            offers += self._tag(url, rows, cache)
            stats["products"] += 1
            complete_lists[f"p:{key}"] = {r.key for r in rows if r.state in BUYABLE}

        # ------------------------------------------------------------------ a page this watcher never read before is its baseline
        # (a page can be old for the radar and new for a watcher: one added later, or a source a watcher did not read yet)
        known_pages: dict[str, bool] = {}
        for o in offers:
            page = (o.extra or {}).get("_page", "")
            if not page or (o.extra or {}).get("quiet"):
                continue
            if page not in known_pages:
                known_pages[page] = baseline or self.db.one(
                    "SELECT 1 FROM radar_offers WHERE watcher_id = ? AND extra LIKE ? LIMIT 1",
                    (watcher["id"], "%" + json.dumps(page)[1:-1] + "%")) is not None
            if not known_pages[page]:
                o.extra = {**o.extra, "quiet": True}

        # ------------------------------------------------------------------ offers -> rows -> events
        terms, must, exclude = self.engine._match_config(watcher)
        stats["offers"] = len(offers)
        matched: list[st.RadarOffer] = []
        done: set[tuple[str, str]] = set()
        for o in offers:
            game = (o.extra or {}).get("game", "")
            probe = Offer(title=_augment(o.match_text(), o.source, game), url=o.url)
            if game and game != "pokemon" and "pokemon" in [fold(m) for m in must]:
                continue
            if not offer_matches(probe, terms, must, exclude):
                continue
            view = (o.key, (o.extra or {}).get("_page", ""))
            if view in done:
                continue
            done.add(view)
            matched.append(o)
        stats["matched"] = len({o.key for o in matched})
        self._retailer_images(watcher, matched, now)
        events = 0
        for o in matched:
            events += self._upsert(watcher, o, cfg, baseline=baseline, now=now)
        stats["gone"] = self._mark_gone(watcher, complete_lists, now)
        stats["lapsed"] = self._lapse(watcher, now)
        stats["ended"] = self._end_alerts(watcher, now)
        for rel in self._merge_releases(matched_releases, detailed):
            events += self._release(watcher, rel, cfg, baseline=baseline, now=now, today=today)
        if baseline:
            cfg_all = dict(watcher.get("config") or {})
            cfg_all["radar_baseline_done"] = True
            self.store.update_watcher(watcher["id"], config=cfg_all)
        if cfg.get("track_chain_products"):
            self._track_chain_products(watcher, [o for o in matched if o.state in BUYABLE])
        stats["events"] = events
        stats["baseline"] = baseline
        return {"watcher": watcher["name"], **stats}

    # ================================================================================== fetching
    def _page_due(self, url: str, minutes: float, now: float, cache: dict[str, Any]) -> bool:
        if url in cache:
            return False
        row = self.db.one("SELECT last_fetch_ts, ok FROM radar_pages WHERE url = ?", (url,))
        return row is None or now - float(row["last_fetch_ts"]) >= minutes * 60 - 5

    def _note_page(self, url: str, ok: bool, error: str = "") -> None:
        self.db.execute("INSERT INTO radar_pages(url, last_fetch_ts, ok, error) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(url) DO UPDATE SET last_fetch_ts = excluded.last_fetch_ts, ok = excluded.ok, error = excluded.error",
                        (url, self.clock(), 1 if ok else 0, error[:300]))

    def _first_time(self, url: str, cache: dict[str, Any]) -> None:
        """A page read for the first time is a baseline: what it lists was there before we looked."""
        if self.db.one("SELECT 1 FROM radar_pages WHERE url = ? AND ok = 1", (url,)) is None:
            cache.setdefault("_new_pages", set()).add(url)

    def _tag(self, url: str, rows: list[st.RadarOffer], cache: dict[str, Any]) -> list[st.RadarOffer]:
        """Remember which page said what (each page is one "view" of a shop offer), and mark the rows of a page read for the
        first time as quiet."""
        new = url in cache.get("_new_pages", set())
        for r in rows:
            r.extra = {**(r.extra or {}), "_page": url, **({"quiet": True} if new else {})}
        return rows

    def _html(self, url: str, cache: dict[str, Any], *, tier: str = "http", min_interval_s: float = POLITE_INTERVAL_S) -> Optional[str]:
        if url in cache:
            return cache[url]
        self._first_time(url, cache)
        fr = self.fetcher.get(url, tier=tier, min_interval_s=min_interval_s)
        cache["_fetched"] = cache.get("_fetched", 0) + 1
        ok = bool(fr.ok and fr.text and not fr.blocked)
        cache[url] = fr.text if ok else None
        if not ok:
            cache.setdefault("_errors", {})[url] = fr.block_reason or fr.error or f"HTTP {fr.status}"
        self._note_page(url, ok, "" if ok else (fr.block_reason or fr.error or f"HTTP {fr.status}"))
        return cache[url]

    def _json(self, url: str, cache: dict[str, Any]) -> Any:
        if url in cache:
            return cache[url]
        self._first_time(url, cache)
        fr, data = self.fetcher.get_json(url, tier="http", min_interval_s=POLITE_INTERVAL_S)
        cache["_fetched"] = cache.get("_fetched", 0) + 1
        if data is None and fr.ok and fr.text:
            data = st.parse_json(fr.text)
        cache[url] = data
        if data is None:
            cache.setdefault("_errors", {})[url] = fr.block_reason or fr.error or f"HTTP {fr.status}"
        self._note_page(url, data is not None, "" if data is not None else (fr.error or f"HTTP {fr.status}"))
        return data

    # ================================================================================== matching
    def _release_matches(self, rel: st.Release, watcher: dict[str, Any]) -> bool:
        terms, must, exclude = self.engine._match_config(watcher)
        if rel.game and rel.game != "pokemon" and "pokemon" in [fold(m) for m in must]:
            return False
        probe = Offer(title=_augment(rel.match_text(), rel.source, rel.game or "pokemon"), url=rel.url)
        return offer_matches(probe, terms, must, exclude)

    def _product_keys(self, watcher: dict[str, Any], offers: list[st.RadarOffer], cfg: dict[str, Any]) -> list[str]:
        terms, must, exclude = self.engine._match_config(watcher)
        keys: list[str] = []
        for o in offers:
            if not o.product_key or o.product_key in keys:
                continue
            probe = Offer(title=_augment(o.match_text(), o.source), url=o.url)
            if offer_matches(probe, terms, must, exclude):
                keys.append(o.product_key)
        for row in self.db.query("SELECT DISTINCT product_key FROM radar_offers WHERE watcher_id = ? AND product_key != '' "
                                 "ORDER BY last_change_ts DESC", (watcher["id"],)):
            if row["product_key"] not in keys:
                keys.append(row["product_key"])
        keys = keys[: int(cfg.get("max_products") or 24)]
        # oldest fetch first, so every product page comes round
        def last(key: str) -> float:
            row = self.db.one("SELECT last_fetch_ts FROM radar_pages WHERE url = ?", (f"{st.NET}/p/{key}",))
            return float(row["last_fetch_ts"]) if row else 0.0
        return sorted(keys, key=last)

    # ================================================================================== offers
    def refresh_products(self, watcher_id: str, urls: list[str], *, corrections: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
        """Refresh known retailer photos without checking stock or issuing alerts."""
        with self._lock:
            watcher = self.store.watcher(watcher_id)
            rows = self.db.query("SELECT * FROM radar_offers WHERE watcher_id = ? AND url IN (" +
                                 ",".join("?" for _ in urls) + ")", [watcher_id, *urls])
            rows = [{**dict(r), "extra": json.loads(r["extra"] or "{}")} for r in rows]
            offers = [st.RadarOffer(**{k: v for k, v in r.items() if k in st.RadarOffer.__dataclass_fields__}) for r in rows]
            for o, r in zip(offers, rows):                     # the stored identity (its link may have been an affiliate redirect)
                o.key_hint = str(r.get("okey") or "").partition("|")[2]
            self._retailer_images(watcher, offers, self.clock(), force=True, corrections=corrections)
            return {"products": [{"url": o.url, "image": o.image, "fmt": o.fmt,
                                   "retailer_verified": bool(o.extra.get("retailer_details", {}).get("image"))} for o in offers]}

    def _retailer_images(self, watcher: dict[str, Any], offers: list[st.RadarOffer], now: float, *, force: bool = False,
                         corrections: Optional[list[dict[str, Any]]] = None) -> None:
        """Prefer the linked product's photo to a shared aggregator format photo.

        Refresh a bounded number per cycle, retaining successful metadata for a day.
        Historical cards for that exact shop URL receive the same corrected photo.
        """
        details = {}
        for o in offers:
            row = self._row(watcher["id"], o.key)
            details[o.key] = (row or {}).get("extra", {}).get("retailer_details", {})
        supplied = {d["url"]: d for d in corrections or []}
        candidates = {o.key: o for o in offers if o.url in supplied or
                      (o.url.startswith("https://") and o.store_slug != "amazon")}
        for detail in supplied.values():
            if not detail.get("image", "").startswith("https://"):
                raise ValueError("Retailer image must use HTTPS")
        pending = sorted((o for o in candidates.values() if not details[o.key].get("corrected") or o.url in supplied),
                         key=lambda o: details[o.key].get("checked_at", 0))
        for o in [o for o in pending if force or now - details[o.key].get("checked_at", 0) >= 86400][:PRODUCTS_PER_CYCLE]:
            detail = {**details[o.key], "checked_at": now}
            if o.url in supplied:
                details[o.key] = {**supplied[o.url], "checked_at": now, "corrected": True}
                continue
            try:
                fr = self.fetcher.get(o.url, tier="http", min_interval_s=POLITE_INTERVAL_S)
                ex = extract(fr, hints={"url": o.url})
                if fr.ok and ex.page_kind == "product" and ex.primary and ex.primary.image:
                    detail.update(image=ex.primary.image, title=ex.primary.title)
            except Exception as error:  # one unreadable retailer must not stop the radar
                log.info("retailer image for %s: %s", o.url, error)
            details[o.key] = detail
        for o in offers:
            detail = details[o.key]
            if detail:
                o.extra["retailer_details"] = detail
            if not detail.get("image"):
                continue
            o.image = detail["image"]
            if re.search(r"\bmini[\s_-]*(?:tin|lata)s?\b", fold(detail.get("title", "") + " " + o.url)):
                o.fmt = "Mini Tin"
            o.fmt = detail.get("fmt") or o.fmt
            row = self._row(watcher["id"], o.key)
            if row:
                extra = {**row["extra"], "retailer_details": detail}
                self.db.execute("UPDATE radar_offers SET image = ?, fmt = ?, extra = ? WHERE id = ?",
                                (o.image, o.fmt, json.dumps(extra, ensure_ascii=False), row["id"]))
            for event in self.db.query("SELECT id, data FROM events WHERE watcher_id = ? AND url = ?",
                                       (watcher["id"], o.url)):
                data = json.loads(event["data"] or "{}")
                if data.get("aggregator") and (data.get("image") != o.image or data.get("fmt") != o.fmt):
                    data.update(image=o.image, fmt=o.fmt)
                    self.store.update_event(event["id"], data=data)

    def _row(self, watcher_id: str, okey: str) -> Optional[dict[str, Any]]:
        row = self.db.one("SELECT * FROM radar_offers WHERE watcher_id = ? AND okey = ?", (watcher_id, okey))
        if row is None:
            return None
        d = dict(row)
        d["extra"] = json.loads(d.get("extra") or "{}")
        return d

    def _upsert(self, watcher: dict[str, Any], o: st.RadarOffer, cfg: dict[str, Any], *, baseline: bool, now: float) -> int:
        chain = o.store_slug in set(cfg["chains"]) or o.store_slug in mf.EXTRA_CHAINS
        row = self._row(watcher["id"], o.key)
        said = o.state if o.state in (IN_STOCK, PREORDER, OUT_OF_STOCK) else UNKNOWN
        extra = {**(row["extra"] if row else {}), **{k: v for k, v in (o.extra or {}).items() if k not in ("quiet", "_page")}}
        # Each page that lists this shop offer is a view; pages can disagree (a release page says "sold out" where the product
        # page lists an invitation) and are read at different times, so the row's state is the best fresh view, not the last one.
        views = dict(extra.get("views") or {})
        page = (o.extra or {}).get("_page", "")
        # A feed card says "restocked at <time>": its word dates from that time, not from when the card was read again,
        # or an old card that stays on the home page would keep the offer "in stock" for ever.
        seen_at = min(now, float(o.seen_ts)) if (page and _is_feed(page) and o.seen_ts) else now
        stale_feed = bool(page and _is_feed(page) and now - seen_at > FEED_VIEW_TTL_S)
        if row and _is_feed(page) and (stale_feed or seen_at < row["last_seen_ts"]):
            # Keep provenance for the catalog without moving a newer observation
            # backwards or refreshing stock and price by rereading an old card.
            self.db.execute("UPDATE radar_offers SET source=? WHERE id=?", (o.source, row["id"]))
            return 0
        confirmed = said in BUYABLE and not stale_feed
        if row and row.get("price") and "price_seen_ts" not in extra:
            extra["price_seen_ts"] = row["last_seen_ts"]
        if o.price is not None:
            extra["price_seen_ts"] = seen_at
        if said == IN_STOCK:
            extra["last_in_stock_ts"] = seen_at
        if page and said != UNKNOWN:
            views[page] = [said, seen_at]
        extra["views"] = _fresh_views(views, now)
        state = _best_view(extra["views"]) or (UNKNOWN if stale_feed else said)
        if o.seen_ts:
            extra["aggregator_seen_ts"] = o.seen_ts
        if row is None:
            self.db.execute(
                "INSERT INTO radar_offers(watcher_id, okey, source, store, store_slug, chain, title, url, product_key, release, set_name, fmt, "
                "lang, image, kind, state, price, currency, first_seen_ts, last_seen_ts, last_change_ts, last_buyable_ts, extra) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (watcher["id"], o.key, o.source, o.store, o.store_slug, 1 if chain else 0, o.title[:300], o.url, o.product_key, o.release,
                 o.set_name, o.fmt, o.lang, o.image, o.kind, state, o.price, o.currency or "EUR", now, seen_at, now,
                 seen_at if said in BUYABLE else None, json.dumps(extra, ensure_ascii=False)))
            prev_state = None
        else:
            prev_state = row["state"]
            changed = state != prev_state and state != UNKNOWN
            self.db.execute(
                "UPDATE radar_offers SET source = ?, store = ?, chain = ?, title = ?, url = CASE WHEN ? != '' THEN ? ELSE url END, "
                "product_key = CASE WHEN ? != '' THEN ? ELSE product_key END, release = CASE WHEN ? != '' THEN ? ELSE release END, "
                "set_name = CASE WHEN ? != '' THEN ? ELSE set_name END, fmt = CASE WHEN ? != '' THEN ? ELSE fmt END, "
                "lang = CASE WHEN ? != '' THEN ? ELSE lang END, image = CASE WHEN ? != '' THEN ? ELSE image END, kind = ?, "
                "state = CASE WHEN ? != 'UNKNOWN' THEN ? ELSE state END, price = COALESCE(?, price), currency = ?, last_seen_ts = ?, "
                "last_change_ts = CASE WHEN ? THEN ? ELSE last_change_ts END, "
                "last_buyable_ts = CASE WHEN ? THEN ? ELSE last_buyable_ts END, extra = ? WHERE id = ?",
                (o.source, o.store, 1 if chain else 0, o.title[:300], o.url, o.url, o.product_key, o.product_key, o.release, o.release,
                 o.set_name, o.set_name, o.fmt, o.fmt, o.lang, o.lang, o.image, o.image, o.kind, state, state, o.price, o.currency or "EUR",
                 now, 1 if changed else 0, now, 1 if confirmed else 0, seen_at, json.dumps(extra, ensure_ascii=False), row["id"]))
        if prev_state == UNKNOWN and state in BUYABLE and row and row.get("last_buyable_ts"):
            # it had only lapsed (no page read it for a while) and is still listed: not a new restock, the alert is live again
            self._revive(watcher, o.url)
            return 0
        if baseline or state not in BUYABLE or (prev_state in BUYABLE) or said not in BUYABLE:
            return 0
        if (o.extra or {}).get("invite") and row and row["extra"].get("invite"):
            return 0  # an invitation block reappearing is not a newly opened reservation
        if prev_state is None and (o.extra or {}).get("quiet"):
            return 0  # first time this page is read: its offers were already there
        # a feed row older than a day is history, not news
        if o.seen_ts and now - o.seen_ts > 24 * 3600:
            return 0
        return self._offer_event(watcher, o, cfg, chain=chain, prev_state=prev_state, now=now)

    def _mark_gone(self, watcher: dict[str, Any], complete: dict[str, set[str]], now: float) -> int:
        """A chain's in-stock list (or a product page's shop table) was read entirely: a row whose view of that page was
        buyable and that is missing from it now has that view turned to sold out; its state follows its views."""
        n = 0
        for scope, keys in complete.items():
            page = (scope[4:] if scope.startswith("url:") else f"{st.NET}/p/{scope[2:]}" if scope.startswith("p:")
                    else f"{st.NET}/tiendas/{scope}")
            rows = self.db.query("SELECT id, okey, state, extra FROM radar_offers WHERE watcher_id = ? AND state IN ('IN_STOCK','PREORDER')",
                                 (watcher["id"],))
            for row in rows:
                if row["okey"] in keys:
                    continue
                extra = json.loads(row["extra"] or "{}")
                views = dict(extra.get("views") or {})
                if page not in views or views[page][0] not in BUYABLE:
                    continue
                views[page] = [OUT_OF_STOCK, now]
                extra["views"] = _fresh_views(views, now)
                state = _best_view(extra["views"]) or OUT_OF_STOCK
                self.db.execute("UPDATE radar_offers SET state = ?, extra = ?, last_change_ts = CASE WHEN ? != state THEN ? ELSE last_change_ts END "
                                "WHERE id = ?", (state, json.dumps(extra, ensure_ascii=False), state, now, row["id"]))
                n += state not in BUYABLE
        return n

    def _lapse(self, watcher: dict[str, Any], now: float) -> int:
        """A buyable row that no page has vouched for within the view TTL (only an old feed card ever listed it, or its page
        has not been read for hours) is no longer known to be buyable: it turns UNKNOWN, which ends its alerts quietly."""
        n = 0
        rows = self.db.query("SELECT id, extra FROM radar_offers WHERE watcher_id = ? AND state IN ('IN_STOCK','PREORDER')"
                             " AND COALESCE(last_buyable_ts,last_seen_ts) < ?", (watcher["id"], now - FEED_VIEW_TTL_S))
        for row in rows:
            extra = json.loads(row["extra"] or "{}")
            if _fresh_views(dict(extra.get("views") or {}), now):
                continue
            self.db.execute("UPDATE radar_offers SET state = ?, last_change_ts = ? WHERE id = ?", (UNKNOWN, now, row["id"]))
            n += 1
        return n

    def _revive(self, watcher: dict[str, Any], url: str) -> None:
        if not url:
            return
        for row in self.db.query("SELECT id, data FROM events WHERE watcher_id = ? AND url = ?"
                                 " AND json_extract(data, '$.expired_state') = 'UNKNOWN' ORDER BY detected_at DESC LIMIT 1",
                                 (watcher["id"], url)):
            data = json.loads(row["data"] or "{}")
            data.pop("expired_at", None)
            data.pop("expired_state", None)
            self.store.update_event(row["id"], data=data)

    def _end_alerts(self, watcher: dict[str, Any], now: float) -> int:
        """Alerts of this watcher whose shop link the radar no longer sees buyable are over. One that ended within the hour
        gets the "se acabó" follow-up on the channels; older ones (a backlog, a radar that was off) end quietly."""
        n = 0
        for ev in self.store.live_alerts(watcher_id=watcher["id"], radar_ended=True):
            row = self.store.radar_offer_state(watcher["id"], ev["url"]) or {}
            changed = float(row.get("last_change_ts") or now)
            self.engine.end_alerts(watcher, [ev], state=row.get("state") or OUT_OF_STOCK, at=changed,
                                   notify=now - changed <= ENDED_FRESH_S)
            n += 1
        return n

    def reference(self, watcher: dict[str, Any], o: st.RadarOffer) -> tuple[Optional[float], str]:
        """What the product normally costs and where that comes from: ``chain``, ``shops``, ``msrp`` or "" (nothing known).

        A chain's site also lists outside sellers and an aggregator can file a loose pack under the box, so one chain price is
        not taken at face value: the offer's own shop never vouches for itself, prices far from the shelf price of the format
        (or the watcher's MSRP) are left out, and what stays is the middle price of the chains. A single chain price well
        above what most shops ask is an outside seller's."""
        msrp = ((watcher.get("config") or {}).get("policies") or {}).get("msrp")
        msrp = float(msrp) if msrp else None
        usual = shelf_price(o.fmt) or msrp
        rows = self.db.query("SELECT store_slug, chain, price, last_seen_ts FROM radar_offers WHERE watcher_id = ? AND product_key = ? "
                             "AND price > 0 AND currency = 'EUR' AND kind != 'variant' AND store_slug != ?",
                             (watcher["id"], o.product_key, o.store_slug)) if o.product_key else []
        recent = [r for r in rows if r["last_seen_ts"] >= self.clock() - REFERENCE_MAX_AGE_S] or rows

        def by_shop(chain: bool) -> list[float]:
            best: dict[str, float] = {}
            for r in recent:
                if bool(r["chain"]) is chain and (not usual or usual * 0.5 <= r["price"] <= usual * REFERENCE_SPREAD):
                    best[r["store_slug"]] = min(best.get(r["store_slug"], r["price"]), r["price"])
            return sorted(best.values())

        chains, shops = by_shop(True), by_shop(False)
        market = median(shops) if len(shops) >= 3 else None
        if chains:
            price = median_low(chains)
            if market and price > market * REFERENCE_SPREAD:
                return round(market, 2), "shops"
            return float(price), "chain"
        if msrp:
            return msrp, "msrp"
        return None, ""

    def reference_price(self, watcher: dict[str, Any], o: st.RadarOffer) -> Optional[float]:
        return self.reference(watcher, o)[0]

    def _offer_event(self, watcher: dict[str, Any], o: st.RadarOffer, cfg: dict[str, Any], *, chain: bool, prev_state: Optional[str],
                     now: float) -> int:
        policies = rules.policies_for(watcher.get("config") or {})
        kind = PREORDER_OPEN if o.state == PREORDER else RESTOCK
        langs = [str(x).upper() for x in cfg.get("languages") or []]
        lang_ok = (not langs) or (o.lang.upper() in langs) or (not o.lang and chain)
        reasons: list[str] = []
        status, severity, confidence = "confirmed", ("high" if chain else "medium"), (85 if chain else 75)
        ref, ref_from = self.reference(watcher, o)
        mult = float(cfg.get("price_multiplier") or policies.get("scalper_multiplier") or 1.5)
        if o.kind == "variant":
            status = "logged"
            reasons.append("variante no comparable (case, media caja o edición asiática)")
        if not lang_ok:
            status = "logged"
            reasons.append(f"edición {o.lang or '?'}")
        floor = cfg.get("min_price")
        if floor and o.price is not None and 0 < o.price < float(floor) and (o.currency or "EUR") == "EUR":
            status = "logged"
            reasons.append(f"por debajo de {money(float(floor))}")
        if chain and cfg.get("chains_at_shelf_price") and o.price and (o.currency or "EUR") == "EUR":
            # a chain's own stock sells at the shelf price; far above it is a marketplace seller inside the chain's site
            usual, slack = shelf_price(o.fmt), float(cfg.get("chain_price_slack") or 1.15)
            cap = max(usual * slack if usual else 0.0, ref * (slack if usual else mult) if ref else 0.0)
            if cap and o.price > cap:
                status = "logged"
                reasons.append(f"precio de reventa en la cadena ({money(o.price)} > {money(cap)})")
        if not chain:
            if not cfg.get("alert_other_shops", True):
                status = "logged"
                reasons.append("tienda pequeña (solo avisan las cadenas)")
            elif (o.currency or "EUR") != "EUR":
                status = "logged"
                reasons.append(f"precio en {o.currency}")
            elif o.price is None or o.price <= 0:
                status = "logged"
                reasons.append("sin precio")
            elif ref is None:
                status = "logged"
                reasons.append("sin precio de referencia de una cadena")
            elif o.price > ref * mult:
                status = "logged"
                reasons.append(f"precio de reventa ({money(o.price)} > {money(ref)} × {mult:g})")
        direct = None
        first_hand = bool((o.extra or {}).get("first_hand"))
        if first_hand and chain and status == "confirmed":
            confidence = 95                            # the chain's own listing says it: nothing to check against
        if chain and status == "confirmed" and o.url and host_of(o.url) in READABLE_CHAIN_HOSTS and not first_hand:
            direct = self._direct_check(o.url, watcher)
            if direct in BUYABLE:
                confidence = 95
            elif direct == OUT_OF_STOCK:
                status = "logged"
                reasons.append("la web de la tienda lo da agotado")
        if status == "confirmed" and o.url:
            # two aggregators follow the same shops: the one that says it second does not alert again
            twin = next((a for a in self.store.live_alerts(watcher_id=watcher["id"])
                         if a.get("url") == o.url and (a.get("data") or {}).get("source") not in (None, "", o.source)), None)
            if twin is not None:
                status = "logged"
                reasons.append(f"ya avisado según {(twin.get('data') or {}).get('source')}")
        if status == "confirmed" and o.url:
            # a watcher of one set and a watcher of every product see the same offer: one alert is enough
            other = next((a for a in self.store.live_alerts() if a.get("url") == o.url and a.get("watcher_id") != watcher["id"]), None)
            if other is not None:
                status = "logged"
                try:
                    name = self.store.watcher(other["watcher_id"])["name"]
                except Exception:  # noqa: BLE001 - the other watcher was deleted
                    name = "otro vigilante"
                reasons.append(f"ya avisado por «{name}»")
        key = rules.dedupe_key(f"radar:{watcher['id']}:{o.key}", kind, o.state, o.price)
        cooldown = float(policies.get("cooldown_minutes") or 20) * 60
        if self.store.recent_event(key, now - max(cooldown, 3600)):
            return 0
        what = " · ".join(filter(None, (o.fmt, o.lang)))
        verb = "preventa abierta" if kind == PREORDER_OPEN else "en stock"
        if (o.extra or {}).get("invite"):
            verb = "venta por invitación"
        summary = f"{o.store}: {verb} — {o.title}" + (f" ({what})" if what else "") + (f" · {money(o.price, o.currency)}" if o.price else "")
        if ref and not chain and o.price:
            summary += {"chain": f" · en cadena {money(ref)}", "shops": f" · lo normal en tiendas {money(ref)}"}.get(ref_from, f" · PVP {money(ref)}")
        summary += f" · según {'su propia web' if first_hand else o.source}"
        if direct in BUYABLE:
            summary += " · comprobado en la web de la tienda"
        if reasons:
            summary += f" · no avisa: {', '.join(reasons)}"
        event = self.store.add_event({
            "watcher_id": watcher["id"], "type": kind, "severity": severity, "status": status, "old_state": prev_state or "",
            "new_state": o.state, "price": o.price, "currency": o.currency or "EUR", "confidence": confidence, "dedupe_key": key,
            "url": o.url or (f"{st.NET}/p/{o.product_key}" if o.product_key else st.NET), "title": f"{o.store} · {o.title}"[:200],
            "summary": summary[:600], "detected_at": now,
            "data": {"retailer": o.store, "store_slug": o.store_slug, "chain": chain, "source": o.source, "aggregator": not first_hand, "radar": True,
                     "product_key": o.product_key, "lang": o.lang, "fmt": o.fmt, "reference_price": ref, "reference_from": ref_from, "direct_check": direct,
                     "not_alerted_because": reasons, "image": o.image,
                     "aggregator_url": f"{st.NET}/p/{o.product_key}" if o.product_key else ""}})
        if status == "confirmed":
            self.engine.dispatch(event, watcher)
        return 1

    def _direct_check(self, url: str, watcher: dict[str, Any]) -> Optional[str]:
        try:
            fr = self.fetcher.get(url, tier="auto")
            ex = extract(fr, hints={"url": url, "title_hint": watcher.get("name") or ""})
        except Exception as error:  # noqa: BLE001
            log.info("direct check of %s failed: %s", url, error)
            return None
        if not fr.ok or ex.page_kind == "blocked" or not ex.offers:
            return None
        state = ex.offers[0].availability
        return state if state != UNKNOWN else None

    def _track_chain_products(self, watcher: dict[str, Any], offers: Any) -> None:
        """Chain products on sites the fetcher reads (GAME, El Corte Inglés) become product targets of the watcher, so the
        shop page itself is checked too. Same cap as the search pages."""
        product = (watcher.get("config") or {}).get("product") or {}
        cap = int(product.get("max_targets", 40))
        policies = (watcher.get("config") or {}).get("policies") or {}
        existing = self.store.targets(watcher_id=watcher["id"])
        known = {t["url"] for t in existing}
        count = sum(1 for t in existing if (t.get("extra") or {}).get("page_kind") not in ("search", "listing"))
        for o in offers:
            if not o.url or host_of(o.url) not in READABLE_CHAIN_HOSTS or o.url in known or o.kind == "variant":
                continue
            prof = profile_for_host(o.url)
            cand = self.store.insert_candidate(watcher["id"], {
                "url": o.url, "title": o.title[:200], "snippet": money(o.price, o.currency), "source_level": 1,
                "retailer": prof.name if prof else o.store, "engine": "radar", "query": o.source, "score": 80,
                "reason": f"{o.store} lo tiene en {o.source}"})
            if cand and count < cap:
                extra_fields = {"interval_min": SLOW_HOSTS[host_of(o.url)]} if host_of(o.url) in SLOW_HOSTS else {}
                self.store.create_target(watcher["id"], o.url, label=o.title[:120], retailer=cand["retailer"], source_level=1,
                                         seller_policy=policies.get("seller") or "retail_only", extra={"from_radar": o.source},
                                         **extra_fields)
                self.store.set_candidate(cand["id"], "accepted", self.store.target_by_url(watcher["id"], o.url)["id"])
                count += 1
                known.add(o.url)

    # ================================================================================== releases
    def _merge_releases(self, calendar: list[st.Release], detailed: list[st.Release]) -> list[st.Release]:
        by_slug = {r.slug: r for r in detailed}
        out: list[st.Release] = []
        net_dates: dict[str, list[st.Release]] = {}
        for r in calendar:
            full = by_slug.get(r.slug) if r.source == st.SOURCE_NET else None
            if full is not None:
                full.date = full.date or r.date
                full.products = full.products or r.products
                if not full.offers:
                    full.offers = r.offers
            item = full or r
            out.append(item)
            if item.source == st.SOURCE_NET and item.date:
                net_dates.setdefault(item.date, []).append(item)
        # a stocktcg.es release on the same date as a stocktcg.net one is the same release
        result = []
        for r in out:
            if r.source == st.SOURCE_ES and r.date in net_dates:
                for twin in net_dates[r.date]:
                    if not twin.products:
                        twin.products = r.products
                    if not twin.buy_url:
                        twin.buy_url = r.buy_url
                continue
            result.append(r)
        return result

    def _release(self, watcher: dict[str, Any], rel: st.Release, cfg: dict[str, Any], *, baseline: bool, now: float, today: date) -> int:
        rkey = f"{rel.source}:{rel.slug}"
        row = self.db.one("SELECT * FROM radar_releases WHERE watcher_id = ? AND rkey = ?", (watcher["id"], rkey))
        where = self.where(watcher, rel, cfg)
        data = {"products": rel.products, "stores_total": rel.stores_total, "stores_buyable": rel.stores_buyable,
                "stores_soldout": rel.stores_soldout, "soldout": rel.soldout, "where": where, "buy_url": rel.buy_url, "game": rel.game}
        if row is None:
            self.db.execute("INSERT INTO radar_releases(watcher_id, rkey, source, slug, title, date, kind, url, data, first_seen_ts, last_seen_ts, "
                            "detail_ts, alerted) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (watcher["id"], rkey, rel.source, rel.slug, rel.title, rel.date, rel.kind, rel.url, json.dumps(data, ensure_ascii=False),
                             now, now, now if rel.offers else None, "[]"))
            alerted: list[str] = []
        else:
            old = json.loads(row["data"] or "{}")
            if not rel.offers and old.get("where"):
                data["where"] = old["where"]  # keep the last detailed view when this cycle only read the calendar
            self.db.execute("UPDATE radar_releases SET title = ?, date = CASE WHEN ? != '' THEN ? ELSE date END, kind = ?, url = ?, data = ?, "
                            "last_seen_ts = ?, detail_ts = CASE WHEN ? THEN ? ELSE detail_ts END WHERE id = ?",
                            (rel.title, rel.date, rel.date, rel.kind, rel.url, json.dumps(data, ensure_ascii=False), now,
                             1 if rel.offers else 0, now, row["id"]))
            alerted = json.loads(row["alerted"] or "[]")
        if not rel.date:
            return 0
        days = (date.fromisoformat(rel.date) - today).days
        before = int(cfg.get("release_days_before") or 3)
        stage = ""
        if days == 0:
            stage = "today"
        elif 0 < days <= before:
            stage = "soon"
        elif days > before and row is None and not baseline:
            stage = "announced"
        if not stage or stage in alerted or days < 0:
            return 0
        if stage == "soon" and "today" in alerted:
            return 0
        alerted.append(stage)
        self.db.execute("UPDATE radar_releases SET alerted = ? WHERE watcher_id = ? AND rkey = ?",
                        (json.dumps(alerted), watcher["id"], rkey))
        when = {"today": f"Hoy ({nice_date(rel.date)})", "soon": f"El {nice_date(rel.date)} (en {days} día{'s' if days != 1 else ''})",
                "announced": f"Nuevo en el calendario: {nice_date(rel.date)}"}[stage]
        summary = f"{when} sale «{rel.title}»." + (f" {', '.join(rel.products)}." if rel.products else "")
        summary += " " + self.where_text(data["where"])
        key = rules.dedupe_key(f"radar:{watcher['id']}:{rkey}", RELEASE, stage, None)
        event = self.store.add_event({
            "watcher_id": watcher["id"], "type": RELEASE, "severity": {"today": "high", "soon": "medium", "announced": "low"}[stage],
            "status": "confirmed", "confidence": 90 if rel.source == st.SOURCE_NET else 75, "dedupe_key": key,
            "url": rel.url or rel.buy_url or st.NET, "title": rel.title[:200], "summary": summary[:900], "detected_at": now,
            "data": {**data, "stage": stage, "date": rel.date, "source": rel.source, "aggregator": True}})
        self.engine.dispatch(event, watcher)
        return 1

    def where(self, watcher: dict[str, Any], rel: st.Release, cfg: dict[str, Any]) -> dict[str, Any]:
        """Where a release can be bought: per chain (state and price) and the other shops with stock or pre-orders."""
        chains = [str(c) for c in cfg["chains"]]
        soldout = {s["slug"] for s in rel.soldout}
        names = {s["slug"]: s["store"] for s in rel.soldout}
        chain_view = []
        for slug in chains:
            rows = [o for o in rel.offers if o.store_slug == slug]
            buy = [o for o in rows if o.state in BUYABLE]
            if buy:
                best = min(buy, key=lambda o: o.price if o.price is not None else 1e9)
                chain_view.append({"store": best.store, "slug": slug, "state": best.state, "price": best.price, "url": best.url,
                                   "fmt": best.fmt, "lang": best.lang})
            elif slug in soldout or rows:
                chain_view.append({"store": names.get(slug) or (rows[0].store if rows else slug), "slug": slug, "state": OUT_OF_STOCK})
        # a 0 € price is a placeholder on the shop's page (reservation form, "consultar"), not a price
        others = [o for o in rel.offers if o.state in BUYABLE and o.store_slug not in chains and not (o.price is not None and o.price <= 0)]
        others.sort(key=lambda o: (0 if (o.currency or "EUR") == "EUR" else 1, o.price if o.price is not None else 1e9))
        langs = [str(x).upper() for x in cfg.get("languages") or []]
        pref = [o for o in others if (not langs or o.lang.upper() in langs) and (o.currency or "EUR") == "EUR"]
        shops = []
        for o in (pref or others):
            if any(s["slug"] == o.store_slug and s["fmt"] == o.fmt for s in shops):
                continue
            shops.append({"store": o.store, "slug": o.store_slug, "state": o.state, "price": o.price, "currency": o.currency,
                          "url": o.url, "fmt": o.fmt, "lang": o.lang})
        return {"chains": chain_view, "shops": shops[:12], "shops_total": len({o.store_slug for o in others}),
                "soldout_total": len(soldout)}

    @staticmethod
    def where_text(where: dict[str, Any]) -> str:
        parts = []
        if where.get("chains"):
            parts.append("Cadenas: " + " · ".join(
                f"{c['store']} {_STATE_ES.get(c['state'], c['state'])}" + (f" {money(c.get('price'))}" if c.get("price") else "")
                for c in where["chains"]) + ".")
        shops = where.get("shops") or []
        if shops:
            parts.append("Preventa o stock: " + " · ".join(
                f"{s['store']} {money(s.get('price'), s.get('currency') or 'EUR')}" + (f" ({s['fmt']}{', ' + s['lang'] if s.get('lang') else ''})" if s.get("fmt") else "")
                for s in shops[:6]) + (f" (+{where['shops_total'] - 6} tiendas más)" if where.get("shops_total", 0) > 6 else "") + ".")
        elif where.get("chains") is not None and not where.get("chains"):
            parts.append("Aún sin tiendas con preventa o stock.")
        return " ".join(parts)

    # ================================================================================== reads for the UI / MCP
    def releases(self, *, watcher_id: str = "", upcoming_days: int = 60, past_days: int = 7) -> list[dict[str, Any]]:
        today = local_today(self.clock())
        lo, hi = (today - timedelta(days=past_days)).isoformat(), (today + timedelta(days=upcoming_days)).isoformat()
        sql = "SELECT * FROM radar_releases WHERE ((date >= ? AND date <= ?) OR date = '')"
        params: list[Any] = [lo, hi]
        if watcher_id:
            sql += " AND watcher_id = ?"
            params.append(watcher_id)
        out = []
        for row in self.db.query(sql + " ORDER BY date = '', date, title", params):
            d = dict(row)
            d["data"] = json.loads(d.get("data") or "{}")
            d["alerted"] = json.loads(d.get("alerted") or "[]")
            d["days"] = (date.fromisoformat(d["date"]) - today).days if d["date"] else None
            out.append(d)
        return out

    def offers(self, *, watcher_id: str = "", buyable: Optional[bool] = None, chain: Optional[bool] = None, product_key: str = "",
               store: str = "", limit: int = 200) -> list[dict[str, Any]]:
        sql, params = "SELECT * FROM radar_offers WHERE 1 = 1", []
        if watcher_id:
            sql += " AND watcher_id = ?"
            params.append(watcher_id)
        if buyable is not None:
            sql += " AND state IN ('IN_STOCK','PREORDER')" if buyable else " AND state NOT IN ('IN_STOCK','PREORDER')"
        if chain is not None:
            sql += " AND chain = ?"
            params.append(1 if chain else 0)
        if product_key:
            sql += " AND product_key = ?"
            params.append(product_key)
        if store:
            sql += " AND (store_slug = ? OR LOWER(store) = LOWER(?))"
            params += [store, store]
        sql += " ORDER BY chain DESC, CASE WHEN state IN ('IN_STOCK','PREORDER') THEN 0 ELSE 1 END, last_change_ts DESC LIMIT ?"
        params.append(max(1, min(int(limit), 1000)))
        out = []
        for row in self.db.query(sql, params):
            d = dict(row)
            d["extra"] = json.loads(d.get("extra") or "{}")
            d["chain"] = bool(d["chain"])
            out.append(d)
        return out

    def chains_view(self, watcher_id: str = "") -> list[dict[str, Any]]:
        """Per chain: the matching products it has now and the ones that sold out recently."""
        rows = self.offers(watcher_id=watcher_id, chain=True, limit=500)
        by: dict[str, dict[str, Any]] = {}
        for r in rows:
            v = by.setdefault(r["store_slug"], {"store": r["store"], "slug": r["store_slug"], "buyable": [], "soldout": []})
            (v["buyable"] if r["state"] in BUYABLE else v["soldout"]).append(
                {k: r[k] for k in ("title", "url", "price", "currency", "state", "fmt", "lang", "product_key", "last_change_ts", "image")})
        for v in by.values():
            have = {fold(b["title"]) for b in v["buyable"]}
            v["soldout"] = [x for x in v["soldout"] if fold(x["title"]) not in have][:12]
        return sorted(by.values(), key=lambda v: (-len(v["buyable"]), v["store"]))


VIEW_TTL_S = 6 * 3600        # a page's word about an offer counts this long
FEED_VIEW_TTL_S = 45 * 60    # a feed only says "restocked at ...": it is news, not a standing state
_RANK = {IN_STOCK: 3, PREORDER: 2, OUT_OF_STOCK: 1, UNKNOWN: 0}


def _is_feed(page: str) -> bool:
    return page.endswith("/api/pulse.json") or page.rstrip("/") == st.ES


def _fresh_views(views: dict[str, Any], now: float) -> dict[str, Any]:
    return {p: v for p, v in views.items() if isinstance(v, list) and len(v) == 2
            and now - float(v[1]) <= (FEED_VIEW_TTL_S if _is_feed(p) else VIEW_TTL_S)}


def _best_view(views: dict[str, Any]) -> str:
    if not views:
        return ""
    return max((v[0] for v in views.values()), key=lambda s: _RANK.get(s, 0))
