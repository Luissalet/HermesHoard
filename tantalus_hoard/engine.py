"""The watcher engine: one check of a target, one second-hand sweep, one information sweep, one discovery pass,
the revalidation of pending events, and the dispatch of confirmed events to the notifiers.

Pipeline for a product target (spec §8): fetch ladder -> extractor -> normaliser (seller / price policy)
-> diff against the last known state -> confidence -> event (deduped, cooled down) -> revalidation queue
-> notification -> history.
"""

from __future__ import annotations

import json
import logging
import random
import re
import sys
import time
import unicodedata
from typing import Any, Callable, Optional

from . import presence, rules
from .discovery import discover, product_terms, watcher_config
from .extract import EVERY_PRODUCT_METHODS, adapter_for, extract, retailer_for_host, source_level_for_host
from .extract import window_check
from .extract import catalog as catalog_feed
from .extract.sites import listing_context, rate_limit_hold_s, window_ok as site_window_ok
from .faustus_eye import merge as faustus_merge
from .fetch.open_window import TIER as OPEN_WINDOW
from .model import (BUYABLE, CANDIDATE_FOUND, COMING_SOON, IN_STOCK, INFO_CHANGE, LISTING_PRICE_DROP, LOCAL_PICKUP, MARKETPLACE_ONLY,
                    MODE_AVAILABILITY, MODE_INFORMATION, MODE_SECONDHAND, NEEDS_HUMAN, NEW_LISTING, NEW_SKU,
                    OUT_OF_STOCK, PREORDER, RESTOCK_SCHEDULED, UNAVAILABLE_REGION, UNKNOWN, Extraction, FetchResult, Offer,
                    RawListing)
from .secondhand import build_source, get_pack, score_listing
from .secondhand.dedupe import DedupeIndex
from .secondhand.distance import find_municipality_coords
from .store import ENDED_STATES, Store, host_of

log = logging.getLogger("tantalus.engine")

STATE_RANK = {IN_STOCK: 7, LOCAL_PICKUP: 6, PREORDER: 5, RESTOCK_SCHEDULED: 4, COMING_SOON: 4, MARKETPLACE_ONLY: 3, OUT_OF_STOCK: 2,
              UNAVAILABLE_REGION: 1, UNKNOWN: 0}
NEEDS_HUMAN_RETRY_MIN = 180
BUSY_RETRY_S = 180        # another app holds the site's browser lane: look again soon, it is not the page's fault
FEED_SHARE_S = 150        # two watchers on the same collection share one reading of its feed for this long
BRIEF_LIMIT_TRIES = 5     # a shop whose "too many requests" clears in seconds is asked again after its hold this many times in a row
MAX_BACKOFF_MIN = 6 * 60
ENDED_NOTICE_WINDOW_S = 48 * 3600   # an alert older than this ends quietly: no "sold out" follow-up
RECHECK_SOON_S = 60                 # an open-window row only the model read as buyable is read again this soon
ROW_GONE_READINGS = 2               # an open-window row missing from this many readings in a row no longer vouches for its alert
MAIL_NOTICE_SOURCE = "mail_notice"  # ``data.source`` of an alert raised from the shop's own stock mail (see mail/notices.py)
# Open-window targets read the person's own browser through Windows UI Automation. Off Windows (the Hub moved Hermes to a
# Spark so the PC can be switched off) they wait quietly instead of raising "needs your help" every few hours.
WINDOWS_HOST = sys.platform == "win32"
PAUSED_RECHECK_S = 15 * 60
PAUSED_OFF_WINDOWS = ("En pausa: Hermes corre ahora en una Spark, sin tu navegador de Windows. "
                      "Vuelve a vigilar esta ventana en cuanto regrese al PC.")
# Shops that only answer an ordinary browser window (Carrefour product pages, Cloudflare shops): the Spark has none, so
# every read failed (152 errors a night per Carrefour page). They wait the same way and come back on the PC.
PAUSED_WINDOW_SITE = ("En pausa: esta tienda solo se deja leer en una ventana normal del navegador de Windows y Hermes corre "
                      "ahora en una Spark. Vuelve a vigilarla en cuanto regrese al PC; mientras, su stock llega por el radar "
                      "de stocktcg si la tienda aparece allí.")


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (text or "").lower()) if unicodedata.category(c) != "Mn")


def _has_term(term: str, text: str) -> bool:
    """Whole-word match on folded text ("30" must not match "1:30" or "2030"). A term may list the names a shop can
    give the same thing, separated by "|" ("aniversario|celebration"): any of them counts."""
    return any(t and re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text) is not None
               for t in (fold(part).strip() for part in str(term).split("|")))


_NETWORK_ERRORS = re.compile(r"unresolvable host|getaddrinfo|ERR_NAME_NOT_RESOLVED|ERR_INTERNET_DISCONNECTED|ERR_NETWORK_CHANGED|"
                             r"ERR_FAILED|ERR_CONNECTION_(?:RESET|REFUSED|TIMED_OUT|CLOSED)|ERR_TIMED_OUT|ConnectError|ConnectTimeout|"
                             r"timed out|Network is unreachable|No route to host", re.I)


def network_error(reason: str) -> bool:
    """Did the check fail because this computer could not reach the network (not because the shop refused)?"""
    return bool(_NETWORK_ERRORS.search(reason or ""))


def offer_matches(offer: Offer, terms: list[str], must: list[str], exclude: list[str], context: str = "") -> bool:
    """Does a product tile belong to the watcher? Every ``must`` term and, with three terms or fewer, every product
    term; with more terms, at least 60 % of them. Any ``exclude`` term rejects the tile. ``context`` is what the page
    the tile sits on says of all its products (a shop's category page), and the maker the shop names on the tile says
    what the product is when its title does not; both count for the terms, never for ``exclude``."""
    title = fold(" ".join(filter(None, (offer.title, (offer.url or "").replace("-", " ").replace("_", " ")))))
    if not title:
        return False
    if any(_has_term(x, title) for x in exclude):
        return False
    said = " ".join(filter(None, (context, offer.brand)))
    if said:
        title = f"{title} {fold(said)}"
    if must and not all(_has_term(m, title) for m in must):
        return False
    if not terms:
        return True
    hits = sum(1 for t in terms if _has_term(t, title))
    needed = len(terms) if len(terms) <= 3 else max(1, int(len(terms) * 0.6 + 0.5))
    return hits >= needed


