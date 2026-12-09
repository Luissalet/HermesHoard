"""Optional, bounded comparison of local detail reads with the central catalogue."""

from __future__ import annotations

import threading
import time

from .family_related import SCOPE, item_uri
from .hoard_link import fam_know


class MemoryShadow:
    def __init__(self, enabled: bool):
        self.enabled = enabled
        self._lock = threading.Lock()
        self._busy = False
        self._expiry: dict[str, float] = {}
        self._counts = {"present": 0, "missing": 0, "unavailable": 0}

    def submit(self, kind: str, record: dict) -> None:
        if not self.enabled or any(record.get(key) for key in ("private", "archived", "history_only")):
            return
        uri = item_uri(kind, record["id"])
        now = time.monotonic()
        with self._lock:
            if self._busy or self._expiry.get(uri, 0) > now:
                return
            self._busy = True
        try:
            threading.Thread(target=self._compare, args=(uri,), name="hermes-memory-shadow", daemon=True).start()
        except RuntimeError:
            with self._lock:
                self._busy = False

    def _compare(self, uri: str) -> None:
        state = "unavailable"
        try:
            answer = fam_know.get(uri, scope=SCOPE, timeout_s=2.5)
            if answer.get("ok") and not answer.get("cached"):
                result = answer.get("result") or {}
                if any(card.get("uri") == uri for card in result.get("items") or []):
                    state = "present"
                elif uri in (result.get("missing") or []):
                    state = "missing"
        finally:
            with self._lock:
                self._counts[state] += 1
                self._expiry.pop(uri, None)
                if len(self._expiry) >= 128:
                    self._expiry.pop(next(iter(self._expiry)))
                self._expiry[uri] = time.monotonic() + (10 if state == "unavailable" else 60)
                self._busy = False

    def summary(self) -> dict:
        with self._lock:
            return {"backend": "shadow" if self.enabled else "local", **self._counts}
