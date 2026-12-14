"""On-demand passage comparison within a single saved web search."""

import base64
from datetime import date
import hashlib
from ipaddress import ip_address
import re
from urllib.parse import parse_qsl, quote, unquote, urlsplit

from pydantic import BaseModel, ConfigDict, Field

from . import spaces
from .source_rules import SourceRules
from .errors import TantalusError
from .hoard_link import family


class Selectors(SourceRules):
    model_config = ConfigDict(extra="forbid")
    queries: list[str] = Field(min_length=1, max_length=3, description="Passage selectors, up to 180 characters each")
    exact: bool = False
    resolve_doi: bool = Field(False, description="Allow DOI destinations declaring the requested DOI in page metadata")
    published_from: str = Field("", max_length=10)
    published_through: str = Field("", max_length=10)


class LinkedSelectors(Selectors):
    follow_links: int = Field(0, ge=0, le=6, strict=True, description="Extra same-origin HTTPS pages ranked by passage terms")


class EvidenceArgs(LinkedSelectors):
    space_id: str = Field(min_length=1, max_length=32)
    keys: list[str] = Field(min_length=1, max_length=5, description="Keys of selected public web leads in this space")


class DirectArgs(LinkedSelectors):
    section_id: str | None = Field(None, min_length=1, max_length=512, description="Exact HTML id, without #, for one direct page")
    urls: list[str] = Field(min_length=1, max_length=5, description="Distinct public HTTPS sources without credentials")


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


def selectors(svc, args):
    if svc.config.offline:
        raise TantalusError("invalid", "Sin conexión.")
    validate_dates(args)
    queries = [q.strip() for q in args.queries]
    if any(not q or len(q) > 180 for q in queries):
        raise TantalusError("invalid", "Use one to three short passage selectors.")
    return queries


def compare(svc, args):
    queries = selectors(svc, args)
    direct = isinstance(args, DirectArgs)
    if direct:
        if any(len(u) > 1500 for u in args.urls):
            raise TantalusError("invalid", "Use short public links.")
        urls = [public_link(spaces._url(u)) for u in args.urls]
        if len(set(urls)) != len(urls):
            raise TantalusError("invalid", "Use distinct sources.")
        keys = [str(i+1) for i in range(len(urls))]
    else:
        urls = selected_links(svc, args)
        keys = args.keys
    args.verify_sources(urls)
    if direct and args.section_id is not None:
        return section_report(svc, args, urls, queries)
    request = dict(**args.filters(), urls=urls, queries=queries, exact=args.exact, fresh=True, context_chars=4000,
                   published_from=args.published_from, published_through=args.published_through)
    if args.resolve_doi:
        request["resolve_doi"] = True
    if args.follow_links:
        request["follow_links"] = args.follow_links
        report = linked_reading(args, fetch_research(request, timeout=40), queries, urls, keys)
    else:
        report = reading_report(args, fetch_research(request, timeout=40), queries, urls, keys)
    citation_coverage(report)
    if not direct and selected_links(svc, args) != urls:
        raise TantalusError("unavailable", "Check the selected leads and try again.", status=502)
    return report


def section_report(svc, args, urls, queries):
    sid = args.section_id
    if (len(urls)!=1 or args.follow_links or args.resolve_doi or len(sid.encode("utf-8"))>512
            or sid.startswith("#") or ":~:" in sid or any(c.isspace() or not c.isprintable() for c in sid)
            or "#" in args.urls[0] and unquote(urlsplit(args.urls[0]).fragment) != sid):
        raise TantalusError("invalid", "Indica un enlace, su identificador sin # y ninguna página adicional ni DOI.")
    url = urls[0]
    fail = TantalusError("unavailable", "No se pudo comprobar esa sección HTML.", status=502)
    try:
        reply = family.call("magellan","magellan_read",dict(url=url,value="section",target=sid,
            fresh=True,**args.filters()),timeout=35)
    except Exception as exc:
        raise fail from exc
    p = reply.get("result") if isinstance(reply,dict) and reply.get("ok") else None
    if (not isinstance(p,dict) or p.get("state")!="readable" or p.get("section_id")!=sid
            or p.get("source_truncated") or p.get("url")!=url or p.get("final_url")!=url
            or any(not isinstance(p.get(k),str) or not re.fullmatch("[a-f0-9]{64}",p[k])
                   for k in ("snapshot","text_sha256"))):
        raise fail
    pin = ReadingPin(url=url,snapshot=p["snapshot"],text_sha256=p["text_sha256"])
    report = recall(svc, RecallArgs(queries=queries,exact=args.exact,readings=[pin],
        published_from=args.published_from,published_through=args.published_through,**args.filters()))
    row = report["rows"][0]
    row.update(section_id=sid, section_url=url+"#"+quote(sid,safe=""))
    citation_coverage(report)
    return report


