"""The fetch ladder: polite, SSRF-safe HTTP first, a real browser only when the answer is blocked.

The work is done by the commons' :class:`hoard_link.web.fetch.Fetcher` (policy check on every hop with a pinned connection,
robots.txt with wildcards, per-host spacing, block cooldown, conditional GET, retries, the Playwright rung). This module adds
what only Tantalus knows:

* the politeness state lives in the app's ``host_state`` table (:mod:`.hoststate`), so cooldowns survive restarts;
* the per-retailer site profiles (``extract.sites``) choose the tier: a JS shell goes straight to the browser, a shop that serves
  a normal window and refuses headless goes through a visible window (``tier="window"``) at its own slow interval;
* when the hub answers, plain page fetches go through the **family web service** (one throttle, one block cooldown and one robots
  cache for every app on the machine); the local ladder is the fallback and the way to the browser, windows and custom headers.

Public surface (see CONTRACT.md):

    fetcher = Fetcher(config, db)
    fetcher.get(url, *, tier="auto", headers=None, params=None, accept="html", etag="", last_modified="",
                respect_robots=True, min_interval_s=None, timeout=None) -> FetchResult
    fetcher.get_json(url, **same) -> (FetchResult, parsed_json | None)
    with fetcher.browser_session() as context: ...     # Playwright BrowserContext on the persistent profile
    fetcher.host_status() -> list[dict]                 # host_state rows, for the UI
    fetcher.close()

Extras used by the app: ``open_for_human(url)``, ``clear_block(host)``, ``set_min_interval(host, s)``, ``reset_host(host)``.
Expected failures never raise from ``get``: they come back as ``ok=False`` with ``blocked`` / ``block_reason`` / ``error``
(and the commons' ``error_kind``) filled in. ``block_reason`` is also ``robots``, ``offline`` or ``unsafe_url`` when the request
was refused before any traffic, as the engine and the extractors have always read it.
"""

from __future__ import annotations

import os
import sys
import threading
import logging
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional
from urllib.parse import urlsplit

from ..errors import TantalusError
from ..hoard_link import browser_lane, fam_web
from ..hoard_link.web import safety
from ..hoard_link.web.blocks import BLOCK_REASONS, detect_block
from ..hoard_link.web.browser import BrowserRung, playwright_installed
from ..hoard_link.web.fetch import DEFAULT_USER_AGENT, FetchResult, Fetcher as _CommonsFetcher
from . import open_window
from .hoststate import DEFAULT_MIN_INTERVAL_S, SqlHostState, SqlRobotsStore

check_url = safety.check_url
__all__ = ["Fetcher", "FetchResult", "BLOCK_REASONS", "detect_block", "check_url", "BrowserRung", "playwright_installed"]

ACCEPT_LANGUAGE = "es-ES,es;q=0.9,en;q=0.7"
ROBOTS_AGENT = "TantalusHoard"
# What the engine, the extractors and the search code read from ``block_reason`` when nothing was even requested.
_REFUSED = {"policy": "unsafe_url", "robots": "robots", "offline": "offline"}
_TIERS = ("auto", "http", "browser", "window")
LANE_HOLDER = "tantalus"          # who the Hub's browser lanes name when this app holds one
LANE_HUMAN_WAIT_S = 15.0         # a person waits for the visible window to open: do not make them wait long for the lane
LANE_TTL_S = 300.0               # a lane's lease; the client renews it every third of that while the browser is open
HUB_DOWN_FOR_S = 60.0            # once the Hub did not answer, do not ask again for this long (a refused connect costs ~2 s)
_hub_down_until = [0.0]          # monotonic time; shared by every Fetcher in the process


def busy_text(domain: str, held_by: str = "", since: Optional[float] = None) -> str:
    """Â«ocupado por X desde las HH:MM:SSÂ»: what a read answers when another app holds the site's browser lane."""
    when = ""
    if since:
        try:
            when = datetime.fromtimestamp(float(since)).strftime("%H:%M:%S")
        except (OverflowError, OSError, ValueError):
            when = ""
    who = "otra lectura de Tantalus" if held_by == LANE_HOLDER else (held_by or "otra app")   # waiting on itself says so
    text = f"ocupado por {who}" + (f" desde las {when}" if when else "")
    return text + (f": {domain} ya se estÃ¡ leyendo con un navegador (carril del Hub)" if domain else "")


