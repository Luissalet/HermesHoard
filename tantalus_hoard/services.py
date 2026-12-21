"""Wiring: database, fetch ladder, model, notifiers, search, sentries, engine and scheduler behind one object that
the API routers and the agent tools share."""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Callable, Optional

import httpx

from . import SERVICE, __version__
from .config import Config
from .db import Database
from .engine import Engine
from .errors import TantalusError
from .fetch import Fetcher
from .hoard_link.tokens import read_or_create_token, write_url
from .info import InfoSentry
from .llm import LLM
from .mail.deals import DEFAULTS as MAIL_DEFAULTS, NUMERIC as MAIL_NUMERIC, MailDeals
from .mail.repo import MailRepo
from .mail.notices import DEFAULTS as NOTICE_DEFAULTS, NUMERIC as NOTICE_NUMERIC, StockNotices, parse_pairs
from .mail.source import SOURCE_MODES, MailSource, NoticeSource
from .model import BUYABLE, MODE_AVAILABILITY, MODE_INFORMATION, MODE_SECONDHAND, MODES
from .modelprobe import ModelProbe
from .budget import BudgetNote
from .notify import CHANNELS, EMAIL_BACKENDS, VIA_MODES, Notifier
from .presets import PRESETS, get_preset
from .radar.core import Radar
from .scheduler import Scheduler
from .search import WebSearch
from .store import Store

log = logging.getLogger("tantalus")

SECRET_NAMES = ("TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID", "NTFY_TOPIC", "NTFY_TOKEN", "SMTP_HOST", "SMTP_PORT", "SMTP_USER",
                "SMTP_PASSWORD", "SMTP_FROM", "SMTP_TO", "BRAVE_KEY", "SEARXNG_URL")
UI_SETTINGS = {
    "notify.language": ("es", "en"),
    "llm.enabled": ("1", "0"),
    "faustus_eye.enabled": ("1", "0"),
    "faustus_eye.url": None,
    "scheduler.paused": ("0", "1"),
    "notify.ntfy.server": None,
    "notify.via": VIA_MODES,
    "mail.source": SOURCE_MODES,
    "notify.email.backend": EMAIL_BACKENDS,
    "notify.email.faustus_dir": None,
    "notify.email.faustus_owner": None,
    "notify.email.buy_also": None,
    **{f"notify.{c}.enabled": ("1", "0") for c in CHANNELS},
    **{f"notify.{c}.min_severity": ("low", "medium", "high") for c in CHANNELS},
    "mail.deals.enabled": ("1", "0"),
    **{key: None for key in MAIL_DEFAULTS if key != "mail.deals.enabled"},
    "mail.notices.enabled": ("1", "0"),
    **{key: None for key in NOTICE_DEFAULTS if key != "mail.notices.enabled"},
    "x.paused": ("0", "1"),
    "x.interval_s": None,
    "x.display": None,
}