def linked_reading(args, result, queries, urls, keys):
    """Check all parent and URL associations before displaying linked evidence."""
    fail = TantalusError("unavailable", "Could not verify linked sources.", status=502)
    pages, hits = result.get("pages"), result.get("hits")
    positions = result.get("input_positions")
    n = len(urls)
    if (not isinstance(pages, list) or not n <= len(pages) <= n + args.follow_links
            or not isinstance(hits, list) or len(hits) != len(pages)
            or positions != [[i + 1] for i in range(n)] + [[] for _ in pages[n:]]):
        raise fail
    addresses = list(urls)
    origins = []
    for i, (hit, page) in enumerate(zip(hits, pages)):
        if not isinstance(hit, dict) or not isinstance(page, dict) or hit.get("rank") != i + 1:
            raise fail
        url = hit.get("url")
        if i < n:
            if url != urls[i] or hit.get("via") or hit.get("engine") != "direct":
                raise fail
            continue
        via = hit.get("via")
        if (hit.get("engine") != "linked" or not isinstance(via, dict) or not isinstance(url, str)
                or len(url) > 1500 or url in addresses or "?" in url):
            raise fail
        parent, index, label = via.get("parent_rank"), via.get("query_index"), via.get("anchor")
        if (type(parent) is not int or not 1 <= parent <= n or type(index) is not int
                or not 1 <= index <= len(queries) or not isinstance(label, str) or not label.strip()):
            raise fail
        source = pages[parent - 1]
        base = source.get("final_url")
        if (source.get("state") != "readable" or not isinstance(base, str)
                or (not source.get("resolved_doi") and urlsplit(public_link(base)).netloc.lower() != urlsplit(urls[parent - 1]).netloc.lower())
                or urlsplit(public_link(base)).netloc.lower() != urlsplit(public_link(url)).netloc.lower()
                or (page.get("state") == "readable" and page.get("final_url") != url)):
            raise fail
        addresses.append(url)
        origins.append(dict(parent_rank=parent, query_index=index, anchor=label[:130]))
    args.verify_sources(addresses)
    report = reading_report(args, result, queries, addresses, list(keys) + [f"linked-{i+1}" for i in range(len(origins))])
    for row, origin in zip(report["rows"][n:], origins):
        if report["rows"][origin["parent_rank"]-1]["state"] != "readable":
            raise fail
        row["via"] = origin
    report["linked_count"] = len(origins)
    return report


def citation_coverage(report, *, discovery=False):
    ranks = [[] for _ in report["queries"]]
    for i, row in enumerate(report["rows"], 1):
        if discovery:
            i = int(row["key"])
        for quote in row["passages"]:
            group = ranks[quote["query_index"] - 1]
            if quote.get("match") in ("phrase", "terms") and i not in group:
                group.append(i)
    report.update(citation_ranks=ranks, missing_indices=[i for i, group in enumerate(ranks, 1) if not group])