EARLY_EXIT_S = 6.0               # a browser that quits this fast never showed its window


def _wait_profile_free(profile: Path, timeout_s: float = 20.0) -> bool:
    """Wait until no live browser holds ``profile`` (Chromium's SingletonLock names ``host-pid``). True when free."""
    deadline = time.monotonic() + timeout_s
    lock = profile / "SingletonLock"
    while time.monotonic() < deadline:
        try:
            target = os.readlink(lock)
        except OSError:
            return True                                # no lock (or not a link): nobody holds it
        try:
            pid = int(target.rsplit("-", 1)[-1])
            os.kill(pid, 0)
        except (ValueError, ProcessLookupError):
            return True                                # a stale lock: the browser clears it itself
        except PermissionError:
            pass
        time.sleep(0.3)
    return False


log = logging.getLogger("tantalus.fetch")


class Fetcher(_CommonsFetcher):
    def __init__(self, config: Any, db: Any, *, transport: Any = None, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep, browser: Any = None, resolver: Any = None,
                 use_hub: Optional[bool] = None):
        self.config = config
        self.db = db
        self._own_rung = False
        if not getattr(config, "browser", True):
            rung: Any = False                                   # TANTALUS_BROWSER=0: no browser of any kind
        elif browser is None:
            rung, self._own_rung = BrowserRung(config.browser_profile_dir, locale="es-ES"), True
        else:
            rung = browser
        from ..extract.sites import rate_limit_hold_s
        super().__init__(user_agent=DEFAULT_USER_AGENT, state=SqlHostState(db, short_hold=rate_limit_hold_s, clock=clock), transport=transport, clock=clock, sleep=sleep,
                         resolver=resolver, browser=rung, offline=bool(config.offline), min_interval_s=DEFAULT_MIN_INTERVAL_S,
                         timeout_s=config.http_timeout_s, accept_language=ACCEPT_LANGUAGE, robots_agent=ROBOTS_AGENT,
                         robots_store=SqlRobotsStore(db))
        # The family web service is for real traffic: a test transport (or an explicit False) keeps everything local.
        self.use_hub = (transport is None) if use_hub is None else bool(use_hub)
        self._hub_local = threading.local()
        self.open_window_reader: Callable[[str], FetchResult] = open_window.fetch   # tests swap it

    # ================================================================== public API
    def get(self, url: str, *, tier: str = "auto", headers: Optional[Mapping[str, str]] = None,
            params: Optional[Mapping[str, Any]] = None, accept: str = "html", etag: str = "", last_modified: str = "",
            respect_robots: bool = True, min_interval_s: Optional[float] = None, timeout: Optional[float] = None,
            **extra: Any) -> FetchResult:
        self.offline = bool(self.config.offline)                  # the setting is live (tests flip it)
        if tier == open_window.TIER:
            # A window the person already has open: no traffic of ours, no host state, no lanes (see open_window.py).
            return self.open_window_reader(url)
        tier = tier if tier in _TIERS else "auto"
        if tier == "auto" and accept == "html" and not self.offline and self._rung_available(self.profile):
            tier, min_interval_s, refused = self._profile_tier(url, params, min_interval_s)
            if refused is not None:
                return refused
        hub_robots = self._hub_ready(headers, accept, extra) and tier in ("auto", "http")
        self._hub_local.robots = bool(respect_robots) if hub_robots else None
        try:
            result = super().get(url, tier=tier, headers=headers, params=params, accept=accept, etag=etag, last_modified=last_modified,
                                 respect_robots=respect_robots, min_interval_s=min_interval_s, timeout=timeout, **extra)
        finally:
            self._hub_local.robots = None
        if result.error_kind in _REFUSED and not result.block_reason:
            result.block_reason = _REFUSED[result.error_kind]
        return result

    @contextmanager
    def browser_session(self, *, headless: bool = True, url: str = "") -> Iterator[Any]:
        """Playwright ``BrowserContext`` on the persistent profile (bound to the calling thread). ``url`` names the site the
        session is for: the Hub's lane for it is held while the session is open (busy: ``TantalusError`` code ``busy``)."""
        rung = self._rung()
        if rung is None:
            raise TantalusError("fetch_failed", "the browser rung is disabled", "Enable it with TANTALUS_BROWSER=1.")
        with self._lane_or_raise(url, "browser session", LANE_TTL_S):
            with rung.browser_session(headless=headless) as context:
                yield context

    def open_for_human(self, url: str, *, timeout_s: float = 900.0, **kw: Any) -> dict[str, Any]:
        """Visible browser on the shared profile so a person can solve a CAPTCHA / log in; returns on close. Without a local
        browser the hub opens the page for the person (the family profile or the default browser) and answers at once."""
        rung = self._rung()
        if rung is None or not self._rung_available(self.profile):
            if self.use_hub and fam_web.available():
                answer = fam_web.open_for_human(url)
                if answer.get("ok"):
                    return {**{k: v for k, v in answer.items() if k not in ("ok", "via")}, "url": url, "via": "hub", "hub_via": answer.get("via", "")}
            raise TantalusError("fetch_failed", self._rung_unavailable_text(self.profile), "Enable it with TANTALUS_BROWSER=1.")
        with self._lane_or_raise(url, "a person solves a check in a window", LANE_TTL_S, wait_s=LANE_HUMAN_WAIT_S):
            return super().open_for_human(url, timeout_s=timeout_s, **kw)

    def read_x_timeline(self, url: str, match: Any, *, timeout_s: float = 30.0) -> dict[str, Any]:
        """Open an X page in the shared profile (headless) and return what its own script loaded:
        ``{data: [json answers whose URL contains match], error, logged_in, final_url}``. ``logged_in`` only says whether the
        session cookie is present (its value is never read out). Holds the Hub's browser lane for x.com while it reads."""
        out: dict[str, Any] = {"data": [], "error": "", "logged_in": None, "final_url": ""}
        matches = (match,) if isinstance(match, str) else tuple(match)
        rung = self._rung()
        if rung is None or not rung.available():
            out["error"] = self._rung_unavailable_text(self.profile) if rung is not None else "the browser rung is disabled"
            return out

        seen: dict[str, Any] = {}

        def has_session(ctx: Any) -> Optional[bool]:
            from ..session_watch import read_session
            try:
                seen["logged_in"], seen["expires"] = read_session("x", ctx.cookies(["https://x.com"]))
                return seen["logged_in"]
            except Exception:  # noqa: BLE001
                return None

        def work(ctx: Any) -> dict[str, Any]:
            if has_session(ctx) is False:            # no session: X would only show its login wall, so do not even ask
                out["logged_in"] = False
                out["error"] = "no X session in the browser profile"
                return out
            page = ctx.new_page()
            got: list[Any] = []

            def on_response(response: Any) -> None:
                if any(m in response.url for m in matches):
                    try:
                        got.append(response.json())
                    except Exception:  # noqa: BLE001 - a non-JSON answer is skipped
                        pass

            page.on("response", on_response)
            try:
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=int(timeout_s * 1000))
                except Exception as exc:  # noqa: BLE001
                    out["error"] = f"navigation: {str(exc).splitlines()[0][:160]}"
                deadline = time.monotonic() + timeout_s
                while not got and time.monotonic() < deadline:
                    page.wait_for_timeout(400)
                    if "/login" in page.url or "/i/flow/" in page.url:
                        break
                if got:
                    page.wait_for_timeout(600)
                out["final_url"] = page.url
                out["logged_in"] = has_session(ctx)
                out["data"] = list(got)
                if not got and not out["error"]:
                    out["error"] = "no timeline data within the time limit"
                return out
            finally:
                try:
                    page.close()
                except Exception:  # noqa: BLE001
                    pass

        with self._lane_for(url, purpose="reading X with the saved session", ttl_s=LANE_TTL_S) as held:
            if held is not None and not held.acquired:
                out["error"] = busy_text(held.domain, held.held_by, held.since)
                return out
            # the profile opens once: while a person uses it in a window (a login, a check) the read is skipped, so the
            # alerts lane never waits behind that window
            if not rung._gate.acquire(timeout=5):
                out["error"] = "the browser profile is open in a window (a login or a check); X is read on the next round"
                return out
            try:
                return rung._worker.call(lambda: work(rung._ensure_context()), timeout=timeout_s + 60)
            except Exception as exc:  # noqa: BLE001
                try:
                    rung._reset_after_error()
                except Exception:  # noqa: BLE001
                    pass
                out["error"] = f"{type(exc).__name__}: {str(exc).splitlines()[0][:160] if str(exc) else ''}"
                return out
            finally:
                rung._gate.release()
                self.report_session("x", seen.get("logged_in"), seen.get("expires"))

    #: Set by the services: ``(site, logged_in, expires_ts)`` after each read that looked at a saved session.
    on_session: Any = None

    def report_session(self, site: str, logged_in: Optional[bool], expires_ts: Optional[float]) -> None:
        if self.on_session is None or logged_in is None:
            return
        try:
            self.on_session(site, logged_in, expires_ts)
        except Exception as exc:  # noqa: BLE001 - a notice never spoils a read
            log.warning("session notice failed: %s", exc)

    def open_plain_window(self, url: str, *, timeout_s: float = 900.0, popen: Any = None) -> dict[str, Any]:
        """Open ``url`` in an ordinary window of the shared profile: the browser started as a plain program, with no
        automation switches and no remote control, so sign-in pages that refuse automated browsers (Google's "this
        browser may not be secure") accept it. Returns when the person closes the window, like :meth:`open_for_human`;
        the cookies stay in the profile for the headless reads. Falls back to :meth:`open_for_human` without an executable."""
        import subprocess
        from ..hoard_link.web.browser import find_chromium, system_browsers
        rung = self._rung()
        if sys.platform.startswith(("win", "darwin")):
            exe = None        # there the profile belongs to the system browser channel the automated reads use
        else:
            exe = next((b for b in system_browsers() if "chrom" in b.lower()), None) or find_chromium()
        if rung is None or not exe or "headless" in Path(exe).name:
            return {**self.open_for_human(url, timeout_s=timeout_s), "plain": False}
        profile = Path(rung.profile_dir)
        profile.mkdir(parents=True, exist_ok=True)
        args = [exe, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "--new-window", url]
        args.insert(2, "--password-store=basic")       # the same cookie key the automated browser uses on Linux
        # Ubuntu 23.10+ forbids the unprivileged user namespaces Chromium's sandbox needs (it aborts with "No usable
        # sandbox"); the automated reads run without it too
        args.insert(2, "--no-sandbox")
        with self._lane_or_raise(url, "a person signs in in a window", LANE_TTL_S, wait_s=LANE_HUMAN_WAIT_S):
            if not rung._gate.acquire(timeout=60):
                raise TantalusError("busy", "the browser profile is busy", "Try again in a minute.")
            try:
                try:
                    rung._worker.call(rung._release_in_worker, timeout=30)   # the profile opens in one browser at a time
                except Exception:  # noqa: BLE001
                    pass
                started = time.monotonic()
                proc = None
                for _attempt in range(3):
                    _wait_profile_free(profile)                # the closed reader can take a moment to let go of the profile
                    proc = (popen or subprocess.Popen)(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    started = time.monotonic()
                    try:
                        proc.wait(timeout=EARLY_EXIT_S)
                    except subprocess.TimeoutExpired:
                        break                                  # the window is up
                    if popen is not None:
                        break                                  # a test double: it "closed" at once
                else:
                    return {"url": url, "plain": True, "browser": Path(exe).name, "closed_by_user": False,
                            "error": "the browser closed at once (the profile is still in use); try again in a minute"}
                closed = True
                try:
                    proc.wait(timeout=max(1.0, timeout_s - (time.monotonic() - started)))
                except subprocess.TimeoutExpired:
                    closed = False
                    proc.terminate()
                    try:
                        proc.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                return {"url": url, "plain": True, "browser": Path(exe).name, "closed_by_user": closed}
            finally:
                rung._gate.release()

    def close(self) -> None:
        super().close()
        if self._own_rung and self._browser not in (None, False):
            try:
                self._browser.close()
            except Exception:  # noqa: BLE001
                pass

    # ================================================================== browser lanes (Agora #265)
    @contextmanager
    def _lane_for(self, url: str, *, purpose: str, ttl_s: float, wait_s: Optional[float] = None) -> Iterator[Any]:
        """The Hub's lane for the site (and for the persistent browser profile) to hold while a browser is open on it, so no
        other app drives the same shop, or this Edge profile, at the same moment. Nothing happens without the Hub, on a test
        transport (``use_hub`` off) or with ``TANTALUS_LANES=0``: a ``None`` comes back. When another app keeps the lane
        past ``lane_wait_s`` the lane comes back with ``acquired == False`` and ``held_by`` filled in. A Hub that did not answer
        is not asked again for ``HUB_DOWN_FOR_S``."""
        if not self.use_hub or not getattr(self.config, "lanes", True) or time.monotonic() < _hub_down_until[0]:
            yield None
            return
        wait = float(getattr(self.config, "lane_wait_s", 60.0)) if wait_s is None else float(wait_s)
        token_path = getattr(self.config, "token_path", None)
        try:
            held = browser_lane.lane(url, holder=LANE_HOLDER, ttl_s=ttl_s, wait_s=wait, purpose=purpose,
                                     profile=str(self.config.browser_profile_dir), raise_on_busy=False,
                                     token_file=str(token_path) if token_path else None)
            held.acquire()
        except browser_lane.LaneError:
            yield None
            return
        try:
            if held.via == "local":
                _hub_down_until[0] = time.monotonic() + HUB_DOWN_FOR_S
            yield held
        finally:
            held.release()

    @contextmanager
    def _lane_or_raise(self, url: str, purpose: str, ttl_s: float, wait_s: Optional[float] = None) -> Iterator[Any]:
        with self._lane_for(url, purpose=purpose, ttl_s=ttl_s, wait_s=wait_s) as held:
            if held is not None and not held.acquired:
                raise TantalusError("busy", busy_text(held.domain, held.held_by, held.since),
                                    "Otra app tiene el carril de navegador de ese sitio; se puede reintentar en unos minutos.")
            yield held

    def _attempt_browser(self, url: str, timeout_s: float, fr: FetchResult, *, window: bool) -> FetchResult:
        with self._lane_for(url, purpose="reading a page in a " + ("window" if window else "headless browser"),
                            ttl_s=LANE_TTL_S) as held:
            if held is not None and not held.acquired:
                fr.tier = "window" if window else "browser"
                fr.error = busy_text(held.domain, held.held_by, held.since)
                fr.error_kind = "busy"           # not a block: nothing was asked of the site
                return fr
            return super()._attempt_browser(url, timeout_s, fr, window=window)

    def _record(self, host: str, fr: FetchResult) -> None:
        if fr.error_kind == "busy":
            return                               # the site never saw this read: nothing to remember about the host
        super()._record(host, fr)

    # ================================================================== site profiles
    def _profile_tier(self, url: str, params: Optional[Mapping[str, Any]], min_interval_s: Optional[float]) -> tuple[str, Optional[float], Any]:
        """The tier the retailer's profile asks for (``extract.sites``): a visible window, the headless browser, or plain
        ``auto``. Returns ``(tier, min_interval_s, refused_result_or_None)``."""
        try:
            from ..extract.sites import needs_browser, profile_for_host, window_ok
        except Exception:  # noqa: BLE001 - a profile lookup must never break a fetch
            return "auto", min_interval_s, None
        host = (urlsplit(url).hostname or "").lower()
        try:
            window = bool(window_ok(url)) and (self.db.get_setting("browser.window", "1") or "1") == "1"
            if window:
                row = self.state.get(host)
                if float(row.get("blocked_until_ts") or 0) > self.clock():
                    fr = FetchResult(url=url, fetched_at=self.clock())
                    return "window", min_interval_s, self._cooldown_result(fr, host, row, "window")   # refused recently: leave it alone
                profile = profile_for_host(url)
                interval = float(profile.min_interval_s) if profile else 60.0
                return "window", max(float(min_interval_s or 0), interval), None
            if needs_browser(url):
                return "browser", min_interval_s, None             # the profile says plain http only gets a JS shell / interstitial
        except Exception:  # noqa: BLE001
            pass
        return "auto", min_interval_s, None

    # ================================================================== the family web service
    def _hub_ready(self, headers: Optional[Mapping[str, str]], accept: str, extra: Mapping[str, Any]) -> bool:
        """Can this request go through the hub? Only plain public fetches: no custom headers, no MIME filter, no other profile."""
        if not self.use_hub or self.offline or headers or extra.get("allowed_mime") or extra.get("profile") not in (None, safety.PUBLIC):
            return False
        return accept in ("html", "json", "any") and fam_web.available()

    def _get_locked(self, url, host, tier, headers, accept, etag, last_modified, respect_robots, min_interval_s, timeout_s, cap,
                    retries, profile, allowed_mime, fr, memo, stale_entry=None):
        if getattr(self._hub_local, "robots", None) is not None and tier in ("auto", "http"):
            respect_robots = False        # the hub reads (and caches) robots.txt for the whole family; see _attempt_http
        return super()._get_locked(url, host, tier, headers, accept, etag, last_modified, respect_robots, min_interval_s, timeout_s,
                                   cap, retries, profile, allowed_mime, fr, memo, stale_entry=stale_entry)

    def _attempt_http(self, url, headers, accept, etag, last_modified, timeout_s, cap, retries, profile, allowed_mime, fr, memo):
        robots = getattr(self._hub_local, "robots", None)
        if robots is not None and not headers:
            answer = fam_web.fetch(url, tier="http", accept=accept, etag=etag, last_modified=last_modified, respect_robots=robots,
                                   max_bytes=cap, timeout=timeout_s, fresh=True)     # a watcher needs the page as it is now
            if _served_by_hub(answer):
                return self._from_hub(answer, fr)
            if robots and accept == "html":        # the hub is gone: the robots.txt check we skipped happens here
                allowed, note = self.robots.check(url)
                if not allowed:
                    fr.error = f"robots.txt of {(urlsplit(url).hostname or '').lower()} disallows this path"
                    fr.error_kind = "robots"
                    return fr
                fr.note = note
        return super()._attempt_http(url, headers, accept, etag, last_modified, timeout_s, cap, retries, profile, allowed_mime, fr, memo)

    @staticmethod
    def _from_hub(answer: Mapping[str, Any], fr: FetchResult) -> FetchResult:
        fr.final_url = answer.get("final_url") or answer.get("url") or fr.url
        fr.status = int(answer.get("status") or 0)
        fr.headers = {str(k).lower(): str(v) for k, v in (answer.get("headers") or {}).items()}
        fr.content_type = answer.get("content_type") or fr.headers.get("content-type", "")
        fr.text = answer.get("text") or ""
        fr.body = answer.get("body")
        fr.etag = answer.get("etag") or ""
        fr.last_modified = answer.get("last_modified") or ""
        fr.not_modified = bool(answer.get("not_modified"))
        fr.truncated = bool(answer.get("truncated"))
        fr.from_cache = bool(answer.get("from_cache"))
        fr.ok = bool(answer.get("ok"))
        fr.blocked = bool(answer.get("blocked"))
        fr.block_reason = answer.get("block_reason") or ""
        fr.error = answer.get("error") or ""
        fr.error_kind = answer.get("error_kind") or ""
        fr.elapsed_ms = int(answer.get("elapsed_ms") or answer.get("ms") or 0)
        fr.tier = "http" if answer.get("tier") in (None, "", "cache") else str(answer["tier"])
        fr.note = "served by the family web service"
        return fr

    # ================================================================== messages
    def _rung_unavailable_text(self, profile: str) -> str:
        rung = self._rung()
        if rung is None:
            return "the browser rung is disabled (TANTALUS_BROWSER=0)" if not getattr(self.config, "browser", True) \
                else "the browser rung is disabled"
        return super()._rung_unavailable_text(profile)


def _served_by_hub(answer: Mapping[str, Any]) -> bool:
    """True when the hub really fetched (or refused) the page, False when the hub itself could not serve the call."""
    if answer.get("error") == "hub unreachable":
        return False
    return "tier" in answer or bool(answer.get("ok"))

