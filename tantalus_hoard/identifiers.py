"""Show what public product pages call a supplied identifier, separately from offers."""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from . import product_query
from .compare import _fold
from .errors import TantalusError
from .space_sources import public_link
from .store import host_of


def literal(code, text):
    return isinstance(text, str) and re.search(r"(?<![0-9])" + code + r"(?![0-9])", text) is not None


def candidates(hits, codes):
    # A query parameter or an index snippet alone is not a product path.
    by_code = {c: [] for c in codes}
    for hit in hits:
        url = hit.get("url") if isinstance(hit, dict) else None
        if not isinstance(url, str) or len(url) > 800:
            continue
        try:
            link = public_link(url.split("#", 1)[0])
        except TantalusError:
            continue
        path = unquote(urlsplit(link).path)
        for code in codes:
            if literal(code, path) and link not in by_code[code]:
                by_code[code].append(link)
    # Share the read budget across identifiers, favouring different hosts.
    selected, hosts = {}, set()
    for _ in range(6):
        for code in codes:
            for url in by_code[code]:
                host = host_of(url).removeprefix("www.")
                if (code, host) not in hosts and url not in selected and len(selected) < 6:
                    selected[url] = code
                    hosts.add((code, host))
                    break
    return selected


def occurrence(code, index, url, p):
    if (not isinstance(p, dict) or p.get("state") != "readable" or p.get("url") != url
            or p.get("final_url") != url or type(p.get("text_length")) is not int
            or not isinstance(p.get("title"), str) or not p["title"].strip()
            or not isinstance(p.get("passages"), list)):
        return None
    for name in ("snapshot", "text_sha256"):
        if not isinstance(p.get(name), str) or not re.fullmatch("[a-f0-9]{64}", p[name]):
            return None
    for block in p["passages"]:
        if (not isinstance(block, dict) or block.get("match") != "phrase"
                or type(block.get("query_index")) is not int or block["query_index"] != index):
            continue
        text = block.get("text")
        start, end = block.get("start"), block.get("end")
        if (not literal(code, text) or type(start) is not int or type(end) is not int
                or not 0 <= start < end <= p["text_length"] or end - start != len(text)):
            continue
        found = re.search(r"(?<![0-9])"+code+r"(?![0-9])",text)
        # The excerpt may clip a longer number. Require both boundaries.
        if (found.start() == 0 and start or found.end() == len(text) and end != p["text_length"]):
            continue
        return dict(url=url, title=" ".join(p["title"].split())[:220],
                    start=start+found.start(), end=start+found.end(), snapshot=p["snapshot"],
                    text_sha256=p["text_sha256"], partial=bool(p.get("source_truncated")))
    return None


def check(search, hits, codes, book, book_title, names, format_pattern=None):
    if not codes:
        return []
    chosen = candidates(hits, codes)
    urls = list(chosen)
    result = {}
    if urls:
        try:
            result = search("research", dict(urls=urls, queries=codes, exact=True, tier="http", context_chars=3600))
        except Exception:
            # Identifier enrichment is optional. Preserve completed price checks.
            result = {}
    pages = result.get("pages") if isinstance(result, dict) else None
    complete = (isinstance(pages, list) and len(pages)==len(urls) and result.get("queries")==codes)
    checks = []
    for index, code in enumerate(codes, 1):
        sources = []
        attempted = sum(value == code for value in chosen.values())
        if complete:
            for url, p in zip(urls,pages):
                if chosen[url] != code:
                    continue
                row = occurrence(code,index,url,p)
                if not row:
                    continue
                if code == book:
                    terms = set(_fold(book_title).split())
                    matched = terms <= set(_fold(row["title"]).split()) if terms else None
                else:
                    # Discovery can omit options. Here every requested term matters.
                    title = product_query.canonical(row["title"])
                    words = set(title.split())
                    matched = (format_pattern is None or bool(format_pattern.search(title))) and any(
                        set(product_query.canonical(name).split()) <= words for name in names
                    )
                row["title_terms_present"] = matched
                sources.append(row)
        labels = {s["title_terms_present"] for s in sources}
        state = ("unconfirmed" if not sources else "code_seen" if labels == {None} else
                 "mixed_titles" if len(labels)>1 else "terms_present" if True in labels else "terms_missing")
        checks.append(dict(code=code, kind="ISBN" if code==book else "GTIN", state=state,
                           attempted=attempted, matched_pages=len(sources), sources=sources[:3]))
    return checks