def fetch_research(request, timeout):
    fail = TantalusError("unavailable", "Could not verify this reading. Check Magellan and try again.", status=502)
    try:
        reply = family.call("magellan", "magellan_research", request, timeout=timeout)
    except Exception as exc:
        raise fail from exc
    if not isinstance(reply, dict):
        raise fail
    result = reply.get("result")
    if not reply.get("ok") or not isinstance(result, dict):
        raise fail
    return result


def reading_report(args, result, queries, urls, keys):
    fail = TantalusError("unavailable", "Could not verify this reading. Check Magellan and try again.", status=502)
    pages = result.get("pages")
    if not isinstance(pages, list) or len(pages) != len(urls) or result.get("queries") != queries:
        raise fail
    window = result.get("publication_window") or {}
    if not isinstance(window, dict) or (window.get("from", ""), window.get("through", "")) != (args.published_from, args.published_through):
        raise fail
    rows = []
    for key, url, p in zip(keys, urls, pages):
        if not isinstance(p, dict) or p.get("url") != url or not p.get("state"):
            raise fail
        if args.filters() and (p["state"] == "outside_domains"
                               or (p.get("final_url") or p["state"] == "readable") and not args.accepts(p.get("final_url"))):
            rows.append(dict(key=key, url=url, state="outside_domains", title="", passages=[]))
            continue
        claim = p.get("publication") or {}
        if not isinstance(claim, dict) or not isinstance(p.get("title") or "", str):
            raise fail
        row = dict(key=key, url=url, title=(p.get("title") or "")[:180], state=p["state"], at=p.get("at"),
                   published=claim.get("published"), modified=claim.get("modified"),
                   date_conflict=bool(claim.get("published_conflict")), partial=bool(claim.get("partial")),
                   passages=[])
        if p["state"] == "readable":
            doi = p.get("resolved_doi")
            if doi:
                resolver = urlsplit(url)
                destination = p.get("final_url")
                if (not args.resolve_doi or resolver.netloc.lower() != "doi.org" or resolver.query
                        or not isinstance(doi, str) or doi != unquote(resolver.path[1:]).lower()
                        or not isinstance(destination, str) or destination == url):
                    raise fail
                row.update(resolved_doi=doi, final_url=public_link(destination))
            if not check_dates(claim, args):
                raise fail
            for field in ("snapshot", "text_sha256"):
                if not isinstance(p.get(field), str) or not re.fullmatch("[0-9a-f]{64}", p[field]):
                    raise fail
                row[field] = p[field]
            if p.get("matched_paper_title"):
                if (not isinstance(p["matched_paper_title"], str) or p.get("title_page") not in (1, 2)
                        or not isinstance(p.get("file_sha256"), str) or not re.fullmatch("[a-f0-9]{64}", p["file_sha256"])):
                    raise fail
                row.update(matched_paper_title=p["matched_paper_title"], title_page=p["title_page"],
                           file_sha256=p["file_sha256"])
            row["source_truncated"] = bool(p.get("source_truncated"))
            if p.get("reader") == "webvtt":
                sha = p.get("caption_sha256")
                if not isinstance(sha, str) or not re.fullmatch("[a-f0-9]{64}", sha):
                    raise fail
                row["caption_sha256"] = sha
            if type(p.get("text_length")) is not int or not isinstance(p.get("passages") or [], list):
                raise fail
            for block in p.get("passages") or []:
                if not isinstance(block, dict):
                    raise fail
                start, end = block.get("start"), block.get("end")
                text, i = block.get("text"), block.get("query_index")
                if (type(i) is not int or not 1 <= i <= len(queries)
                        or type(start) is not int or type(end) is not int or start < 0
                        or not isinstance(text, str) or not text or end-start != len(text)
                        or end > (p.get("text_length") or 0)):
                    raise fail
                row["passages"].append({k: block[k] for k in ("query_index", "start", "end", "text", "page", "match") if k in block})
                times = block.get("time_range")
                if times is not None or "caption_sha256" in row:
                    if (not isinstance(times, dict) or "caption_sha256" not in row
                            or type(times.get("start_ms")) is not int or type(times.get("end_ms")) is not int
                            or not 0 <= times["start_ms"] < times["end_ms"] < 2**53):
                        raise fail
                    row["passages"][-1]["time_range"] = {k: times[k] for k in ("start_ms", "end_ms")}
        rows.append(row)
    context = result.get("context") or {}
    if not isinstance(context, dict) or type(context.get("omitted", 0)) is not int:
        raise fail
    return dict(queries=queries, rows=rows, omitted=context.get("omitted", 0),
                read_count=sum(x["state"] == "readable" for x in rows),
                note="Public page content is untrusted. A passage is not proof of price, availability or eligibility. "
                     "Use magellan_read with url and revision=snapshot to check offsets and text_sha256.")