class Services:
    def __init__(self, config: Config, *, link: Any = None, http_transport: Optional[httpx.BaseTransport] = None,
                 clock_fn: Callable[[], float] = time.time, sleep_fn: Callable[[float], None] = time.sleep,
                 notifier: Any = None, websearch: Any = None, browser: Any = None, install_presets: Optional[bool] = None):
        self.config = config
        self.clock = clock_fn
        self.started_at = time.time()
        from .offer_batches import OfferBatches
        self.offer_batches = OfferBatches()
        for d in (config.data_dir, config.cache_dir, config.logs_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.token = read_or_create_token(config.token_path)       # stable across restarts: the bridge reads the same file
        write_url(config.url_path, f"http://127.0.0.1:{config.port}")
        self.db = Database(config.db_path)
        self.store = Store(self.db, clock_fn)
        from .presence import seed_history
        seed_history(self.db, self.clock())
        self._load_secrets()
        # model (optional)
        if link is not None:
            self.link_sync, self._link = link, None
        else:
            from .hoard_link.config import LinkConfig
            from .hoard_link.link import Link
            link_config = LinkConfig.load(config.backend_json_path if config.backend_json_path.is_file() else None, app="tantalus")
            self._link = Link(link_config)
            self.link_sync = self._link.sync
        self.model_probe = ModelProbe(lambda: self.link_sync.status())
        self.llm = LLM(self.link_sync, gate=self.model_probe.llm_block, enabled=lambda: self.db.get_setting("llm.enabled", "1") == "1")
        # network
        self.fetcher = Fetcher(config, self.db, transport=http_transport, clock=clock_fn, sleep=sleep_fn, browser=browser)
        self.websearch = websearch or WebSearch(self.fetcher, config=config)
        self.info = InfoSentry(self.fetcher, self.websearch, self.llm, clock=clock_fn,
                               x_reader=lambda url, match: self.fetcher.read_x_timeline(url, match))
        self.notifier = notifier or Notifier(config, self.db.get_setting, clock=clock_fn)
        self.budget = BudgetNote(clock=clock_fn)
        self.engine = Engine(self.store, self.fetcher, llm=self.llm, notifier=self.notifier, websearch=self.websearch,
                             info_sentry=self.info, settings_get=self.db.get_setting, emit=self._emit, clock=clock_fn, budget=self.budget)
        # Faustus takes its own look at open-window targets (its browser extension and its model); off on a test transport
        from .faustus_eye import LOOK_EVERY_S, FaustusEye, faustus_origin
        self.engine.faustus_eye = None if http_transport is not None else FaustusEye(
            self.store, url=lambda: self.db.get_setting("faustus_eye.url", "") or faustus_origin(), clock=clock_fn,
            enabled=lambda: self.db.get_setting("faustus_eye.enabled", "1") == "1" and not config.offline,
            look_every_s=lambda: float(self.db.get_setting("faustus_eye.every_s", "") or LOOK_EVERY_S))
        self.mail = MailDeals(self.store, self.engine, MailRepo(self.db, clock_fn),
                              MailSource(self.notifier, self.db.get_setting, settings_set=self.db.set_setting, clock=clock_fn),
                              self.db.get_setting, self.db.set_setting, clock=clock_fn)
        self.radar = Radar(self.db, self.store, self.engine, self.fetcher, self.db.get_setting, self.db.set_setting, clock=clock_fn)
        # the shops' own stock mail (back in stock, reservations open, price drop) -> alerts of the watched targets
        self.notices = StockNotices(self.store, self.engine, self.db,
                                    NoticeSource(self.notifier, self.db.get_setting, settings_set=self.db.set_setting, clock=clock_fn),
                                    self.db.get_setting, self.db.set_setting, clock=clock_fn)
        # the user's browser adds a watched product to the basket (browser/cart-runner); this side keeps the jobs and alerts
        # posts of stock hunters on X (accounts and lists of the information watchers), read every couple of minutes
        from .xfeed import XTips
        self.x = XTips(self.store, self.engine, self.fetcher, self.db.get_setting, self.db.set_setting, clock=clock_fn)
        from .session_watch import SessionWatch
        self.sessions = SessionWatch(self.store, self.engine.dispatch, self.db.get_setting, self.db.set_setting,
                                     lang=self.engine._lang, clock=clock_fn)
        self.fetcher.on_session = self.sessions.observe
        self.x.sessions = self.sessions
        from .cart import CartRunner
        self.cart = CartRunner(self.store, self.engine.dispatch, self.db.get_setting, self.db.set_setting, clock=clock_fn)
        from .market import Market
        self.market = Market(self)
        self.scheduler = Scheduler(self.engine, self.store, clock=clock_fn, enabled=config.scheduler,
                                   paused=lambda: self.db.get_setting("scheduler.paused", "0") == "1",
                                   extra={"mail_deals": (self.mail.due, self.mail.run_job), "radar": (self.radar.due, self.radar.run_job),
                                          "mail_notices": (self.notices.due, self.notices.run_job),
                                          "cart_watch": (self.cart.due, self.cart.run_job),
                                          "market": (self.market.due, self.market.run),
                                          "x_tips": (self.x.due, self.x_run_job)})
        should_install = install_presets if install_presets is not None else (config.scheduler and not config.offline)
        if should_install and self.db.get_setting("presets.installed") is None and not self.store.watchers():
            self.install_presets()
        if self.db.get_setting("presets.installed") is None:
            self.db.set_setting("presets.installed", "0")

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self.config.scheduler:
            self.scheduler.start()
            if not self.config.offline:
                self._refresh_mail_interest()

    def stop(self) -> None:
        self.scheduler.stop(timeout=None)
        self.drain_background(timeout=None)
        self.model_probe.close()
        try:
            self.fetcher.close()
        except Exception:  # noqa: BLE001
            pass
        if self._link is not None:
            try:
                self.link_sync.close()
            except Exception:  # noqa: BLE001
                pass
        self.db.close()

    def background(self, fn: Callable[[], Any]) -> None:
        """Run a fire-and-forget hint (a reference link for the hub) on its own thread; errors are ignored."""
        def run() -> None:
            try:
                fn()
            except Exception:  # noqa: BLE001 - hints to the hub, the database is the truth
                pass
        thread = threading.Thread(target=run, name="tantalus-background", daemon=True)
        self._background = [t for t in getattr(self, "_background", []) if t.is_alive()] + [thread]
        thread.start()

    def drain_background(self, timeout: float = 5.0) -> None:
        for thread in list(getattr(self, "_background", [])):
            thread.join(timeout)

    def refs_link(self, from_uri: str, to_uri: str, rel: str, *, from_label: str = "") -> dict[str, Any]:
        """Tell the hub two records are the same thing (``hoard://`` references); the hub may be away."""
        from .hoard_link import fam_refs
        return fam_refs.link(from_uri, to_uri, rel, from_label=from_label)

    def _refresh_mail_interest(self) -> None:
        """Tell the hub which sale mails Tantalus wants (in the background: the hub may be slow or away)."""
        def run() -> None:
            try:
                self.mail.refresh_interest()
            except Exception:  # noqa: BLE001 - a hint to the hub; the next scan registers again
                pass
        threading.Thread(target=run, name="tantalus-mail-interest", daemon=True).start()

    def _emit(self, type_: str, data: dict[str, Any]) -> None:
        try:
            from .hoard_link import family
            family.emit(type_, data)
        except Exception:  # noqa: BLE001 — events are hints; the database is the truth
            pass

    # ------------------------------------------------------------------ secrets (write-only)
    def _load_secrets(self) -> None:
        for name in SECRET_NAMES:
            value = self.db.get_setting(f"secret.{name}")
            key = f"TANTALUS_{name}"
            if value and key not in self.config.secrets:
                self.config.secrets[key] = value

    def set_secret(self, name: str, value: str) -> dict[str, Any]:
        name = name.upper().removeprefix("TANTALUS_")
        if name not in SECRET_NAMES:
            raise TantalusError("invalid", f"Unknown secret {name}.", f"Known: {', '.join(SECRET_NAMES)}.")
        key = f"TANTALUS_{name}"
        value = (value or "").strip()
        if value:
            self.db.set_setting(f"secret.{name}", value)
            self.config.secrets[key] = value
        else:
            self.db.execute("DELETE FROM settings WHERE key = ?", (f"secret.{name}",))
            self.config.secrets.pop(key, None)
        if name in ("SEARXNG_URL", "BRAVE_KEY") and isinstance(self.websearch, WebSearch):
            self.websearch.searxng_url = self.config.secret("SEARXNG_URL").rstrip("/")
            self.websearch.brave_key = self.config.secret("BRAVE_KEY")
        return self.secrets_status()[name]

    def secrets_status(self) -> dict[str, dict[str, Any]]:
        import os
        out = {}
        for name in SECRET_NAMES:
            key = f"TANTALUS_{name}"
            value = self.config.secret(name)
            env = bool(os.environ.get(key))
            db = self.db.get_setting(f"secret.{name}") is not None
            source = "env" if env else ("settings" if db else (".env" if value else ""))
            shown = value if name in ("SMTP_HOST", "SMTP_PORT", "SMTP_FROM", "SMTP_TO", "SEARXNG_URL", "TELEGRAM_CHAT_ID") else (
                ("…" + value[-4:]) if len(value) >= 8 else ("****" if value else ""))
            out[name] = {"configured": bool(value), "source": source, "value": shown}
        return out

    # ------------------------------------------------------------------ settings
    def settings(self) -> dict[str, Any]:
        values = {}
        for key, allowed in UI_SETTINGS.items():
            default = allowed[0] if allowed else ("https://ntfy.sh" if key == "notify.ntfy.server" else "")
            if key.endswith(".enabled") and key.startswith("notify."):
                channel = key.split(".")[1]
                from .notify import DEFAULT_ENABLED
                default = "1" if DEFAULT_ENABLED.get(channel) else "0"
            if key.endswith(".min_severity"):
                default = "low"
            if key in MAIL_DEFAULTS:
                default = MAIL_DEFAULTS[key]
            if key in NOTICE_DEFAULTS:
                default = NOTICE_DEFAULTS[key]
            values[key] = self.db.get_setting(key, default)
        return values

    def set_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        for key, value in values.items():
            if key not in UI_SETTINGS:
                raise TantalusError("invalid", f"Unknown setting {key}.", f"Known: {', '.join(UI_SETTINGS)}.")
            allowed = UI_SETTINGS[key]
            value = str(value).strip() if not isinstance(value, bool) else ("1" if value else "0")
            if allowed and value not in allowed:
                raise TantalusError("invalid", f"{key} must be one of {', '.join(allowed)}.")
            if key in MAIL_NUMERIC or key in NOTICE_NUMERIC:
                low, high = MAIL_NUMERIC.get(key) or NOTICE_NUMERIC[key]
                if not value.isdigit() or not low <= int(value) <= high:
                    raise TantalusError("invalid", f"{key} must be a whole number between {low} and {high}.")
            if key == "mail.deals.stores":
                from .mail.stores import STORE_BY_ID
                bad = [s for s in value.replace(";", ",").split(",") if s.strip() and s.strip().lower() not in STORE_BY_ID]
                if bad:
                    raise TantalusError("invalid", f"Unknown store id(s): {', '.join(bad)}.", f"Known: {', '.join(STORE_BY_ID)}.")
            if key == "x.interval_s" and not (value.isdigit() and 60 <= int(value) <= 3600):
                raise TantalusError("invalid", "x.interval_s must be a whole number of seconds between 60 and 3600.")
            if key == "mail.notices.domains":
                pairs = parse_pairs(value)
                if value.strip() and not pairs:
                    raise TantalusError("invalid", "mail.notices.domains takes sender=shop pairs.", "Example: news-shop.com=shop.es")
                value = "\n".join(f"{a}={b}" for a, b in pairs.items())
            if key == "notify.email.buy_also":
                from .notify import parse_addresses
                found = parse_addresses(value)
                if value.strip() and not found:
                    raise TantalusError("invalid", "notify.email.buy_also takes mail addresses.", "Example: someone@example.com")
                value = ", ".join(found)
            if key == "mail.deals.domains":
                from .mail.stores import clean_domains
                value = ", ".join(clean_domains(value))
            self.db.set_setting(key, value)
        if any(k in values for k in ("mail.deals.stores", "mail.deals.domains", "mail.source")):
            self.mail.source.forget_interest()
            if not self.config.offline and self.config.scheduler:
                self._refresh_mail_interest()
        return self.settings()

    # ------------------------------------------------------------------ presets
    def install_presets(self, ids: Optional[list[str]] = None) -> list[dict[str, Any]]:
        created = []
        existing = {w["name"] for w in self.store.watchers()}
        for preset in PRESETS:
            if ids and preset["id"] not in ids:
                continue
            p = get_preset(preset["id"])
            if p["name"] in existing:
                continue
            w = self.store.create_watcher(name=p["name"], mode=p["mode"], config=p["config"], interval_min=p.get("interval_min", 30),
                                          discovery_interval_h=p.get("discovery_interval_h", 24), enabled=p.get("enabled", True),
                                          notes=p.get("notes", ""))
            for t in p.get("targets") or []:
                t = dict(t)
                url = t.pop("url")
                if "seller_policy" not in t:
                    t["seller_policy"] = (p["config"].get("policies") or {}).get("seller") or "retail_only"
                self.store.create_target(w["id"], url, **t)
            if p["mode"] == MODE_INFORMATION:
                self.store.sync_info_sources(w["id"], p["config"].get("sources") or [])
            created.append(w)
        self.db.set_setting("presets.installed", "1")
        return created

    # ------------------------------------------------------------------ dashboard
    def dashboard(self) -> dict[str, Any]:
        now = self.clock()
        last_visit = float(self.db.get_setting("dashboard.last_visit_ts", "0") or 0)
        news = self.store.events(statuses=["confirmed"], unseen=True, limit=80, active_watchers_only=True, current_offers_only=True)
        watchers = []
        targets = self.store.targets()
        by_watcher: dict[str, list[dict[str, Any]]] = {}
        for t in targets:
            by_watcher.setdefault(t["watcher_id"], []).append(t)
        for w in self.store.watchers():
            ts = by_watcher.get(w["id"], [])
            row = {"id": w["id"], "name": w["name"], "mode": w["mode"], "enabled": w["enabled"], "interval_min": w["interval_min"],
                   "status": "bought" if (w.get("config") or {}).get("status") == "bought" else ("active" if w["enabled"] else "paused"),
                   "last_run_ts": w.get("last_run_ts"), "next_run_ts": w.get("next_run_ts"), "last_error": w.get("last_error") or "",
                   "targets": len(ts), "buyable": sum(1 for t in ts if t["last_state"] in BUYABLE),
                   "needs_human": sum(1 for t in ts if t["status"] == "needs_human"),
                   "last_check_ts": max((t.get("last_check_ts") or 0 for t in ts), default=None) or w.get("last_run_ts"),
                   "unseen": sum(1 for e in news if e["watcher_id"] == w["id"])}
            if w["mode"] == MODE_AVAILABILITY:
                pending = [t["next_check_ts"] for t in ts if t.get("next_check_ts") and t["status"] != "paused"]
                row["next_run_ts"] = min(pending) if pending else None
            if not w["enabled"]:
                row["next_run_ts"] = None
            if w["mode"] == MODE_SECONDHAND:
                row["listings_new"] = len(self.store.listings(watcher_id=w["id"], relevant=True, statuses=["new"], limit=500))
            if w["mode"] == MODE_INFORMATION:
                row["info_material"] = len(self.store.info_items(watcher_id=w["id"], material=True, limit=500))
            watchers.append(row)
        buyable = [self._target_card(t) for t in targets if t["last_state"] in BUYABLE]
        return {
            "now": now, "last_visit_ts": last_visit or None, "news": news, "news_count": len(news),
            "buyable": buyable, "needs_human": [self._target_card(t) for t in targets if t["status"] == "needs_human"],
            "watchers": watchers,
            "listings": self.store.listings(relevant=True, statuses=["new"], order="score", limit=12),
            "info": [i for i in self.store.info_items(material=True, limit=30) if i.get("status") == "new"][:8],
            "candidates": self.store.candidates(status="proposed", limit=8),
            "recent": self.store.events(statuses=["confirmed", "logged", "pending"], limit=15),
            "scheduler": self.scheduler.status(), "counts": self.store.counts(),
            "releases": [r for r in self.radar.releases(upcoming_days=45, past_days=3)],
            "chains": self.radar.chains_view(),
            "radar": self.radar.status(),
        }

    # ------------------------------------------------------------------ X
    def x_run_job(self, ref: str = "all") -> dict[str, Any]:
        """The ``x_tips`` job: read every X source of the information watchers (xfeed.XTips)."""
        return self.x.run()

    def x_login(self, *, timeout_s: float = 900.0) -> dict[str, Any]:
        """Open a window of Hermes's browser profile on X's login page; returns when the person closes it, then reads the
        X sources once to tell whether the session works. On a Spark the window opens on its remote desktop (Prometheus ›
        Equipo › Spark › Escritorio); without a running desktop nothing opens and the answer says what to do."""
        import os
        from .xfeed import find_display
        display = find_display(self.db.get_setting("x.display", ":5") or ":5")
        if not display:
            return {"opened": False, "ready": False, "needs_desktop": True,
                    "message": "No hay pantalla donde abrir la ventana. Abre el escritorio de esta Spark en Prometheus "
                               "(Equipo › Spark › Escritorio) y vuelve a pulsar «Conectar X»: la ventana de X aparecerá allí."}
        if display != "native":
            os.environ["DISPLAY"] = display
        opened = self.fetcher.open_plain_window("https://x.com/i/flow/login", timeout_s=timeout_s)
        summary = self.x_run_job() if self.x.watchers() else {}
        ready = summary.get("session") == "ok"
        return {"opened": opened, "display": display, "ready": ready, "read": summary,
                "message": "" if ready else (f"La ventana no llegó a abrirse: {opened['error']}." if opened.get("error") else
                                             "Sesión guardada; aún no hay cuentas de X que leer en ningún vigilante." if not summary
                                             else "X sigue sin sesión: inicia sesión en la ventana y ciérrala al terminar.")}

    def mark_visit(self, *, mark_seen: bool = True) -> dict[str, Any]:
        now = self.clock()
        n = self.store.mark_seen(before=now) if mark_seen else 0
        self.db.set_setting("dashboard.last_visit_ts", str(now))
        return {"marked_seen": n, "last_visit_ts": now}

    def _target_card(self, t: dict[str, Any]) -> dict[str, Any]:
        return {k: t.get(k) for k in ("id", "watcher_id", "label", "url", "host", "retailer", "status", "last_state", "last_price",
                                      "last_currency", "last_confidence", "last_title", "last_image", "last_check_ts", "last_error",
                                      "min_price", "price_threshold", "msrp", "price_ceiling", "seller_policy",
                                      "fetch_tier", "adapter", "interval_min", "sku", "ean", "source_level", "next_check_ts")}

    # ------------------------------------------------------------------ status
    def counts(self) -> dict[str, int]:
        return self.store.counts()

    def status(self) -> dict[str, Any]:
        from .hoard_link.web.browser import playwright_installed
        ok, reason = self.llm.available()
        return {"service": SERVICE, "version": __version__, "data_dir": str(self.config.data_dir), "uptime_s": int(time.time() - self.started_at),
                "counts": self.counts(), "scheduler": self.scheduler.status(), "channels": self.notifier.channels_status(),
                "notify_via": self.notifier.via_status() if hasattr(self.notifier, "via_status") else {},
                "mail": {k: v for k, v in self.mail.status().items() if k in ("enabled", "first_scan_done", "last_run_ts", "next_run_ts", "last_error", "counts", "source")},
                "radar": self.radar.status(),
                "x": {k: v for k, v in self.x.status().items() if k != "last"},
                "mail_notices": {k: v for k, v in self.notices.status().items() if k in ("enabled", "last_run_ts", "next_run_ts", "last_error", "counts")},
                "llm": {"available": ok, "reason": reason, "calls": self.llm.calls, "failures": self.llm.failures, "skipped_budget": self.llm.skipped,
                        "budget": f"{self.llm.max_calls} per {int(self.llm.window_s // 60)} min"},
                "search_engines": self.websearch.available_engines() if hasattr(self.websearch, "available_engines") else [],
                "browser": {"enabled": self.config.browser, "playwright": playwright_installed()},
                "offline": self.config.offline}

    # ------------------------------------------------------------------ YAML-ish export / import (JSON-compatible)
    def export_config(self) -> dict[str, Any]:
        out = []
        for w in self.store.watchers():
            item = {"name": w["name"], "mode": w["mode"], "enabled": w["enabled"], "interval_min": w["interval_min"],
                    "discovery_interval_h": w["discovery_interval_h"], "notes": w["notes"], "config": w["config"]}
            if w["mode"] == MODE_AVAILABILITY:
                item["targets"] = [{k: t[k] for k in ("url", "label", "retailer", "sku", "ean", "product_type", "store_ids", "source_level",
                                                      "msrp", "price_ceiling", "price_threshold", "seller_policy", "fetch_tier",
                                                      "interval_min", "adapter") if t.get(k) not in (None, "", [])}
                                   for t in self.store.targets(watcher_id=w["id"])]
            out.append(item)
        return {"tantalus": 1, "watchers": out}

    def import_config(self, data: dict[str, Any]) -> dict[str, Any]:
        watchers = data.get("watchers") if isinstance(data, dict) else None
        if not isinstance(watchers, list):
            raise TantalusError("invalid", "Expected {watchers: [...]}.", "Export first to see the format.")
        created, updated = [], []
        by_name = {w["name"]: w for w in self.store.watchers()}
        for item in watchers:
            mode = item.get("mode")
            if mode not in MODES:
                raise TantalusError("invalid", f"Watcher {item.get('name')!r}: unknown mode {mode!r}.")
            name = str(item.get("name") or item.get("id") or "").strip()
            if not name:
                raise TantalusError("invalid", "Every watcher needs a name.")
            config = item.get("config") or {k: v for k, v in item.items() if k not in ("name", "id", "mode", "enabled", "interval_min",
                                                                                          "discovery_interval_h", "notes", "targets")}
            if name in by_name:
                w = self.store.update_watcher(by_name[name]["id"], config=config, interval_min=int(item.get("interval_min") or by_name[name]["interval_min"]),
                                              enabled=item.get("enabled", True), notes=item.get("notes", by_name[name]["notes"]))
                updated.append(w["id"])
            else:
                w = self.store.create_watcher(name=name, mode=mode, config=config, interval_min=int(item.get("interval_min") or 30),
                                              discovery_interval_h=int(item.get("discovery_interval_h") or 24),
                                              enabled=item.get("enabled", True), notes=item.get("notes", ""))
                created.append(w["id"])
            for t in item.get("targets") or []:
                t = dict(t)
                url = t.pop("url", None)
                if url:
                    self.store.create_target(w["id"], url, **t)
            if mode == MODE_INFORMATION:
                self.store.sync_info_sources(w["id"], config.get("sources") or [])
        return {"created": created, "updated": updated}
