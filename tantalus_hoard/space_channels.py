"""On-demand discovery from selected Magellan channels for a single web space."""
from collections import Counter
import re
from typing import Literal

from pydantic import Field

from . import spaces
from .compare import _fold
from .errors import TantalusError
from .hoard_link import family
from .space_sources import public_link
from .source_rules import SourceRules

Channel = Literal["web", "news", "papers", "code", "images", "videos"]


class ScanArgs(SourceRules, spaces.SpaceArgs):
    channels: list[Channel] = Field(default_factory=list, max_length=6,
        description="Manual web searches only. Omit for the ordinary refresh.")
    language: str = Field("", max_length=5, description="Web and video index locale, e.g. es-ES, en, all.")
    page: int = Field(1, ge=1, le=10, description="Pages beyond one require web, images or videos only.")


def text(value, limit):
    return " ".join(value[:limit].split()) if isinstance(value, str) else ""


def provenance(hit, args):
    # A single channel does not require Magellan's route fusion.
    found = set()
    routes = hit.get("routes")
    if isinstance(routes, list):
        for route in routes[:12]:
            if isinstance(route, dict):
                found.add(text(route.get("route"), 120).split("/")[0])
    channels = [ch for ch in args.channels if ch in found] if len(args.channels) > 1 else args.channels
    if not channels:
        return None
    data = dict(channels=channels, page=args.page, engine=text(hit.get("engine"), 120))
    if args.language and {"web", "videos"}.intersection(channels):
        data["language"] = args.language
    if "papers" in channels:
        authors = hit.get("authors")
        if isinstance(authors, list):
            data["authors"] = [text(x, 90) for x in authors[:5] if text(x, 90)]
        data["doi"] = text(hit.get("doi"), 140)
    if "images" in channels and isinstance(hit.get("media"), dict):
        for name in ("provider", "creator", "license"):
            data[name] = text(hit["media"].get(name), 130)
    if "videos" in channels:
        video = hit.get("video")
        if not isinstance(video, dict) or video.get("metadata_status") not in ("indexed", "oembed", "sepia"):
            return None
        for name in ("provider", "author", "metadata_status"):
            data[name] = text(video.get(name), 130)
        duration = video.get("duration_seconds")
        if type(duration) is int and 0 < duration <= 31536000:
            data["duration_seconds"] = duration
    return data


def prepare(hit, args, space):
    if not isinstance(hit, dict):
        return None
    title = text(hit.get("title"), 160)
    snippet = text(hit.get("snippet"), 450)
    url = hit.get("url")
    if not title or not isinstance(url, str) or not 1 <= len(url) <= 1500:
        return None
    source = provenance(hit, args)
    if not source:
        return None
    terms = [title, snippet, *source.get("authors", [])]
    terms.extend(source.get(k, "") for k in ("author", "creator", "doi", "provider"))
    if not spaces._match(_fold(" ".join(terms)), space):
        return None
    try:
        link = public_link(spaces._url(url))
    except TantalusError:
        return None
    if not args.accepts(link):
        return None
    return spaces.EntryArgs(space_id=args.space_id, title=title, url=link, notes=snippet), source


def scan(svc, args):
    if not args.channels:
        if args.page != 1 or args.language or args.filters():
            raise TantalusError("invalid", "Choose search channels first.")
        return spaces.scan(svc, args)
    if svc.config.offline:
        raise TantalusError("invalid", "Sin conexión.")
    s = spaces._get(svc, args.space_id, True)
    if s["kind"] != "web":
        raise TantalusError("invalid", "Choose a web space.")
    query = " ".join(filter(None, (s["query"], s["context"])))
    hits, errors = request_hits(args, query, 50, fresh=True)
    counts, keys = Counter(), []
    skipped = duplicates = 0
    # Keep the ordinary daily refresh clock separate. Discard in-flight
    # results if the user changed or archived the space during this request.
    with svc.db.transaction():
        if spaces._get(svc, args.space_id) != s:
            return dict(added=0, issue="changed")
        for hit in hits:
            item = prepare(hit, args, s)
            if item is None:
                skipped += 1
                continue
            entry, source = item
            saved = spaces._add(svc, entry, automatic=True, discovery=source)
            if saved["created"]:
                counts.update(source["channels"])
                keys.append(saved["key"])
            else:
                duplicates += 1
    issue = ("partial" if hits else "unavailable") if errors else ""
    return dict(added=len(keys), keys=keys, retrieved=len(hits), skipped=skipped, duplicates=duplicates,
                added_by_channel={ch: counts[ch] for ch in args.channels},
                provider_issues=len(errors), issue=issue)


def request_hits(args, query, limit, *, fresh=False, days=None):
    channels = set(args.channels)
    if not channels or len(channels) != len(args.channels):
        raise TantalusError("invalid", "Choose distinct channels for a web search.")
    if args.page > 1 and channels - {"web", "images", "videos"}:
        raise TantalusError("invalid", "Page through web, images and videos only.")
    request = dict(query=query, **args.filters(),
                   channels=args.channels, limit=limit, page=args.page, fresh=fresh)
    if args.language:
        if not channels.intersection({"web", "videos"}) or not re.fullmatch(r"all|[a-z]{2}(-[A-Z]{2})?", args.language):
            raise TantalusError("invalid", "Use a locale like es-ES or en for web or videos.")
        request["languages"] = [args.language]
    if days:
        request["freshness_days"] = days
    fail = TantalusError("unavailable", "No se pudo consultar Magellan.", status=502)
    try:
        reply = family.call("magellan", "magellan_search", request, timeout=30)
    except Exception as exc:
        raise fail from exc
    result = reply.get("result") if isinstance(reply, dict) and reply.get("ok") else None
    if not isinstance(result, dict) or not isinstance(result.get("hits"), list):
        raise fail
    hits, errors = result["hits"], result.get("errors", {})
    if len(hits) > limit or not isinstance(errors, dict):
        raise fail
    return hits, errors


def instant(svc, args):
    if svc.config.offline:
        raise TantalusError("invalid", "Sin conexión.")
    query = args.query.strip()
    if args.news or len(query) < 2:
        raise TantalusError("invalid", "Use a public query and choose news in channels.")
    hits, errors = request_hits(args, query, args.limit, fresh=args.fresh, days=args.freshness_days)
    rows = []
    for h in hits:
        if not isinstance(h, dict) or not isinstance(h.get("url"), str) or len(h["url"]) > 1500:
            continue
        try:
            url = public_link(spaces._url(h["url"]))
        except TantalusError:
            continue
        if not args.accepts(url):
            continue
        data = provenance(h, args)
        if not data:
            continue
        rows.append(dict(title=text(h.get("title"), 240), url=url, snippet=text(h.get("snippet"), 500),
                         rank=len(rows)+1, engine=data["engine"], published=text(h.get("published"), 40),
                         discovery=data))
    return dict(hits=rows, errors={text(k, 90):text(v, 120) for k,v in list(errors.items())[:24]},
                skipped=len(hits)-len(rows), via="magellan", channels=args.channels)