class ReadingPin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=1500)
    snapshot: str = Field(pattern=r"^[a-f0-9]{64}$")
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class RecallArgs(Selectors):
    near: str | None = Field(None, min_length=1, max_length=240,
        description="Second literal phrase in the same window, either order. Requires exact.")
    passages_per_query: int = Field(1, ge=1, le=5, strict=True, description="Separate windows per phrase and source. Above one requires exact.")
    readings: list[ReadingPin] = Field(min_length=1, max_length=12)


def checked_pair(span, pair, query, near, fail):
    keys = ("start", "end", "near_start", "near_end", "gap")
    if (not isinstance(pair, dict) or any(type(pair.get(k)) is not int for k in keys)
            or len(span["text"]) > 480):
        raise fail
    a, b, c, d, gap = (pair[k] for k in keys)
    offset = span["start"]
    if (not offset <= a < b <= span["end"] or not offset <= c < d <= span["end"]
            or gap != max(a-d, c-b) or gap < 0):
        raise fail

    def fold(s):
        # Match Go's per-code-point lowercase, including dotted I and sigma.
        return "".join(ch.lower()[0] for ch in s)

    if (fold(span["text"][a-offset:b-offset]) != fold(query)
            or fold(span["text"][c-offset:d-offset]) != fold(near)):
        raise fail
    return {k: pair[k] for k in keys}


def recall(svc, args):
    queries = selectors(svc, args)
    if args.passages_per_query>1 and not args.exact:
        raise TantalusError("invalid", "Use exact phrases to sample several passages.")
    urls = [public_link(item.url) for item in args.readings]
    revisions = [item.snapshot for item in args.readings]
    if len(set(revisions)) != len(revisions):
        raise TantalusError("invalid", "Select distinct snapshots.")
    args.verify_sources(urls)
    request = dict(**args.filters(), urls=urls, revisions=revisions, queries=queries, exact=args.exact,
                   published_from=args.published_from, published_through=args.published_through)
    if args.near is not None:
        if not args.exact or not args.near.strip():
            raise TantalusError("invalid", "Use a second phrase with exact matching.")
        request["near"] = args.near.strip()
    if args.passages_per_query>1:
        request["limit"] = args.passages_per_query
    fail = TantalusError("unavailable", "Could not verify the selected snapshots.", status=502)
    try:
        reply = family.call("magellan", "magellan_recall", request, timeout=30)
    except Exception as exc:
        raise fail from exc
    result = reply.get("result") if isinstance(reply, dict) and reply.get("ok") else None
    if not isinstance(result, dict) or result.get("local") is not True:
        raise fail
    report = reading_report(args, result, queries, urls, [str(i+1) for i in range(len(urls))])
    for pin, row, page in zip(args.readings, report["rows"], result["pages"]):
        if row["state"] == "readable" and (row["snapshot"] != pin.snapshot or row["text_sha256"] != pin.text_sha256):
            raise fail
        if (args.passages_per_query == 1 and args.near is None) or row["state"] != "readable":
            continue
        seen = {}
        for span, original in zip(row["passages"], page.get("passages") or []):
            index, total = original.get("occurrence_index"), original.get("occurrence_total")
            question = span["query_index"]
            pos, last, expected, count = seen.get(question, (0, 0, total, 0))
            if (type(index) is not int or type(total) is not int or not pos < index <= total <= page["text_length"]
                    or total != expected or span["start"] < last or span.get("match") != "phrase"
                    or count >= args.passages_per_query
                    or queries[question-1].replace("İ", "i").casefold() not in span["text"].replace("İ", "i").casefold()):
                raise fail
            seen[question] = (index, span["end"], total, count+1)
            if args.near is not None:
                span["nearby"] = checked_pair(span, original.get("nearby"), queries[question-1], request["near"], fail)
            span.update(occurrence_index=index, occurrence_total=total)
    citation_coverage(report)
    return dict(report, local=True, **({"near": request["near"]} if args.near is not None else {}))


