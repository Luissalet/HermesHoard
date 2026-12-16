"""Warns before a saved site session runs out, and once when it is gone.

The sources that need a login (posts on X, Facebook Marketplace) read with the session saved in Hermes's browser profile.
The session cookie says when it expires: that date is kept (never the value), shown in Settings and announced a week and a
day before, so the person logs in again while the sources still work.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Optional

from . import rules
from .model import NEEDS_HUMAN

log = logging.getLogger("tantalus.sessions")

DAY = 86400.0
WARN_DAYS = (7, 1)
SITES = {"x": ("X", "https://x.com/home", ("auth_token",)),
         "facebook": ("Facebook", "https://www.facebook.com/marketplace", ("c_user", "xs"))}


def read_session(site: str, cookies: Optional[Iterable[dict[str, Any]]]) -> tuple[bool, Optional[float]]:
    """``(logged_in, expires_ts)`` from the browser's cookies. The first cookie to expire ends the session; one without a
    date lasts as long as the browser keeps it."""
    names = SITES[site][2]
    found = [c for c in cookies or [] if c.get("name") in names]
    dates = [float(c["expires"]) for c in found if isinstance(c.get("expires"), (int, float)) and c["expires"] > 0]
    return any(c.get("name") == names[0] for c in found), min(dates) if dates else None


class SessionWatch:
    def __init__(self, store: Any, dispatch: Callable[..., Any], get: Callable[[str, Any], Any], set_: Callable[[str, str], None], *,
                 lang: Callable[[], str] = lambda: "es", clock: Callable[[], float] = time.time):
        self.store, self.dispatch = store, dispatch
        self.get, self.set = get, set_
        self.lang, self.clock = lang, clock

    def observe(self, site: str, logged_in: Optional[bool], expires_ts: Optional[float] = None) -> Optional[dict[str, Any]]:
        """Record what a read saw; returns the alert it raised, if any."""
        if logged_in is None or site not in SITES:
            return None
        now = self.clock()
        before = self.get(f"session.{site}.state", "") or ""
        self.set(f"session.{site}.state", "ok" if logged_in else "login")
        self.set(f"session.{site}.checked_ts", str(now))
        self.set(f"session.{site}.expires_ts", str(expires_ts) if logged_in and expires_ts else "")
        es = self.lang() == "es"
        name, url, _ = SITES[site]
        if not logged_in:
            if before != "ok":
                return None
            return self._alert(site, "lost", "high", f"Se ha cerrado la sesión de {name}" if es else f"The {name} session has ended",
                               f"Hermes ya no puede leer {name}. Vuelve a conectarla en Ajustes." if es
                               else f"Hermes can no longer read {name}. Connect it again in Settings.", url, now)
        if not expires_ts:
            return None
        left = (expires_ts - now) / DAY
        due = [days for days in WARN_DAYS if left <= days]
        if not due or left <= 0:
            return None
        day = datetime.fromtimestamp(expires_ts, timezone.utc).strftime("%d/%m/%Y")
        days = max(1, round(left))
        return self._alert(site, f"{int(expires_ts)}:{min(due)}", "medium" if min(due) > 1 else "high",
                           f"La sesión de {name} caduca el {day}" if es else f"The {name} session expires on {day}",
                           (f"Queda{'n' if days > 1 else ''} {days} día{'s' if days > 1 else ''}. Conéctala de nuevo en Ajustes para no perder avisos." if es
                            else f"{days} day{'s' if days > 1 else ''} left. Connect it again in Settings so no alert is missed."), url, now)

    def status(self, site: str) -> dict[str, Any]:
        def number(key: str) -> Optional[float]:
            try:
                return float(self.get(f"session.{site}.{key}", "") or 0) or None
            except (TypeError, ValueError):
                return None

        expires = number("expires_ts")
        return {"session_expires_ts": expires, "session_days_left": max(0, int((expires - self.clock()) // DAY)) if expires else None}

    def _alert(self, site: str, what: str, severity: str, title: str, summary: str, url: str, now: float) -> Optional[dict[str, Any]]:
        key = rules.dedupe_key(f"session:{site}", NEEDS_HUMAN, what, None)
        if self.store.recent_event(key, now - 30 * DAY if what != "lost" else now - DAY):
            return None
        event = self.store.add_event({"type": NEEDS_HUMAN, "severity": severity, "status": "confirmed", "dedupe_key": key, "url": url,
                                      "title": title, "summary": summary, "detected_at": now, "data": {"session": site}})
        try:
            self.dispatch(event)
        except Exception as error:  # noqa: BLE001 - the alert is kept even if no channel takes it
            log.warning("session alert not sent: %s", error)
        return event


__all__ = ["SessionWatch", "read_session", "SITES", "WARN_DAYS"]