class Engine:
    def __init__(self, store: Store, fetcher: Any, *, llm: Any, notifier: Any, websearch: Any, info_sentry: Any,
                 settings_get: Callable[[str, Optional[str]], Optional[str]], emit: Callable[[str, dict[str, Any]], None],
                 clock: Callable[[], float] = time.time, rng: Optional[random.Random] = None, budget: Any = None):
        self.store = store
        self.fetcher = fetcher
        self.llm = llm
        self.notifier = notifier
        self.websearch = websearch
        self.info = info_sentry
        self.setting = settings_get
        self.emit = emit
        self.clock = clock
        self.rng = rng or random.Random()
        self._feed_reads: dict[str, tuple[float, FetchResult]] = {}
        self.budget = budget          # BudgetNote: "quedan X € en <categoría>" from Ledger, only for watchers with a budget_category

    # ======================================================================================== helpers
    def _next_check(self, target: dict[str, Any], watcher: dict[str, Any], *, failed: int = 0, needs_human: bool = False) -> float:
        interval = float(target.get("interval_min") or watcher.get("interval_min") or 30)
        if needs_human:
            interval = max(interval, NEEDS_HUMAN_RETRY_MIN)
        elif failed:
            interval = min(MAX_BACKOFF_MIN, interval * (2 ** min(failed, 5)))
        jitter = 1 + self.rng.uniform(-0.1, 0.1)
        return self.clock() + interval * 60 * jitter

    def _hints(self, target: dict[str, Any], watcher: dict[str, Any]) -> dict[str, Any]:
        cfg = watcher.get("config") or {}
        return {"url": target["url"], "sku": target.get("sku") or "", "ean": target.get("ean") or "",
                "store_ids": target.get("store_ids") or [], "retailer": target.get("retailer") or "",
                "adapter": target.get("adapter") or "auto", "region": cfg.get("region") or "",
                "title_hint": target.get("label") or watcher.get("name") or ""}

    def _match_config(self, watcher: dict[str, Any]) -> tuple[list[str], list[str], list[str]]:
        cfg = watcher.get("config") or {}
        product = cfg.get("product") if isinstance(cfg.get("product"), dict) else {}
        must = [str(x) for x in product.get("must") or []]
        exclude = [str(x) for x in product.get("exclude") or []]
        terms = [str(x) for x in product.get("terms") or []] or product_terms(watcher)
        return terms, must, exclude

    # ======================================================================================== targets
    def fetch_target(self, target: dict[str, Any], watcher: dict[str, Any]) -> tuple[FetchResult, Extraction]:
        hints = self._hints(target, watcher)
        api = adapter_for(target["url"], hints)
        if api and api.get("accept") == "html":               # a feed read like a page: its shop's rung and robots.txt apply
            fr = self._feed_read(api)
            hints["adapter"] = api["adapter"]
        elif api:
            fr, _data = self.fetcher.get_json(api["url"], tier=api.get("tier", "http"), respect_robots=api.get("respect_robots", False),
                                              min_interval_s=api.get("min_interval_s"))
            hints["adapter"] = api["adapter"]
        else:
            fr = self.fetcher.get(target["url"], tier=target.get("fetch_tier") or "auto")
        ex = extract(fr, hints=hints, llm=self.llm)
        if not fr.ok and fr.status == 410 and not fr.blocked and ex.page_kind == "product" and ex.offers \
                and all(o.availability == OUT_OF_STOCK for o in ex.offers):
            # Some shops answer "410 Gone" for a product that is sold out and still serve its whole page. That page is the
            # reading: the product is known and not for sale, so the target keeps its cadence and its return is a restock.
            # A page that came with 410 and reads as anything else stays an error: "Gone" never vouches for stock.
            fr.ok, fr.error, fr.error_kind = True, "", ""
        if fr.tier == OPEN_WINDOW and fr.ok and getattr(fr, "page_lines", None):
            # second reader: the family model reads the same page text; agreements and gaps are marked on the offers
            ex.model_check = window_check.reinforce(ex, fr.page_lines, target["url"], self.llm)
        return fr, ex

    def _feed_read(self, api: dict[str, Any]) -> FetchResult:
        """One reading of a collection's feed answers for every watcher that follows that collection: a second watcher
        asking within a couple of minutes gets the same reading instead of a second request to the shop."""
        now = self.clock()
        kept = self._feed_reads.get(api["url"])
        if kept and 0 <= now - kept[0] < FEED_SHARE_S:
            return kept[1]
        fr = self.fetcher.get(api["url"], tier=api.get("tier", "auto"), min_interval_s=api.get("min_interval_s"))
        if fr.ok and not fr.blocked:
            self._feed_reads = {u: v for u, v in self._feed_reads.items() if 0 <= now - v[0] < FEED_SHARE_S}
            self._feed_reads[api["url"]] = (now, fr)
        return fr

    def check_target(self, target_id: str, *, revalidation: bool = False) -> dict[str, Any]:
        """Fetch, extract, record an observation and raise the events the change deserves."""
        target = self.store.target(target_id)
        watcher = self.store.watcher(target["watcher_id"])
        run_id = self.store.start_run("revalidate" if revalidation else "check", watcher_id=watcher["id"], target_id=target_id)
        try:
            result = self._check(target, watcher, revalidation=revalidation)
            self.store.finish_run(run_id, True, {k: v for k, v in result.items() if k in ("state", "price", "confidence", "events", "error")})
            return result
        except Exception as error:  # noqa: BLE001 — one broken target never stops the scheduler
            log.exception("check of %s failed", target_id)
            self.store.update_target(target_id, last_error=f"{type(error).__name__}: {error}"[:300], fail_count=int(target.get("fail_count") or 0) + 1,
                                     next_check_ts=self._next_check(target, watcher, failed=int(target.get("fail_count") or 0) + 1))
            self.store.finish_run(run_id, False, {"error": str(error)[:300]})
            raise

    @staticmethod
    def _window_site(target: dict[str, Any]) -> bool:
        """Does this target read through an ordinary browser window (its shop refuses http and headless)?"""
        if target.get("fetch_tier") not in (None, "", "auto", "window"):
            return False
        try:
            return bool(site_window_ok(target.get("url") or ""))
        except Exception:  # noqa: BLE001 - a profile lookup never breaks a check
            return False

    def _check(self, target: dict[str, Any], watcher: dict[str, Any], *, revalidation: bool) -> dict[str, Any]:
        now = self.clock()
        if not WINDOWS_HOST and (target.get("fetch_tier") == OPEN_WINDOW or Engine._window_site(target)):
            # Running on a Spark (the Hub moved Hermes there so the PC can be off): the person's browser window is not here,
            # and neither is the ordinary browser window some shops insist on. Nothing failed and nothing needs them: keep
            # the target as it is and look again later, back on the PC.
            note = PAUSED_OFF_WINDOWS if target.get("fetch_tier") == OPEN_WINDOW else PAUSED_WINDOW_SITE
            fields: dict[str, Any] = {"last_error": note, "next_check_ts": now + PAUSED_RECHECK_S}
            if target.get("status") == "error":
                fields["status"] = "active"          # the errors were the missing browser, not the page
            if target.get("fail_count"):
                fields["fail_count"] = 0
            self.store.update_target(target["id"], **fields)
            return {"target_id": target["id"], "ok": False, "paused": True, "error": note, "events": []}
        cfg = watcher.get("config") or {}
        policies = rules.policies_for(cfg)
        fr, ex = self.fetch_target(target, watcher)
        extra = dict(target.get("extra") or {})
        fail_count = int(target.get("fail_count") or 0)

        # ---------------------------------------------------------------- the site's browser lane is taken by another app
        if fr.error_kind == "busy" and not fr.ok:
            # Nothing was asked of the site: no observation, no failure, no block. Say who has it and retry soon.
            self.store.update_target(target["id"], last_error=fr.error[:300], next_check_ts=now + BUSY_RETRY_S)
            return {"target_id": target["id"], "ok": False, "blocked": False, "busy": True, "error": fr.error, "events": []}

        # ---------------------------------------------------------------- an open window of the person's could not be read
        if fr.tier == OPEN_WINDOW and not fr.ok:
            return self._window_not_read(target, watcher, fr, now)

        signal = presence.classify(target, fr, ex)
        if signal in ("missing", "redirect", "soft_missing"):
            # A removed product may redirect to a category with unrelated in-stock tiles.
            fr.ok = False
            fr.error = presence.REASONS[signal]

        # ---------------------------------------------------------------- could not read the page
        if not fr.ok or ex.page_kind == "blocked":
            soft = fr.block_reason in ("offline", "robots", "unsafe_url")
            blocked = (fr.blocked or ex.page_kind == "blocked") and not soft
            reason = fr.block_reason or ("blocked" if blocked else "") or fr.error or "; ".join(ex.notes)
            obs = self.store.add_observation(target["id"], {
                "checked_at": now, "source_url": fr.final_url or fr.url, "tier": fr.tier, "http_status": fr.status,
                "availability": UNKNOWN, "blocked_reason": reason if blocked else "", "error": "" if blocked else reason,
                "is_revalidation": revalidation, "evidence": ex.notes[:3]})
            # "Too many requests" from a shop whose limit is known to clear in seconds is a wait, not a wall: ask again once
            # its hold is over instead of leaving the target for hours. A few in a row and it is a wall after all.
            hold = rate_limit_hold_s(target["url"]) if blocked and reason == "http_429" else 0.0
            brief = hold > 0 and fail_count < BRIEF_LIMIT_TRIES
            status = "active" if brief else ("needs_human" if blocked else "error")
            # This computer's network failing (DNS, no connection) says nothing about the shop: retry at about the normal
            # cadence instead of the escalating backoff earned by the site's own refusals.
            backoff = 1 if (not blocked and network_error(reason)) else fail_count + 1
            if signal in ("missing", "soft_missing"):
                backoff = 0  # normal polling, so the first publication or return is not missed
            next_check = now + hold * 1.25 if brief else self._next_check(target, watcher, failed=backoff, needs_human=blocked)
            self.store.update_target(target["id"], status=status, last_check_ts=now, last_error=reason[:300], fail_count=fail_count + 1,
                                     next_check_ts=next_check)
            events = []
            if blocked and not brief and target.get("status") != "needs_human":
                key = rules.dedupe_key(target["id"], NEEDS_HUMAN, reason, None)
                if not self.store.recent_event(key, now - 24 * 3600):
                    events.append(self.store.add_event({
                        "watcher_id": watcher["id"], "target_id": target["id"], "type": NEEDS_HUMAN, "severity": "low", "status": "logged",
                        "dedupe_key": key, "url": target["url"], "title": target.get("label") or target["url"],
                        "summary": f"{host_of(target['url'])} bloquea la lectura automática ({reason}). Ábrelo una vez con «Resolver» "
                                   f"o quita este objetivo.", "detected_at": now}))
            presence.record(self, target, watcher, signal, fr, now, events)
            return {"target_id": target["id"], "ok": False, "blocked": blocked, "error": reason, "observation": obs,
                    "events": [e["id"] for e in events]}

        # ---------------------------------------------------------------- Faustus's look at the same window, put in common
        eye = getattr(self, "faustus_eye", None)
        if fr.tier == OPEN_WINDOW and eye is not None:
            extra["faustus_check"] = faustus_merge(ex, eye.latest(target["id"]), extra, target["url"], now)

        # ---------------------------------------------------------------- choose the offer
        terms, must, exclude = self._match_config(watcher)
        is_list = ex.page_kind in ("search", "listing") or len(ex.offers) > 1
        # A shop's catalogue feed answers for every product of the collection at once, sold out or not: its rows are
        # followed one by one, like the rows of an open window, and the page the person gave says what they all are.
        # A list page whose cards carry the shop's own stock label answers the same way, with none or one product too.
        feed = catalog_feed.METHOD in ex.methods
        rows = any(m in ex.methods for m in EVERY_PRODUCT_METHODS)
        feed_baseline = rows and not extra.get("feed_baseline_done")     # also a target that was read as a page until now
        if rows:
            extra["feed_baseline_done"] = True
        context = listing_context(target["url"] if feed else (fr.final_url or target["url"])) if ex.page_kind == "listing" else ""
        matched: list[Offer] = [o for o in ex.offers if offer_matches(o, terms, must, exclude, context)] if is_list else list(ex.offers)
        new_skus: list[Offer] = []
        if is_list:
            seen = set(extra.get("seen_offer_urls") or [])
            for o in matched:
                if o.url and o.url not in seen:
                    new_skus.append(o)
            extra["seen_offer_urls"] = sorted(seen | {o.url for o in matched if o.url})[-400:]
            extra["matched_offers"] = [{"title": o.title, "url": o.url, "price": o.price, "currency": o.currency,
                                        "availability": o.availability, "seller": o.seller} for o in matched[:40]]
        offer = self._best(matched) if matched else (ex.primary if not is_list else None)
        if offer is None:
            offer = Offer(availability=UNKNOWN, method="none", evidence=["ningún producto de la página coincide con el vigilante"] if is_list else [])

        ceiling = rules.price_ceiling_for(target, policies)
        state, notes = rules.effective_state(offer, seller_policy=target.get("seller_policy") or "retail_only", price_ceiling=ceiling)
        level = int(target.get("source_level") or 3)
        # A host that became a known shop after the target was saved (it was stored as an unknown level 3) reads at the
        # shop's own level now: its own product page is the first-hand source the confidence table rewards.
        known = source_level_for_host(target["url"], page_kind=str(extra.get("page_kind") or ""))
        if known is not None and known < level:
            level = known
        if is_list and level < 2:
            level = 2
        price_ok = None
        if offer.price is not None and target.get("msrp"):
            price_ok = offer.price >= float(target["msrp"]) * 0.3
        corroborated = revalidation and state == target.get("last_state") and state != UNKNOWN
        conf = rules.score_confidence(offer, source_level=level, tier=fr.tier, target_store_ids=target.get("store_ids") or [],
                                      corroborated=corroborated, price_ok=price_ok)

        obs = self.store.add_observation(target["id"], {
            "checked_at": now, "source_url": fr.final_url or fr.url, "tier": fr.tier, "http_status": fr.status, "availability": state,
            "price": offer.price, "currency": offer.currency or "", "seller": offer.seller or "", "seller_is_retailer": offer.seller_is_retailer,
            "buy_button": offer.buy_button, "store_availability": offer.store_availability, "preorder_date": offer.preorder_date or "",
            "restock_date": offer.restock_date or "", "evidence": (offer.evidence + notes)[:8], "confidence": conf.score,
            "factors": conf.factors, "method": offer.method, "raw_hash": ex.content_hash, "is_revalidation": revalidation})

        # ---------------------------------------------------------------- transitions -> events
        prev_known = extra.get("last_known_state") or target.get("last_state") or UNKNOWN
        prev_price = target.get("last_price")
        first_check = not extra.get("checked_once")
        drafts: list[dict[str, Any]] = []
        per_item = is_list and (fr.tier == OPEN_WINDOW or rows)     # every row is followed on its own (see _per_item)
        # The first read of a shop's listing, and of each product that read found, is what the shop had when it was
        # added: a baseline. Only what changes after it is news (a product page added by hand still says so at once).
        quiet_baseline = first_check and (is_list or bool(extra.get("baseline")))
        if not revalidation:
            if state != UNKNOWN and not per_item and not quiet_baseline:
                drafts = rules.transitions(target=target, prev_state=prev_known, prev_price=prev_price, state=state, offer=offer,
                                           policies=policies, ceiling=ceiling, first_check=first_check)
            if is_list and not first_check:
                for o in new_skus[:10]:
                    if rows and (feed_baseline or o.availability in BUYABLE):
                        continue                       # what the catalogue had; or its own row says it, as the stock it is
                    drafts.append({"type": NEW_SKU, "old_state": "", "new_state": o.availability, "price": o.price, "old_price": None,
                                   "severity": "medium", "sku_offer": o})
        if is_list and new_skus and not per_item:          # a window row has no product page of its own to watch
            self._track_new_skus(watcher, target, new_skus, first_check=first_check)
        title = offer.title or target.get("label") or target.get("last_title") or watcher["name"]
        retailer = target.get("retailer") or retailer_for_host(target["url"]) or host_of(target["url"])
        created = [self._raise(d, target=target, watcher=watcher, offer=offer, conf=conf, policies=policies, title=title,
                               retailer=retailer) for d in drafts]
        created = [e for e in created if e]
        if per_item and not revalidation:
            created += self._per_item(target=target, watcher=watcher, offers=matched, extra=extra, policies=policies, level=level,
                                      tier=fr.tier, first_check=first_check, now=now, retailer=retailer,
                                      baseline=feed_baseline)
        elif state in ENDED_STATES and not per_item:
            # The product page no longer sells it: the restock / reservation / price alerts it raised are over. A
            # revalidation that reads it sold out ends them as well; otherwise the next check would find the state already
            # "sold out" and end them without telling anyone.
            sold_out_sent = any(e["type"] == rules.SOLD_OUT and e["status"] == "confirmed" for e in created)
            live = self.store.live_alerts(target_id=target["id"], watcher_id=watcher["id"], url=target["url"])
            # The follow-up goes out when the page has just stopped selling it, not when old alerts are tidied up. An alert
            # raised from the shop's own mail after the last read of the page is "just announced" too.
            since = float(target.get("last_check_ts") or 0)
            fresh_mail = any((e.get("data") or {}).get("source") == MAIL_NOTICE_SOURCE and float(e["detected_at"]) >= since for e in live)
            self.end_alerts(watcher, live, state=state, at=now,
                            notify=not sold_out_sent and (prev_known in BUYABLE or fresh_mail))
        model_check = getattr(ex, "model_check", None)
        if model_check is not None:
            extra["model_check"] = {**model_check, "at": now}
        look_reason = "recheck" if extra.get("recheck_soon") else "check"

        # ---------------------------------------------------------------- update the target
        if state != UNKNOWN:
            extra["last_known_state"] = state
        extra["checked_once"] = True
        self.store.update_watcher(watcher["id"], last_run_ts=now)
        extra["page_kind"] = ex.page_kind
        min_price = target.get("min_price")
        if offer.price is not None and state in BUYABLE and (min_price is None or offer.price < float(min_price)):
            min_price = offer.price
        no_match = is_list and not matched  # a search page where nothing matches: do not keep the old tile's price or title
        recheck_soon = bool(extra.pop("recheck_soon", False))      # a row only the model saw buyable: read again in a minute
        next_ts = (now + RECHECK_SOON_S if recheck_soon else self._next_check(target, watcher)) if not revalidation \
            else target.get("next_check_ts")
        self.store.update_target(
            target["id"], status="active", last_check_ts=now, last_state=state,
            last_price=None if no_match else (offer.price if offer.price is not None else target.get("last_price")),
            last_currency=offer.currency or target.get("last_currency") or "", last_confidence=conf.score,
            last_title="" if no_match else (offer.title or target.get("last_title") or "")[:200],
            last_image="" if no_match else (offer.image or target.get("last_image") or ""),
            last_error="", fail_count=0, min_price=min_price, extra=extra, next_check_ts=next_ts)
        presence.record(self, target, watcher, signal, fr, now, created)
        if per_item and not revalidation and eye is not None:
            # After the target is saved: Faustus takes its own look in the background (the tab through its extension,
            # product pages, searches). Its verdict is merged at the next check, which it moves to "now" when it sees
            # something Hermes does not.
            eye.request(self.store.target(target["id"]), matched, reason=look_reason)
        return {"target_id": target["id"], "ok": True, "state": state, "price": offer.price, "currency": offer.currency,
                "confidence": conf.score, "band": conf.band, "factors": conf.factors, "method": offer.method, "page_kind": ex.page_kind,
                "matched_offers": len(matched) if is_list else None, "observation": obs, "events": [e["id"] for e in created],
                "notes": notes + ex.notes}

    def _track_new_skus(self, watcher: dict[str, Any], target: dict[str, Any], offers: list[Offer], *, first_check: bool) -> None:
        """Products that appear on a watched retailer search page become candidates and, unless the watcher says otherwise,
        product targets of their own (their product page carries the reliable stock signal). Capped per watcher."""
        product = (watcher.get("config") or {}).get("product") or {}
        auto = product.get("auto_track_new_skus", True)
        cap = int(product.get("max_targets", 40))
        policies = (watcher.get("config") or {}).get("policies") or {}
        existing = self.store.targets(watcher_id=watcher["id"])
        known = {t["url"] for t in existing}
        # the cap counts product pages only: the search pages that feed them do not use it up
        count = sum(1 for t in existing if (t.get("extra") or {}).get("page_kind") not in ("search", "listing"))
        for o in offers:
            if not o.url or not o.url.startswith("http") or o.url in known:
                continue
            cand = self.store.insert_candidate(watcher["id"], {
                "url": o.url, "title": o.title or "", "snippet": f"{o.price:g} {o.currency or 'EUR'}" if o.price is not None else "",
                "source_level": 1, "retailer": target.get("retailer") or retailer_for_host(o.url) or "", "engine": "retailer_search",
                "query": target["url"], "score": 80, "reason": f"aparece en la búsqueda de {target.get('retailer') or host_of(target['url'])}"})
            if cand and auto and count < cap and o.seller_is_retailer is not False:
                self.store.create_target(watcher["id"], o.url, label=(o.title or "")[:120], retailer=cand["retailer"], source_level=1,
                                         seller_policy=policies.get("seller") or target.get("seller_policy") or "retail_only",
                                         price_threshold=target.get("price_threshold"),
                                         extra={"from_search": target["id"], **({"baseline": True} if first_check else {})})
                self.store.set_candidate(cand["id"], "accepted", self.store.target_by_url(watcher["id"], o.url)["id"])
                count += 1
                known.add(o.url)

    # ======================================================================================== open windows (fetch tier open_window)
    def _per_item(self, *, target: dict[str, Any], watcher: dict[str, Any], offers: list[Offer], extra: dict[str, Any],
                  policies: dict[str, Any], level: int, tier: str, first_check: bool, now: float, retailer: str,
                  baseline: bool = False) -> list[dict[str, Any]]:
        """The rows of a list read from an open window or from a shop's catalogue feed, each followed on its own: its own last state and price in
        ``extra["items"]``, its own alerts (deduped by the row's link) and its own "se acabó" follow-up. Two products coming
        back one after the other give two alerts, not one."""
        items: dict[str, Any] = dict(extra.get("items") or {})
        ceiling = rules.price_ceiling_for(target, policies)
        seller_policy = target.get("seller_policy") or "retail_only"
        created: list[dict[str, Any]] = []
        for o in offers:
            key = o.url or o.title or ""
            if not key:
                continue
            prev = items.get(key) or {}
            prev_state = prev.get("state") or UNKNOWN
            state, notes = rules.effective_state(o, seller_policy=seller_policy, price_ceiling=ceiling)
            if state == UNKNOWN:
                continue                                   # no button read: say nothing rather than guess
            if baseline:
                # What a shop's catalogue already had when it was added: remembered, not announced.
                items[key] = {"state": state, "price": o.price, "title": (o.title or "")[:200], "seen": now}
                continue
            model_only = bool(o.extra.get("model_only"))
            if model_only and state in BUYABLE and prev_state not in BUYABLE and prev.get("pending_state") != state:
                # Only the model reads this row as buyable: remember it, read the window again in a minute, alert when the
                # second reading says the same.
                items[key] = {**prev, "pending_state": state, "price": o.price, "title": (o.title or "")[:200], "seen": now}
                extra["recheck_soon"] = True
                continue
            faustus_twice = bool(o.extra.get("faustus_twice"))
            twice = (model_only and prev.get("pending_state") == state) or faustus_twice
            agrees = bool(o.extra.get("model_agrees")) or bool(o.extra.get("faustus_agrees"))
            conf = rules.score_confidence(o, source_level=level, tier=tier, target_store_ids=[], corroborated=agrees or twice,
                                          price_ok=None)
            if twice:
                conf.score = min(100, conf.score + 10)
                conf.factors.append({"key": "faustus_twice" if faustus_twice else "model_twice", "points": 10,
                                     "label": "Faustus lo vio igual en dos miradas seguidas" if faustus_twice
                                     else "Leído igual en dos lecturas seguidas"})
            if o.extra.get("faustus_agrees"):
                conf.factors.append({"key": "faustus_agrees", "points": 0, "label": "Faustus lo ve igual"})
            row = {**target, "label": o.title or target.get("label") or ""}
            drafts = rules.transitions(target=row, prev_state=prev_state, prev_price=prev.get("price"), state=state, offer=o,
                                       policies=policies, ceiling=ceiling, first_check=first_check or not prev)
            row_events = []
            for d in drafts:
                d["item_key"] = key
                if d.get("first_check") and not first_check:
                    # The list was already being followed and this row was not on it: the shop has just added the product.
                    d["first_check"], d["new_on_page"] = False, True
                ev = self._raise(d, target=target, watcher=watcher, offer=o, conf=conf, policies=policies,
                                 title=o.title or target.get("label") or watcher["name"], retailer=retailer)
                if ev:
                    row_events.append(ev)
            if state in ENDED_STATES and prev_state in BUYABLE:
                sold_out_sent = any(e["type"] == rules.SOLD_OUT and e["status"] == "confirmed" for e in row_events)
                live = [e for e in self.store.live_alerts(target_id=target["id"]) if e.get("url") == o.url]
                self.end_alerts(watcher, live, state=state, at=now, notify=not sold_out_sent)
            created += row_events
            items[key] = {"state": state, "price": o.price, "title": (o.title or "")[:200], "seen": now}
        if offers:
            # A buyable row that is no longer on the list (taken off the favourites, or a shop that hides what it does not
            # sell) stops vouching for its alert after a couple of readings: the alert ends quietly as "unconfirmed".
            present = {o.url or o.title or "" for o in offers}
            for key, prev in list(items.items()):
                if key in present or prev.get("state") not in BUYABLE:
                    continue
                missed = int(prev.get("missed") or 0) + 1
                items[key] = {**prev, "missed": missed}
                if missed >= ROW_GONE_READINGS:
                    live = [e for e in self.store.live_alerts(target_id=target["id"])
                            if (e.get("data") or {}).get("item_key") == key or e.get("url") == key]
                    self.end_alerts(watcher, live, state=UNKNOWN, at=now)
                    items[key] = {**prev, "state": UNKNOWN, "missed": missed}
        cutoff = now - 30 * 86400                          # rows gone from the list for a month are forgotten
        extra["items"] = {k: v for k, v in items.items() if float(v.get("seen") or 0) >= cutoff}
        return created

    def _window_not_read(self, target: dict[str, Any], watcher: dict[str, Any], fr: FetchResult, now: float) -> dict[str, Any]:
        """The open window is closed, shows another page, or asks for a check. Not the shop's fault and nothing for a
        backoff: keep the target's own interval (the person can fix it any moment) and tell them once."""
        blocked = bool(fr.blocked)
        reason = fr.error or fr.block_reason or "no se pudo leer la ventana"
        obs = self.store.add_observation(target["id"], {
            "checked_at": now, "source_url": fr.url, "tier": fr.tier, "http_status": fr.status, "availability": UNKNOWN,
            "blocked_reason": reason if blocked else "", "error": "" if blocked else reason, "evidence": []})
        self.store.update_target(target["id"], status="needs_human" if blocked else "error", last_check_ts=now,
                                 last_error=reason[:300], next_check_ts=self._next_check(target, watcher))
        events = []
        kind = "check" if blocked else (fr.error_kind or "window")
        key = rules.dedupe_key(target["id"], NEEDS_HUMAN, f"open_window:{kind}", None)
        quiet_s = 3 * 3600 if blocked else 12 * 3600
        if not self.store.recent_event(key, now - quiet_s):
            label = target.get("label") or target.get("retailer") or host_of(target["url"])
            summary = (f"La ventana de {label} pide una verificación: resuélvela en esa ventana y sigo vigilando." if blocked else
                       f"No puedo leer la ventana de {label}: {reason}. Déjala abierta en esa página (pestaña activa) y sigo.")
            event = self.store.add_event({
                "watcher_id": watcher["id"], "target_id": target["id"], "type": NEEDS_HUMAN, "severity": "high",
                "status": "confirmed", "dedupe_key": key, "url": target["url"], "title": label, "summary": summary[:600],
                "detected_at": now, "data": {"open_window": kind}})
            self.dispatch(event, watcher)
            events.append(event)
        return {"target_id": target["id"], "ok": False, "blocked": blocked, "error": reason, "observation": obs,
                "events": [e["id"] for e in events]}

    @staticmethod
    def _best(offers: list[Offer]) -> Offer:
        def key(o: Offer) -> tuple:
            return (STATE_RANK.get(o.availability, 0), o.seller_is_retailer is not False, -(o.price if o.price is not None else 1e12))
        return max(offers, key=key)

    def _raise(self, draft: dict[str, Any], *, target: dict[str, Any], watcher: dict[str, Any], offer: Offer, conf: rules.Confidence,
               policies: dict[str, Any], title: str, retailer: str) -> Optional[dict[str, Any]]:
        now = self.clock()
        kind = draft["type"]
        sku_offer: Optional[Offer] = draft.pop("sku_offer", None)
        item_key: Optional[str] = draft.pop("item_key", None)      # one row of a list read from an open window
        store = ""
        subject = item_key or (target["id"] if not sku_offer else (sku_offer.url or target["id"]))
        key = rules.dedupe_key(subject, kind, draft.get("new_state") or "", draft.get("price"), store)
        cooldown = float(policies.get("cooldown_minutes") or 0) * 60
        if self.store.recent_event(key, now - max(cooldown, 60)):
            return None
        if kind == rules.RESTOCK and cooldown and not item_key and self.store.last_event_of(target["id"], [rules.RESTOCK], now - cooldown):
            return None  # IN -> OUT -> IN flap inside the cooldown window (a row's own flap is caught by its key above)
        require = int(policies.get("require_confidence") or rules.ALERT_THRESHOLD)
        alert_on = set(policies.get("alert_on") or [])
        if alert_on & {rules.RESTOCK, rules.PREORDER_OPEN}:
            alert_on.add(rules.SALE_OPEN)  # "on sale now" is a restock / pre-order to a watcher that asked for those
        if kind == rules.SOLD_OUT and policies.get("notify_sold_out"):
            alert_on.add(kind)
        revalidate_s = float(policies.get("revalidate_seconds") or 0)
        if sku_offer is not None:
            status, revalidate_at, confidence = "confirmed", None, 60
            summary = f"Nuevo producto en {retailer}: {sku_offer.title or sku_offer.url}" + (
                f" — {sku_offer.price:g} {sku_offer.currency or 'EUR'}" if sku_offer.price is not None else "")
            url = sku_offer.url or target["url"]
            ev_title = sku_offer.title or title
            if kind not in alert_on and NEW_SKU not in alert_on:
                status = "confirmed" if policies.get("alert_new_sku", True) else "logged"
        else:
            confidence = conf.score
            if kind not in alert_on or draft.get("over_ceiling"):
                status, revalidate_at = "logged", None
            elif confidence >= require:
                if draft.get("severity") == "high" and revalidate_s > 0:
                    status, revalidate_at = "pending", now + revalidate_s
                else:
                    status, revalidate_at = "confirmed", None
            elif confidence >= rules.REVALIDATE_THRESHOLD and revalidate_s > 0:
                status, revalidate_at = "pending", now + revalidate_s
            else:
                status, revalidate_at = "logged", None
            summary = rules.summary_for(kind, title=title, retailer=retailer, state=draft.get("new_state") or "", price=draft.get("price"),
                                        currency=offer.currency or target.get("last_currency") or "EUR", old_price=draft.get("old_price"),
                                        extra=draft)
            url = offer.url if (offer.url and offer.url.startswith("http")) else target["url"]
            ev_title = title
        data = {k: v for k, v in draft.items() if k not in ("type", "old_state", "new_state", "price", "old_price", "severity")}
        data.update({"retailer": retailer, "factors": conf.factors, "method": offer.method, "evidence": offer.evidence[:4],
                     "image": offer.image or target.get("last_image") or ""})
        if item_key:
            data["item_key"] = item_key       # the row of an open window this alert belongs to (ends with that row)
        event = self.store.add_event({
            "watcher_id": watcher["id"], "target_id": target["id"], "type": kind, "severity": draft.get("severity") or "medium",
            "status": status, "old_state": draft.get("old_state") or "", "new_state": draft.get("new_state") or "",
            "price": draft.get("price"), "old_price": draft.get("old_price"), "currency": offer.currency or target.get("last_currency") or "",
            "confidence": confidence, "dedupe_key": key, "url": url, "title": ev_title, "summary": summary, "data": data,
            "detected_at": now, "revalidate_at": revalidate_at})
        if status == "confirmed":
            self.dispatch(event, watcher)
        return event

    # ======================================================================================== revalidation
    def revalidate(self, event_id: str) -> dict[str, Any]:
        event = self.store.event(event_id)
        if event["status"] != "pending":
            return event
        try:
            result = self.check_target(event["target_id"], revalidation=True)
        except Exception as error:  # noqa: BLE001
            return self.store.update_event(event_id, status="logged", data={**event["data"], "revalidation": f"error: {error}"})
        watcher = self.store.watcher(event["watcher_id"])
        policies = rules.policies_for(watcher.get("config") or {})
        require = int(policies.get("require_confidence") or rules.ALERT_THRESHOLD)
        still = result.get("ok") and self._still_holds(event, result)
        data = {**event["data"], "revalidation": {"state": result.get("state"), "price": result.get("price"),
                                                   "confidence": result.get("confidence"), "at": self.clock()}}
        if not still:
            return self.store.update_event(event_id, status="dismissed", data={**data, "dismissed_reason": "no se confirmó al revalidar"})
        # The check already includes the corroboration bonus. Use its current evidence;
        # an old high score must not mask a weaker or contradictory second reading.
        confidence = int(result.get("confidence") or 0)
        status = "confirmed" if confidence >= require else "logged"
        event = self.store.update_event(event_id, status=status, confidence=confidence, data=data)
        if status == "confirmed":
            self.dispatch(event, watcher)
        return event

    @staticmethod
    def _still_holds(event: dict[str, Any], result: dict[str, Any]) -> bool:
        state = result.get("state")
        kind = event["type"]
        if kind in (rules.PRICE_DROP, rules.PRICE_THRESHOLD_CROSSED):
            price = result.get("price")
            return state in BUYABLE and price is not None and event.get("price") is not None and price <= float(event["price"]) * 1.01
        if kind == rules.SOLD_OUT:
            return state not in BUYABLE
        return state == event.get("new_state") or (kind == rules.RESTOCK and state in BUYABLE)

    # ======================================================================================== ended alerts
    def end_alerts(self, watcher: dict[str, Any], alerts: list[dict[str, Any]], *, state: str, at: float,
                   notify: bool = True) -> list[dict[str, Any]]:
        """Mark buying alerts whose offer is over (sold out, gone, back to "coming soon") and, for an alert that already went
        out on the channels, send a short "se acabó" follow-up so a stale "en stock" is never the last word.

        The ended alert stays in History with ``expired_at`` / ``expired_state``; the live panel drops it. The follow-up is a
        ``SOLD_OUT`` event linked by ``data.ends_event``. No follow-up for alerts older than two days, alerts nobody was told
        about, or when the watcher turned ``notify_ended_alerts`` off."""
        policies = rules.policies_for(watcher.get("config") or {})
        # "Unknown" means no page vouches for the offer any more, not that it sold out: end quietly.
        notify = notify and state != UNKNOWN and policies.get("notify_ended_alerts", True) is not False
        now = self.clock()
        follow_ups: list[dict[str, Any]] = []
        for ev in alerts:
            self.store.end_alert(ev, state=state, at=at)
            if not notify or not ev.get("notified") or now - float(ev["detected_at"]) > ENDED_NOTICE_WINDOW_S:
                continue
            data = ev.get("data") or {}
            minutes = max(1, round((at - float(ev["detected_at"])) / 60))
            lasted = f"{minutes} min" if minutes < 120 else f"{round(minutes / 60)} h"
            label = rules.STATE_LABEL_ES.get(state, state.lower())
            summary = f"Se acabó: {ev['title']} — {label} (el aviso duró {lasted})"
            follow = self.store.add_event({
                "watcher_id": ev.get("watcher_id") or "", "target_id": ev.get("target_id") or "", "type": rules.SOLD_OUT,
                "severity": "low", "status": "confirmed", "old_state": ev.get("new_state") or "", "new_state": state,
                "price": ev.get("price"), "currency": ev.get("currency") or "", "confidence": ev.get("confidence") or 0,
                "dedupe_key": f"ended:{ev['id']}", "url": ev.get("url") or "", "title": ev.get("title") or "", "summary": summary[:600],
                "detected_at": now,
                "data": {"ends_event": ev["id"], "ended_type": ev["type"], "retailer": data.get("retailer", ""),
                         "store_slug": data.get("store_slug", ""), "aggregator": bool(data.get("aggregator")), "image": data.get("image", ""),
                         "alert_lasted_s": max(0.0, at - float(ev["detected_at"]))}})
            self.dispatch(follow, watcher)
            follow_ups.append(follow)
        return follow_ups

    # ======================================================================================== notification
    def dispatch(self, event: dict[str, Any], watcher: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
        watcher = watcher or (self.store.watcher(event["watcher_id"]) if event.get("watcher_id") else {"name": "", "config": {}})
        cfg = watcher.get("config") or {}
        channels = cfg.get("channels") or ["toast", "hub", "ntfy", "telegram", "email"]
        already = self.store.notified_channels(event["id"])
        channels = [c for c in channels if c not in already]
        payload = {"id": event["id"], "type": event["type"], "severity": event["severity"], "title": event["title"],
                   "summary": event["summary"], "url": event["url"], "price": event.get("price"), "currency": event.get("currency"),
                   "confidence": event.get("confidence"), "watcher_name": watcher.get("name", ""),
                   "image": (event.get("data") or {}).get("image", ""), "dedupe_key": event.get("dedupe_key") or ""}
        category = cfg.get("budget_category")
        if self.budget is not None and category and event.get("price") is not None and channels:
            try:
                note = self.budget.note(category, self._lang())
            except Exception:  # noqa: BLE001 - never block an alert on Ledger
                note = ""
            if note:
                payload["budget_note"] = note
        results: list[dict[str, Any]] = []
        try:
            results = self.notifier.send(payload, channels) if channels else []
        except Exception as error:  # noqa: BLE001
            log.warning("notify failed: %s", error)
        any_ok = False
        for r in results:
            if r.get("skipped"):
                continue
            self.store.record_notification(event["id"], r.get("channel", "?"), bool(r.get("ok")), str(r.get("error") or ""))
            any_ok = any_ok or bool(r.get("ok"))
        if any_ok:
            self.store.update_event(event["id"], notified=True)
        self.emit(f"tantalus.event.{event['type'].lower()}", {"id": event["id"], "watcher": watcher.get("name", ""),
                                                               "title": event["title"], "summary": event["summary"], "url": event["url"],
                                                               "price": event.get("price"), "severity": event["severity"]})
        return results

    def _lang(self) -> str:
        lang = (self.setting("notify.language", None) or self.setting("ui.language", None) or "es").lower()[:2]
        return lang if lang in ("es", "en") else "es"

    # ======================================================================================== second-hand
    def run_secondhand(self, watcher_id: str) -> dict[str, Any]:
        watcher = self.store.watcher(watcher_id)
        cfg = watcher.get("config") or {}
        pack = get_pack(cfg.get("pack") or "generic") or get_pack("generic")
        settings = {**(pack.get("settings_defaults") or {}), **(cfg.get("settings") or {})}
        if settings.get("latitude") is None and settings.get("origin_location"):
            coords = find_municipality_coords(settings["origin_location"])
            if coords:
                settings["latitude"], settings["longitude"] = coords[0], coords[1]
        if cfg.get("alert_min_score") is not None:
            settings["alert_min_score"] = cfg["alert_min_score"]
        alert_min = float(settings.get("alert_min_score") or pack.get("alert_min_score") or 8)
        queries = [q for q in (cfg.get("queries") or pack.get("default_queries") or [])[:12] if str(q).strip()]
        sources = cfg.get("sources") or ["wallapop"]
        first_run = watcher.get("last_run_ts") is None
        run_id = self.store.start_run("secondhand", watcher_id=watcher_id)
        index = DedupeIndex(self.store.listing_rows_for_dedupe(watcher_id))
        errors: list[str] = []
        stats = {"fetched": 0, "new": 0, "relevant_new": 0, "updated": 0, "events": 0}
        for source_name in sources:
            try:
                source = build_source(source_name, self.fetcher, **(cfg.get("source_options", {}).get(source_name, {})))
            except KeyError as error:
                errors.append(str(error))
                continue
            for query in queries:
                items, error = source.search(query, latitude=settings.get("latitude"), longitude=settings.get("longitude"),
                                             location_text=settings.get("origin_location"), radius_km=float(settings.get("radius_km") or 30),
                                             max_price=settings.get("price_ceiling") or settings.get("max_price"),
                                             min_price=settings.get("min_price"), limit=int(cfg.get("limit_per_query") or 40))
                if error:
                    errors.append(f"{source_name} «{query}»: {error}")
                for item in items:
                    item.matched_query = item.matched_query or query
                    stats["fetched"] += 1
                    self._ingest_listing(watcher, item, pack, settings, alert_min, index, first_run, stats)
        now = self.clock()
        self.store.update_watcher(watcher_id, last_run_ts=now, last_error="; ".join(errors)[:500],
                                  next_run_ts=now + float(watcher.get("interval_min") or 45) * 60 * (1 + self.rng.uniform(-0.1, 0.1)))
        summary = {**stats, "errors": errors[:10], "first_run": first_run, "queries": len(queries), "sources": sources}
        self.store.finish_run(run_id, not errors or stats["fetched"] > 0, summary)
        if stats["relevant_new"]:
            self.emit("tantalus.secondhand.found", {"watcher": watcher["name"], "count": stats["relevant_new"]})
        return summary

    def _ingest_listing(self, watcher: dict[str, Any], item: RawListing, pack: dict[str, Any], settings: dict[str, Any], alert_min: float,
                        index: DedupeIndex, first_run: bool, stats: dict[str, int]) -> None:
        dup, _reason = index.find(item)
        if dup is not None:
            old = self.store.listing(dup["id"])
            updated = self.store.touch_listing(dup["id"], price=item.price, reserved=item.reserved)
            stats["updated"] += 1
            if (old.get("relevant") and item.price is not None and old.get("price") is not None and item.price < float(old["price"]) - 0.01):
                key = rules.dedupe_key(dup["id"], LISTING_PRICE_DROP, "", item.price)
                if not self.store.recent_event(key, self.clock() - 3600):
                    ev = self.store.add_event({
                        "watcher_id": watcher["id"], "listing_id": dup["id"], "type": LISTING_PRICE_DROP, "severity": "medium",
                        "status": "confirmed", "price": item.price, "old_price": old["price"], "currency": item.currency or "EUR",
                        "confidence": 70, "dedupe_key": key, "url": updated["url"], "title": updated["title"],
                        "summary": f"{updated['title']}: baja de {old['price']:g} a {item.price:g} € ({item.source})",
                        "data": {"image": updated.get("image_url") or "", "source": item.source}})
                    stats["events"] += 1
                    self.dispatch(ev, watcher)
            return
        score = score_listing(item, pack, settings, llm=self.llm)
        relevant = bool(score.relevant and score.score >= alert_min)
        row = self.store.insert_listing(watcher["id"], {
            "source": item.source, "external_id": item.external_id or "", "url": item.url, "title": item.title,
            "description": (item.description or "")[:4000], "price": item.price, "currency": item.currency or "EUR",
            "price_raw": item.price_raw or "", "location_text": item.location_text or "",
            "distance_km": score.distance_km if score.distance_km is not None else item.distance_km, "image_url": item.image_url or "",
            "seller": item.seller_name or "", "shipping": item.shipping, "reserved": item.reserved, "score": score.score,
            "relevant": relevant, "signals": [{"key": s.key, "points": s.points, "label": s.label} for s in score.signals],
            "reason": score.reason, "category": score.category, "method": score.method, "quantity_min": score.quantity_min,
            "quantity_max": score.quantity_max, "matched_query": item.matched_query or "",
            "extra": {"listing_date": item.listing_date, **(item.extra or {})}})
        index.add(row)
        stats["new"] += 1
        if not relevant:
            return
        stats["relevant_new"] += 1
        severity = "high" if score.score >= alert_min * 1.5 else "medium"
        price = f"{item.price:g} €" if item.price is not None else "precio ?"
        where = f" · {item.location_text}" if item.location_text else ""
        dist = f" · {score.distance_km:.0f} km" if score.distance_km is not None else ""
        ev = self.store.add_event({
            "watcher_id": watcher["id"], "listing_id": row["id"], "type": NEW_LISTING, "severity": severity,
            "status": "logged" if first_run else "confirmed", "price": item.price, "currency": item.currency or "EUR",
            "confidence": int(min(100, 50 + score.score * 2)), "dedupe_key": rules.dedupe_key(row["id"], NEW_LISTING, "", item.price),
            "url": item.url, "title": item.title, "summary": f"{item.title} — {price}{where}{dist} (puntuación {score.score:g}, {item.source})",
            "data": {"image": item.image_url or "", "source": item.source, "score": score.score, "reason": score.reason,
                     "first_run": first_run}})
        stats["events"] += 1
        if ev["status"] == "confirmed":
            self.dispatch(ev, watcher)

    def rescore_listings(self, watcher_id: str) -> dict[str, Any]:
        """Score the stored listings again with the watcher's current pack and settings (after tuning a pack). No events."""
        watcher = self.store.watcher(watcher_id)
        cfg = watcher.get("config") or {}
        pack = get_pack(cfg.get("pack") or "generic") or get_pack("generic")
        settings = {**(pack.get("settings_defaults") or {}), **(cfg.get("settings") or {})}
        if settings.get("latitude") is None and settings.get("origin_location"):
            coords = find_municipality_coords(settings["origin_location"])
            if coords:
                settings["latitude"], settings["longitude"] = coords[0], coords[1]
        alert_min = float(cfg.get("alert_min_score") or settings.get("alert_min_score") or pack.get("alert_min_score") or 8)
        changed = 0
        rows = self.store.listings(watcher_id=watcher_id, limit=5000)
        for row in rows:
            item = RawListing(source=row["source"], url=row["url"], title=row["title"], external_id=row["external_id"],
                              description=row["description"], price=row["price"], currency=row["currency"],
                              location_text=row["location_text"], distance_km=row["distance_km"], shipping=row["shipping"],
                              reserved=row["reserved"], listing_date=(row.get("extra") or {}).get("listing_date"))
            score = score_listing(item, pack, {**settings, "use_llm": False})
            relevant = bool(score.relevant and score.score >= alert_min)
            if relevant != bool(row["relevant"]) or abs(score.score - float(row["score"])) > 0.01:
                changed += 1
                self.store.db.execute(
                    "UPDATE listings SET score = ?, relevant = ?, signals = ?, reason = ?, category = ?, method = ? WHERE id = ?",
                    (score.score, 1 if relevant else 0, json.dumps([{"key": x.key, "points": x.points, "label": x.label}
                                                                   for x in score.signals], ensure_ascii=False),
                     score.reason, score.category, score.method, row["id"]))
        return {"listings": len(rows), "changed": changed}

    # ======================================================================================== information
    def run_information(self, watcher_id: str) -> dict[str, Any]:
        watcher = self.store.watcher(watcher_id)
        cfg = watcher.get("config") or {}
        sources = self.store.sync_info_sources(watcher_id, cfg.get("sources") or [])
        run_id = self.store.start_run("information", watcher_id=watcher_id)
        stats = {"sources": len(sources), "findings": 0, "new": 0, "material": 0, "events": 0}
        errors: list[str] = []
        for source in sources:
            if source.get("kind") == "x":
                continue                     # X accounts and lists have their own fast lane (xfeed.XTips, job x_tips)
            res = self.process_info_source(watcher, source)
            if res.get("error"):
                errors.append(f"{source['kind']} {source['value'][:60]}: {res['error']}")
            for key in ("findings", "new", "material", "events", "irrelevant"):
                if res.get(key):
                    stats[key] = stats.get(key, 0) + res[key]
        now = self.clock()
        self.store.update_watcher(watcher_id, last_run_ts=now, last_error="; ".join(errors)[:500],
                                  next_run_ts=now + float(watcher.get("interval_min") or 120) * 60 * (1 + self.rng.uniform(-0.1, 0.1)))
        summary = {**stats, "errors": errors[:10]}
        self.store.finish_run(run_id, not errors or stats["findings"] > 0, summary)
        return summary

    def process_info_source(self, watcher: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
        """Check one information source of a watcher, judge what it found, record it and raise (and send) the alerts.
        Returns ``{findings, new, material, events, irrelevant, error, posts?, x_session?}``."""
        watcher_id = watcher["id"]
        baseline = source.get("last_check_ts") is None
        findings, update = self.info.check_source(source, watcher)
        # what was read is marked as seen only once its findings are stored: a failed write is read again next time
        seen = {k: update.pop(k) for k in ("last_text", "last_hash") if k in update} if findings else {}
        self.store.update_info_source(source["id"], update)
        stats: dict[str, Any] = {"findings": 0, "new": 0, "material": 0, "events": 0, "error": update.get("last_error") or ""}
        if update.get("x_posts") is not None:
            stats["posts"] = update["x_posts"]
        if update.get("x_session"):
            stats["x_session"] = update["x_session"]
        if not findings:
            return stats
        findings = self.info.judge(findings, watcher)
        stats["findings"] = len(findings)
        for f in findings:
            if f.verdict == "irrelevant":
                stats["irrelevant"] = stats.get("irrelevant", 0) + 1
                continue
            item = self.store.insert_info_item(watcher_id, source["id"], f)
            if item is None:
                continue
            stats["new"] += 1
            if not f.material:
                continue
            stats["material"] += 1
            confirmed = f.verdict == "confirmed" and not baseline
            event = {
                "watcher_id": watcher_id, "info_id": item["id"], "type": INFO_CHANGE,
                "severity": "medium" if f.verdict == "confirmed" else "low", "status": "confirmed" if confirmed else "logged",
                "confidence": int(min(100, max(0, f.score))), "dedupe_key": rules.dedupe_key(watcher_id, INFO_CHANGE, f.content_hash, None),
                "url": f.url, "title": f.title or f.url,
                "summary": f"[{ {'confirmed': 'confirmado', 'leak': 'filtración', 'estimate': 'estimación'}.get(f.verdict, f.verdict) }] "
                           f"{f.title} — {(f.diff or f.snippet)[:220]}",
                "data": {"verdict": f.verdict, "reason": f.reason, "kind": f.kind, "source_level": f.source_level, "baseline": baseline}}
            if f.kind == "x_post":
                # a tip from X: the post itself is the alert; its shop link is where the click goes
                from .xfeed import parse_price
                sig = getattr(f, "x_signal", None) or {}
                event["severity"] = "high" if sig.get("tip") and sig.get("links") else "medium"
                event["summary"] = (f.snippet or f.title)[:900]
                event["price"] = parse_price(f.snippet)
                if event["price"] is not None:
                    event["currency"] = "EUR"
                event["data"].update({"post_url": f.publisher, "links": list(sig.get("links") or [])[:4], "shops": sig.get("shops") or []})
            ev = self.store.add_event(event)
            stats["events"] += 1
            if ev["status"] == "confirmed":
                self.dispatch(ev, watcher)
        if seen:
            self.store.update_info_source(source["id"], seen)
        return stats

    # ======================================================================================== discovery
    def run_discovery(self, watcher_id: str) -> dict[str, Any]:
        watcher = self.store.watcher(watcher_id)
        cfg = watcher.get("config") or {}
        run_id = self.store.start_run("discovery", watcher_id=watcher_id)
        known = self.store.known_urls(watcher_id)
        view = {**watcher, "config": {**cfg, "seller_policy": (cfg.get("policies") or {}).get("seller") or cfg.get("seller_policy")
                                      or "retail_only"}}
        candidates, errors = discover(view, self.websearch, existing_urls=known, llm=self.llm)
        created = []
        auto = bool((cfg.get("discovery") or {}).get("auto_accept"))
        for c in candidates:
            row = self.store.insert_candidate(watcher_id, c)
            if row is None:
                continue
            created.append(row)
            if auto and int(row["source_level"]) <= 1 and float(row["score"]) >= 70:
                self.accept_candidate(row["id"])
        now = self.clock()
        self.store.update_watcher(watcher_id, last_discovery_ts=now)
        if created:
            best = created[0]
            ev = self.store.add_event({
                "watcher_id": watcher_id, "candidate_id": best["id"], "type": CANDIDATE_FOUND, "severity": "low", "status": "confirmed",
                "confidence": int(best["score"]), "dedupe_key": rules.dedupe_key(watcher_id, CANDIDATE_FOUND, str(len(created)), now),
                "url": best["url"], "title": ("1 página nueva" if len(created) == 1 else f"{len(created)} páginas nuevas") + f" para «{watcher['name']}»",
                "summary": "; ".join(f"{c['retailer'] or c['host']}: {c['title'][:60]}" for c in created[:4]),
                "data": {"count": len(created), "candidates": [c["id"] for c in created[:20]]}})
            self.dispatch(ev, watcher)
        summary = {"candidates": len(created), "errors": errors}
        self.store.finish_run(run_id, bool(created) or not errors, summary)
        return summary

    def accept_candidate(self, candidate_id: str, **overrides: Any) -> dict[str, Any]:
        cand = self.store.candidate(candidate_id)
        watcher = self.store.watcher(cand["watcher_id"])
        cfg = watcher.get("config") or {}
        policies = cfg.get("policies") or {}
        target = self.store.create_target(
            cand["watcher_id"], overrides.get("url") or cand["url"], label=overrides.get("label") or cand["title"][:120],
            retailer=cand["retailer"], source_level=int(cand["source_level"] or 1),
            seller_policy=overrides.get("seller_policy") or policies.get("seller") or "retail_only",
            msrp=overrides.get("msrp") or policies.get("msrp"), price_threshold=overrides.get("price_threshold"),
            extra={"from_candidate": candidate_id})
        self.store.set_candidate(candidate_id, "accepted", target["id"])
        return target