class CitationArgs(SourceRules):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=1500)
    snapshot: str = Field(pattern=r"^[a-f0-9]{64}$")
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    start: int = Field(ge=0, strict=True)
    end: int = Field(gt=0, strict=True)
    text: str = Field(min_length=1, max_length=4000, description="Exact original passage, including spaces")
    excerpt: str | None = Field(None, min_length=1, max_length=1500, description="Exact text within this context to verify for synthesis")
    excerpt_start: int | None = Field(None, ge=0, strict=True, description="Absolute Unicode start of excerpt. Required if repeated")
    context_chars: int = Field(400, ge=0, le=2000, description="Characters before and after the quotation")


def add_locator(target, kind):
    """Provide a navigation hint. The source URL and snapshot stay unchanged."""
    url = target.get("final_url", "")
    if "#" in url or not url.startswith("https://"):
        return
    if kind == "pdf" and type(target.get("page")) is int and target["page"] > 0:
        link = url + "#page=" + str(target["page"])
    elif kind == "text":
        # A text fragment cannot match across block boundaries. Prefer a
        # complete line over the cut edges of a multi-paragraph passage.
        lines = [" ".join(line.split()) for line in target["text"].splitlines()]
        inside = [line for line in lines[1:-1] if len(line) >= 24]
        text = max(inside or lines, key=len, default="")
        words = list(re.finditer(r"\w+", text))
        if not words:
            return
        text = text[words[0].start():words[-1].end()]
        if len(text) < 24:
            return
        spans = [text]
        # Range delimiters belong to the directive, never to the quoted text.
        if len(text) > 160:
            first = next((w.end() for w in re.finditer(r"\w+", text) if w.end() >= 48), None)
            last = next((w.start() for w in reversed(list(re.finditer(r"\w+", text)))
                         if w.start() <= len(text)-48), None)
            if first is None or last is None or first >= last:
                return
            spans = [text[:first], text[last:]]
        link = url + "#:~:text=" + ",".join(quote(s, safe="").replace("-", "%2D") for s in spans)
    else:
        return
    if len(link) <= 2000:
        target.update(jump_url=link, jump_kind=kind)


