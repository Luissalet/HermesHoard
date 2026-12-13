"""Short-lived, single-use continuations for verified shopping batches."""
from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time

from .errors import TantalusError


def signature(args):
    payload = args.model_dump(mode="json", exclude={"continuation", "limit"})
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).digest()


class OfferBatches:
    def __init__(self):
        self._lock = threading.Lock()
        self._entries = {}

    def _expire(self, now):
        for token, (deadline, _, _) in list(self._entries.items()):
            if deadline <= now:
                del self._entries[token]

    def take(self, token, key):
        with self._lock:
            self._expire(time.monotonic())
            data = self._entries.get(token)
            if not data or data[1] != key:
                raise TantalusError("invalid", "Expired or mismatched offer search. Repeat the original search.")
            deadline, _, payload = self._entries.pop(token)
        return deadline, json.loads(payload)

    def save(self, deadline, key, snapshot):
        payload = json.dumps(snapshot, ensure_ascii=False).encode()
        with self._lock:
            now = time.monotonic()
            self._expire(now)
            if deadline <= now or len(payload) > 1024 * 1024:
                return None
            if len(self._entries) >= 16:
                del self._entries[next(iter(self._entries))]
            token = secrets.token_urlsafe(24)
            self._entries[token] = (deadline, key, payload)
            return token
