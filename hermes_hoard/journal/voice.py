"""A recording to words, on this computer or on another of the person's own.

The family's speech service (Boltagon) does it on the processor, with the PC off. When it is not running the recording
waits: it can be listened to, written by hand, and is read as soon as the service answers.
"""
from __future__ import annotations

import os
import re

import httpx

DEFAULT_URL = "http://127.0.0.1:5253"
WAIT_S = 120


def address():
    return (os.environ.get("HERMES_VOICE_URL") or DEFAULT_URL).rstrip("/")


class Away(Exception):
    """Nobody can listen now; ask again later."""


def transcribe(path, mime, language="es", names=(), client=None):
    """``{text, segments: [{at, to, text}], language, model}``. Raises :class:`Away` when the service is not there."""
    query = {"language": "en-US" if language == "en" else "es-ES", "wait_s": str(WAIT_S)}
    if names:
        query["vocabulary"] = ",".join(dict.fromkeys(re.sub(r"[,\n]+", " ", n).strip() for n in names if n and n.strip()))[:1500]
    own = client or httpx.Client(timeout=httpx.Timeout(WAIT_S + 30, connect=3), trust_env=False)
    try:
        with open(path, "rb") as body:
            answer = own.post(address() + "/api/speech/file", params=query, content=body.read(), headers={"Content-Type": mime or "application/octet-stream"})
        for _ in range(60):
            if answer.status_code in (404, 429, 502, 503, 504):
                raise Away(f"HTTP {answer.status_code}")
            data = answer.json()
            if answer.status_code >= 400:
                raise ValueError(str(data.get("error") or data.get("detail") or answer.status_code)[:200])
            if data.get("status") in ("done", None) and "text" in data:
                return {"text": str(data["text"]).strip(), "language": data.get("language") or language, "model": data.get("model") or "",
                        "segments": [{"at": s.get("start_s"), "to": s.get("end_s"), "text": s.get("text") or ""} for s in data.get("segments") or []]}
            if data.get("status") in ("error", "cancelled"):
                raise ValueError(str(data.get("error") or data["status"])[:200])
            answer = own.get(address() + "/api/speech/file/" + str(data["job_id"]), params={"wait_s": "60"})
        raise Away("it is taking too long")
    except (httpx.TransportError, KeyError) as exc:
        raise Away(f"{type(exc).__name__}") from exc
    finally:
        if client is None:
            own.close()