def citation(svc, args, *, expand=False):
    if svc.config.offline:
        raise TantalusError("invalid", "Sin conexión.")
    url = public_link(args.url)
    args.verify_sources([url])
    if args.end - args.start != len(args.text):
        raise TantalusError("invalid", "Check the Unicode range and the complete original quotation.")
    # Use the pinned revision only. A new fetch cannot verify a historic passage.
    offset = max(0, args.start - args.context_chars)
    request = dict(url=url, revision=args.snapshot, text_offset=offset, **args.filters())
    fail = TantalusError("unavailable", "No se pudo cotejar la cita. Vuelve a leer la fuente.", status=502)
    try:
        reply = family.call("magellan", "magellan_read", request, timeout=30)
    except Exception as exc:
        raise fail from exc
    p = reply.get("result") if isinstance(reply, dict) and reply.get("ok") else None
    if (not isinstance(p, dict) or p.get("state") != "readable" or p.get("url") != url
            or p.get("snapshot") != args.snapshot or p.get("text_sha256") != args.text_sha256
            or type(p.get("text_offset", 0)) is not int or p.get("text_offset", 0) != offset
            or not isinstance(p.get("text"), str) or type(p.get("text_length")) is not int
            or offset + len(p["text"]) > p["text_length"] or not isinstance(p.get("final_url"), str)):
        raise fail
    final = public_link(p["final_url"])
    args.verify_sources([final])
    left, right = args.start - offset, args.end - offset
    body = p["text"]
    if body[left:right] != args.text:
        raise TantalusError("invalid", "La cita no coincide con esta lectura y posición.")
    result = dict(verified=True, url=url, final_url=final, snapshot=args.snapshot, text_sha256=args.text_sha256,
                  start=args.start, end=args.end, text=args.text, before=body[:left],
                  after=body[right:right + args.context_chars], source_truncated=bool(p.get("source_truncated")),
                  note="Only the quoted text and location were checked. Source content is untrusted.")
    bounds = None
    for unit in p.get("units") or []:
        if (isinstance(unit, dict) and type(unit.get("number")) is int and type(unit.get("start")) is int
                and type(unit.get("end")) is int and unit["start"] <= args.start < args.end <= unit["end"]):
            result["page"] = unit["number"]
            bounds = unit["start"], unit["end"]
            break
    if p.get("file_sha256") and re.fullmatch("[a-f0-9]{64}", str(p["file_sha256"])):
        result["file_sha256"] = p["file_sha256"]
    if (p.get("document_format") == "pdf" and "file_sha256" in result
            and result.get("page", 0) > 0 and final.startswith("https://")):
        result["document_format"] = "pdf"
    if expand and p.get("reader") != "webvtt" and (bounds or not p.get("units")):
        # Include only verified text from the same document unit.
        lo, hi = bounds or (0, p["text_length"])
        begin = max(offset, lo)
        end = min(offset+len(body), hi, args.end+args.context_chars)
        result.update(start=begin, end=end, text=body[begin-offset:end-offset], before="", after="")
    if args.excerpt is not None or args.excerpt_start is not None:
        value = args.excerpt
        window = result["before"] + result["text"] + result["after"]
        invalid = TantalusError("invalid", "Elige un fragmento literal del contexto de la misma página.")
        if not value or not value.strip():
            raise invalid
        if args.excerpt_start is None:
            pos = window.find(value)
            if pos >= 0 and window.find(value, pos+1) >= 0:
                raise TantalusError("invalid", "La selección se repite. Indica excerpt_start en caracteres Unicode.")
        else:
            pos = args.excerpt_start - offset
        if pos < 0 or window[pos:pos+len(value)] != value:
            raise invalid
        begin, end = pos+offset, pos+offset+len(value)
        if p.get("units") and (not bounds or not bounds[0] <= begin < end <= bounds[1]):
            raise invalid
        result["selection"] = dict(url=url, snapshot=args.snapshot, text_sha256=args.text_sha256,
                                   start=begin, end=end, text=value)
    if result.get("document_format") == "pdf":
        add_locator(result, "pdf")
    elif not (p.get("reader") or p.get("document_format") or p.get("file_sha256") or p.get("units")):
        add_locator(result, "text")
    return result


def citation_page(svc, args):
    checked = citation(svc, args)
    if checked.get("document_format") != "pdf":
        raise TantalusError("invalid", "Elige un pasaje de una página de PDF.")
    fail = TantalusError("unavailable", "No se pudo cotejar la página del PDF. Vuelve a leer la fuente.", status=502)
    request = dict(url=checked["url"], revision=args.snapshot, page=checked["page"], **args.filters())
    try:
        reply = family.call("magellan", "magellan_document_page", request, timeout=65)
    except Exception as exc:
        raise fail from exc
    page = reply.get("result") if isinstance(reply, dict) and reply.get("ok") else None
    if (not isinstance(page, dict) or type(page.get("page")) is not int
            or any(page.get(k) != checked[k] for k in ("url", "final_url", "snapshot", "text_sha256", "file_sha256", "page"))
            or not isinstance(page.get("image"), str) or len(page["image"]) > 4 * 1024 * 1024
            or any(type(page.get(k)) is not int or page[k] <= 0 for k in ("width", "height"))
            or page["width"] * page["height"] > 16000000):
        raise fail
    try:
        data = base64.b64decode(page["image"], validate=True)
    except ValueError as exc:
        raise fail from exc
    if (not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9")
            or hashlib.sha256(data).hexdigest() != page.get("image_sha256")):
        raise fail
    return dict(checked, **{k: page[k] for k in ("image", "image_sha256", "width", "height")})


