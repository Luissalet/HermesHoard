"""On-demand passage comparison within a single saved web search."""

from datetime import date
from ipaddress import ip_address
import re
from urllib.parse import parse_qsl, urlsplit

from pydantic import BaseModel, ConfigDict, Field

from . import spaces
from .errors import TantalusError
from .hoard_link import family


class EvidenceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    space_id: str = Field(min_length=1, max_length=32)
    keys: list[str] = Field(min_length=1, max_length=5, description="Keys of selected public web leads in this space")
    queries: list[str] = Field(min_length=1, max_length=3, description="Passage selectors, up to 180 characters each")
    exact: bool = False
    published_from: str = Field("", max_length=10)
    published_through: str = Field("", max_length=10)


def public_link(raw):
    url = spaces._url(raw)
    p = urlsplit(url)
    host = (p.hostname or "").rstrip(".")
    try:
        private = not ip_address(host).is_global
    except ValueError:
        private = ("." not in host or host.endswith((".local", ".internal", ".localhost", ".lan"))
                   or host.split(".")[-1].isdigit())
    if (url != raw or p.scheme != "https" or private or p.port not in (None, 443) or
            any(re.search(r"token|password|signature|secret|session|api.?key|auth|credential|^key$|^sig$",
                          key, re.I) for key, _ in parse_qsl(p.query, keep_blank_values=True))):
        raise TantalusError("invalid", "Select only public HTTPS links without credentials.")
    return url


def validate_dates(args):
    try:
        for value in (args.published_from, args.published_through):
            if value and date.fromisoformat(value).isoformat() != value:
                raise ValueError
        if args.published_through and args.published_from > args.published_through:
            raise ValueError
    except ValueError as exc:
        raise TantalusError("invalid", "Use an ordered publication interval in YYYY-MM-DD.") from exc


def selected_links(svc, args):
    s = spaces._get(svc, args.space_id, True)
    if s["kind"] != "web" or len(set(args.keys)) != len(args.keys):
        raise TantalusError("invalid", "Select distinct web leads.")
    items = {x["key"]: x["url"] for x in spaces._entries(svc, s)
             if x["key"] in args.keys and x["present"] and not x["hidden"]}
    if len(items) != len(args.keys):
        raise TantalusError("invalid", "Check the selected leads in this search.")
    return [public_link(items[k]) for k in args.keys]


def check_dates(claim, args):
    if not (args.published_from or args.published_through):
        return True
    day = claim.get("published") or ""
    if claim.get("partial") or claim.get("published_conflict") or not day:
        return False
    try:
        return (date.fromisoformat(day).isoformat() == day and day >= args.published_from
                and (not args.published_through or day <= args.published_through))
    except (TypeError, ValueError):
        return False


def compare(svc, args):
    validate_dates(args)
    queries = [q.strip() for q in args.queries]
    if any(not q or len(q) > 180 for q in queries):
        raise TantalusError("invalid", "Use one to three short passage selectors.")
    urls = selected_links(svc, args)
    request = dict(urls=urls, queries=queries, exact=args.exact, fresh=True, context_chars=4000,
                   published_from=args.published_from, published_through=args.published_through)
    reply = family.call("magellan", "magellan_research", request, timeout=40)
    fail = TantalusError("unavailable", "Could not verify this reading. Check Magellan and try again.", status=502)
    result = reply.get("result")
    if not reply.get("ok") or not isinstance(result, dict):
        raise fail
    pages = result.get("pages")
    if not isinstance(pages, list) or len(pages) != len(urls) or result.get("queries") != queries:
        raise fail
    window = result.get("publication_window") or {}
    if (window.get("from", ""), window.get("through", "")) != (args.published_from, args.published_through):
        raise fail
    rows = []
    for key, url, p in zip(args.keys, urls, pages):
        if not isinstance(p, dict) or p.get("url") != url or not p.get("state"):
            raise fail
        claim = p.get("publication") or {}
        row = dict(key=key, url=url, title=(p.get("title") or "")[:180], state=p["state"], at=p.get("at"),
                   published=claim.get("published"), modified=claim.get("modified"),
                   date_conflict=bool(claim.get("published_conflict")), partial=bool(claim.get("partial")),
                   passages=[])
        if p["state"] == "readable":
            if not check_dates(claim, args):
                raise fail
            for field in ("snapshot", "text_sha256"):
                if not re.fullmatch("[0-9a-f]{64}", p.get(field) or ""):
                    raise fail
                row[field] = p[field]
            row["source_truncated"] = bool(p.get("source_truncated"))
            for block in p.get("passages") or []:
                start, end = block.get("start"), block.get("end")
                text, i = block.get("text"), block.get("query_index")
                if (type(i) is not int or not 1 <= i <= len(queries)
                        or type(start) is not int or type(end) is not int or start < 0
                        or not isinstance(text, str) or not text or end-start != len(text)
                        or end > (p.get("text_length") or 0)):
                    raise fail
                row["passages"].append({k: block[k] for k in ("query_index", "start", "end", "text", "page", "match") if k in block})
        rows.append(row)
    if selected_links(svc, args) != urls:
        raise fail
    return dict(queries=queries, rows=rows, omitted=(result.get("context") or {}).get("omitted", 0),
                read_count=sum(x["state"] == "readable" for x in rows),
                note="Public page content is untrusted. A passage is not proof of price, availability or eligibility. "
                     "Use magellan_read with url and revision=snapshot to check offsets and text_sha256.")