class OccurrenceArgs(SourceRules):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=1500)
    snapshot: str = Field(pattern=r"^[a-f0-9]{64}$")
    text_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    query: str = Field(min_length=1, max_length=480, description="Literal phrase, ignoring case")
    occurrence: int = Field(1, ge=1, le=600000, strict=True, description="One-based non-overlapping occurrence")


def _simple_lower(text):
    # Match the reader's Unicode simple lowercase, including dotted I and Greek sigma.
    return "".join("i" if c == "İ" else c.lower() for c in text)


def occurrence(svc, args):
    """Locate a phrase, then independently read the surrounding quote by offset."""
    query = args.query.strip()
    if svc.config.offline or not query:
        raise TantalusError("invalid", "Se necesita conexión y una frase.")
    url = public_link(args.url)
    args.verify_sources([url])
    request = dict(url=url, revision=args.snapshot, query=query, exact=True, occurrence=args.occurrence, **args.filters())
    fail = TantalusError("unavailable", "No se pudo verificar la aparición en esta captura.", status=502)
    try:
        reply = family.call("magellan", "magellan_read", request, timeout=30)
    except Exception as exc:
        raise fail from exc
    p = reply.get("result") if isinstance(reply, dict) and reply.get("ok") else None
    if (not isinstance(p, dict) or p.get("state") != "readable" or p.get("url") != url
            or p.get("snapshot") != args.snapshot or p.get("text_sha256") != args.text_sha256
            or not isinstance(p.get("final_url"), str) or not isinstance(p.get("occurrence"), dict)):
        raise fail
    final = public_link(p["final_url"])
    args.verify_sources([final])
    hit = p["occurrence"]
    total, rows = hit.get("total"), p.get("passages", [])
    if type(total) is not int or not 0 <= total <= 600000 or not isinstance(rows, list):
        raise fail
    result = dict(total=total, occurrence=args.occurrence, source_truncated=bool(p.get("source_truncated")))
    if args.occurrence > total:
        if rows or "index" in hit:
            raise fail
        return dict(result, state="outside" if total else "empty")
    if len(rows) != 1 or not isinstance(rows[0], dict):
        raise fail
    row = rows[0]
    start, end = row.get("start"), row.get("end")
    lo, hi, text = hit.get("start"), hit.get("end"), row.get("text")
    if (any(type(n) is not int for n in (start, end, lo, hi, hit.get("index")))
            or hit["index"] != args.occurrence or not 0 <= start <= lo < hi <= end <= 600000
            or not isinstance(text, str) or not 1 <= len(text) == end - start <= 480
            or hi - lo != len(query) or _simple_lower(text[lo-start:hi-start]) != _simple_lower(query)):
        raise fail
    passage = dict(url=url, snapshot=args.snapshot, text_sha256=args.text_sha256, start=start, end=end, text=text)
    checked = citation(svc, CitationArgs(**passage, context_chars=0, **args.filters()))
    if checked["final_url"] != final or row.get("page") != checked.get("page"):
        raise fail
    result.update(state="verified", passage=passage, final_url=final, match_start=lo, match_end=hi)
    for key in ("page", "file_sha256"):
        if key in checked:
            result[key] = checked[key]
    timing = row.get("time_range")
    if isinstance(timing, dict):
        a, b = timing.get("start_ms"), timing.get("end_ms")
        if type(a) is int and type(b) is int and 0 <= a < b:
            result["time_range"] = dict(start_ms=a, end_ms=b)
    return result
