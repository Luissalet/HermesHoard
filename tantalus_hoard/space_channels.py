"""On-demand discovery from selected Magellan channels for a single web space."""
from collections import Counter
import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import ConfigDict, Field

from . import spaces, space_sources, synthesis
from .compare import _fold
from .errors import TantalusError
from .hoard_link import family
from .space_sources import public_link
from .source_rules import SourceRules, normalize

Channel = Literal["web", "news", "papers", "code", "images", "videos"]


class IndexLocales(SourceRules):
    languages: list[str] | None = Field(None, min_length=1, max_length=3,
        description="Web index locales instead of language, up to three. Videos use the first.")


class ScanArgs(IndexLocales, spaces.SpaceArgs):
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
    # A provider route describes the index queried, not the document language.
    if args.languages:
        locales = []
        if isinstance(routes, list):
            for route in routes[:12]:
                keys = text(route.get("route"), 120).split("/") if isinstance(route, dict) else []
                if len(keys) < 2 or keys[0] not in channels or keys[0] not in ("web","videos"):
                    continue
                if keys[1] in (args.languages if keys[0]=="web" else args.languages[:1]) and keys[1] not in locales:
                    locales.append(keys[1])
        if not routes and len(args.languages)==1 and len(channels)==1 and channels[0] in ("web","videos"):
            locales = list(args.languages)
        if locales:
            data["index_locales"] = locales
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
        if args.page != 1 or args.language or args.languages or args.filters():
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


def channel_options(args):
    channels = set(args.channels)
    if not channels or len(channels) != len(args.channels):
        raise TantalusError("invalid", "Choose distinct channels for a web search.")
    if args.page > 1 and channels - {"web", "images", "videos"}:
        raise TantalusError("invalid", "Page through web, images and videos only.")
    request = dict(**args.filters(), channels=args.channels, page=args.page)
    if args.language and args.languages:
        raise TantalusError("invalid", "Use language or languages, not both.")
    locales = args.languages or ([args.language] if args.language else [])
    if locales:
        if (not channels.intersection({"web","videos"}) or len(set(locales)) != len(locales)
                or any(not re.fullmatch(r"all|[a-z]{2}(-[A-Z]{2})?", code) for code in locales)):
            raise TantalusError("invalid", "Choose distinct index locales like es-ES or en for web or videos.")
        if len(locales)>1 and "web" not in channels:
            raise TantalusError("invalid", "Multiple index locales require web.")
        if len(locales)*len(args.include_domains)>6:
            raise TantalusError("invalid", "Choose at most six combinations of domain and index locale.")
        request["languages"] = locales
    return request


def request_hits(args, query, limit, *, fresh=False, days=None):
    request = dict(channel_options(args), query=query, limit=limit, fresh=fresh)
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


class ResearchPlanArgs(SourceRules):
    suggest_parts: bool = Field(False, strict=True, description="Suggest up to four facts to verify in the initial question")
    suggest_sources: bool = Field(False, strict=True, description="Suggest web index locales and preferred domains for initial research")
    passages: list[synthesis.Excerpt] | None = Field(None, min_length=1, max_length=12,
        description="Original pinned excerpts for a follow-up, up to 8000 characters total")
    previous_queries: list[str] | None = Field(None, min_length=1, max_length=3)
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=2, max_length=600, description="Question for the family model. No browsing.")


def _suggestions(raw):
    suggestions, seen = [], set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, str):
            continue
        value = " ".join(item.split())
        key = value.casefold()
        if (not value or len(value) > 180 or key in seen or "://" in key or "site:" in key or key.startswith("!")):
            continue
        seen.add(key)
        suggestions.append(value)
        if len(suggestions) == 3:
            break
    return suggestions


def continue_research(svc, args, question, fail):
    previous = args.previous_queries or []
    if (any(not q.strip() or len(q)>180 or len(q.encode("utf-8"))>500 for q in previous)
            or sum(len(p.text) for p in args.passages)>8000):
        raise TantalusError("invalid", "Revisa las búsquedas anteriores y el límite de 8000 caracteres.")
    pins = []
    for item in args.passages:
        if item.end-item.start != len(item.text) or not item.text.strip():
            raise TantalusError("invalid", "Revisa las posiciones de los pasajes.")
        args.verify_sources([public_link(item.url)])
        pins.append(item.model_dump(exclude={"text"}))
    request = dict(query=question, pinned=pins, queries=previous, **args.filters())
    try:
        reply = family.call("magellan", "magellan_plan", request, timeout=110)
    except Exception as exc:
        raise fail from exc
    payload = reply.get("result") if isinstance(reply,dict) and reply.get("ok") else None
    if not isinstance(payload,dict) or not isinstance(payload.get("leads"),list):
        raise fail
    leads = []
    plan = payload.get("plan") or {}
    if not isinstance(plan,dict):
        raise fail
    queries = _suggestions(plan.get("queries"))
    known = {" ".join(q.casefold().split()) for q in previous}
    for item in payload["leads"][:3]:
        if not isinstance(item,dict) or item.get("query") not in queries:
            continue
        query = item["query"]
        if query.casefold() in known or any(c in query for c in "@:/\\"):
            continue
        proof = item.get("evidence")
        if not isinstance(proof,dict):
            continue
        index = proof.get("source")
        if type(index) is not int or not 0<=index<len(pins):
            continue
        pin = pins[index]
        a,b = proof.get("start"), proof.get("end")
        if (type(a) is not int or type(b) is not int or not pin["start"]<=a<b<=pin["end"]
                or any(pin[k]!=proof.get(k) for k in ("url","snapshot","text_sha256"))
                or args.passages[index].text[a-pin["start"]:b-pin["start"]]!=proof.get("text")):
            continue
        matched = space_sources.citation(svc,space_sources.CitationArgs(
            **dict(pin,start=a,end=b), text=proof["text"], context_chars=0, **args.filters()))
        lead = dict(query=query, reason=text(item.get("reason"),350), passage_index=index+1,
                    citation={k:matched[k] for k in ("url","snapshot","text_sha256","start","end","text","page") if k in matched})
        phrase = item.get("phrase")
        if phrase in _suggestions(plan.get("passage_queries")):
            lead["phrase"] = phrase
        leads.append(lead)
        known.add(query.casefold())
    return dict(question=question, queries=[item["query"] for item in leads], leads=leads,
                passage_queries=_suggestions([item.get("phrase") for item in leads]),
                model=text(payload.get("model"),100), discarded=len(payload["leads"])-len(leads),
                note="Review public queries before searching. Keep the same filters. Only literal support was checked.")


def preferred_sites(args, values, *, suggestions=False):
    selected = []
    for value in values if isinstance(values, list) else []:
        try:
            if not isinstance(value, str):
                raise ValueError
            site = normalize(value)
            if site.startswith("www.") or not args.accepts("https://"+site+"/"):
                raise ValueError
        except ValueError:
            if suggestions:
                continue
            raise TantalusError("invalid", "Elige dominios públicos dentro de los filtros de fuentes.") from None
        if suggestions and any(site.endswith("." + d) or d.endswith("." + site) for d in selected):
            continue
        if site not in selected:
            selected.append(site)
        if len(selected) == 2:
            break
    return selected


def _proposed_parts(raw):
    # Reject the entire breakdown if any part is missing or unusable.
    if not isinstance(raw, list) or not 1 <= len(raw) <= 4 or any(not isinstance(v,str) for v in raw):
        return []
    try:
        labels = synthesis.part_labels(raw)
    except TantalusError:
        return []
    if any("://" in v or "site:" in v.casefold() or v.startswith("!") for v in labels):
        return []
    return labels


def research_plan(svc, args):
    question = args.question.strip()
    if svc.config.offline or len(question) < 2:
        raise TantalusError("invalid", "Se necesita conexión y una pregunta.")
    fail = TantalusError("unavailable", "No se pudo preparar la propuesta. Puedes escribir las consultas.", status=502)
    if args.passages:
        if args.suggest_parts:
            raise TantalusError("invalid", "Propón apartados al preparar la pregunta inicial.")
        return continue_research(svc, args, question, fail)
    if args.previous_queries:
        raise TantalusError("invalid", "Selecciona citas para continuar desde búsquedas anteriores.")
    try:
        request = {"query": question}
        if args.suggest_parts:
            request["suggest_parts"] = True
        reply = family.call("magellan", "magellan_plan", request, timeout=110)
    except Exception as exc:
        raise fail from exc
    result = reply.get("result") if isinstance(reply, dict) and reply.get("ok") else None
    plan = result.get("plan") if isinstance(result, dict) else None
    if not isinstance(plan, dict) or not (queries := _suggestions(plan.get("queries"))):
        raise fail
    hints = {}
    if args.suggest_parts:
        hints["answer_parts"] = _proposed_parts(plan.get("answer_parts"))
    if args.suggest_sources:
        languages = plan.get("languages")
        if isinstance(languages, list):
            usable = [v for v in languages if isinstance(v,str) and re.fullmatch(r"all|[a-z]{2}(-[A-Z]{2})?",v)]
            hints["languages"] = list(dict.fromkeys(usable))[:min(3,6//max(1,len(args.include_domains or [])))]
        hints["preferred_domains"] = preferred_sites(args,plan.get("prefer"),suggestions=True)
    return dict(question=question, queries=queries, passage_queries=_suggestions(plan.get("passage_queries")), **hints,
                model=text(result.get("model"), 100), note="Review suggestions before public search. No sources checked.")


class ResearchArgs(space_sources.Selectors, IndexLocales):
    answer_parts: list[str] | None = Field(None, min_length=1, max_length=4,
        description="Optional distinct facts to address in answer_question, each up to 140 characters.")
    answer_question: str | None = Field(None, min_length=2, max_length=600,
        description="After reading, request a numbered synthesis from the family model. Not a public query.")
    preferred_reads: Literal[2, 3] | None = Field(None,
        description="Prioritize up to this many indexed pages in total across the preferred web domains")
    preferred_domains: list[str] | None = Field(None, min_length=1, max_length=2,
        description="Web publishers to prioritize within existing domain restrictions")
    seed_urls: list[str] | None = Field(None, min_length=1, max_length=5,
        description="Known public HTTPS references to read before discovered results, within limit")
    passage_queries: list[str] | None = Field(None, min_length=1, max_length=3,
        description="Optional distinct phrases to locate in the readings, separate from public searches")
    prefer_open_pdf: bool = Field(False, description="Prioritize indexed open papers with an opening title check")
    channels: list[Channel] = Field(default_factory=lambda: ["web"], min_length=1, max_length=6)
    language: str = Field("", max_length=5)
    page: int = Field(1, ge=1, le=10)
    limit: int = Field(4, ge=1, le=5, description="Maximum returned sources")
    read_budget: int = Field(8, ge=1, le=12, description="Maximum candidates to read, at least limit")
    fresh: bool = False


def research(svc, args):
    if args.answer_parts:
        synthesis.part_labels(args.answer_parts)
        if args.answer_question is None:
            raise TantalusError("invalid", "Indica la pregunta junto con los apartados.")
    if args.answer_question is not None and len(args.answer_question.strip()) < 2:
        raise TantalusError("invalid", "Indica la pregunta para la síntesis.")
    queries = space_sources.selectors(svc, args)
    if args.read_budget < args.limit or len(set(queries)) != len(queries):
        raise TantalusError("invalid", "Use distinct questions and a read budget at least as large as the result limit.")
    request = channel_options(args)
    if args.preferred_domains:
        if "web" not in args.channels:
            raise TantalusError("invalid", "Para priorizar dominios selecciona el canal web.")
        request["prefer"] = preferred_sites(args, args.preferred_domains)
    request.update(queries=queries, limit=args.limit, read_budget=args.read_budget, cover_queries=True,
                   fresh=args.fresh, context_chars=4000, exact=args.exact, resolve_doi=args.resolve_doi,
                   published_from=args.published_from, published_through=args.published_through)
    seeds = []
    if args.seed_urls is not None:
        seeds = [public_link(u) for u in args.seed_urls]
        if (len(seeds) > args.limit or any(len(u) > 1500 for u in seeds)
                or len({u.split("#", 1)[0] for u in seeds}) != len(seeds)):
            raise TantalusError("invalid", "Use distinct short public references within the result limit.")
        args.verify_sources(seeds)
        request["seed_urls"] = seeds
    if args.preferred_reads is not None:
        sites = request.get("prefer") or []
        if not sites or len(seeds) + args.preferred_reads >= args.limit:
            raise TantalusError("invalid", "Indica dominios preferentes y deja espacio para otra fuente tras las referencias.")
        if len(sites) == 2 and any(a.endswith("." + b) for a,b in (sites, sites[::-1])):
            raise TantalusError("invalid", "Selecciona dominios preferentes que no se solapen.")
        request["preferred_reads"] = args.preferred_reads
    phrases = queries
    if args.passage_queries is not None:
        phrases = space_sources.selectors(svc, args.model_copy(update={"queries": args.passage_queries}))
        if len({" ".join(q.casefold().split()) for q in phrases}) != len(phrases):
            raise TantalusError("invalid", "Use distinct passage queries.")
        request["passage_queries"] = phrases
    if args.prefer_open_pdf:
        if "papers" not in args.channels:
            raise TantalusError("invalid", "Selecciona Estudios para priorizar documentos abiertos.")
        request["prefer_open_pdf"] = True
    result = space_sources.fetch_research(request, timeout=115)
    fail = TantalusError("unavailable", "Could not verify the research selection.", status=502)
    selection, hits, pages = result.get("selection"), result.get("hits"), result.get("pages")
    if (not isinstance(selection, dict) or not isinstance(hits, list) or not isinstance(pages, list)
            or len(hits) != len(pages) or len(hits) > args.limit or result.get("queries") != phrases
            or result.get("search_queries") != (queries if args.passage_queries is not None else None)):
        raise fail
    attempts = selection.get("attempts")
    reason = selection.get("stop_reason")
    if (not isinstance(attempts, list) or not len(hits) <= len(attempts) <= args.read_budget
            or reason not in ("target", "exhausted", "budget", "cancelled")):
        raise fail
    ranks = {}
    if len(attempts) < len(seeds):
        raise fail
    prioritized = 0
    for pos, attempt in enumerate(attempts):
        if not isinstance(attempt, dict):
            raise fail
        if pos < len(seeds):
            if (type(attempt.get("seed_index")) is not int or attempt["seed_index"] != pos + 1
                    or attempt.get("url") != seeds[pos] or not isinstance(attempt.get("state"), str)
                    or not attempt["state"]):
                raise fail
        elif "seed_index" in attempt or (seeds and attempt.get("url") in seeds):
            raise fail
        if "preferred_pick" in attempt:
            pick = attempt["preferred_pick"]
            address = attempt.get("url")
            if (not args.preferred_reads or type(pick) is not int or pick != prioritized + 1
                    or pick > args.preferred_reads or pos != len(seeds) + prioritized
                    or not isinstance(address, str)):
                raise fail
            try:
                parts = urlsplit(address)
                host = (parts.hostname or "").lower().rstrip(".")
                if (parts.scheme not in ("http", "https") or parts.username is not None
                        or not any(host == d or host.endswith("." + d) for d in request["prefer"])
                        or not args.accepts("https://" + host + "/")):
                    raise fail
            except ValueError:
                raise fail
            prioritized += 1
        rank = attempt.get("selected_rank")
        if rank is not None:
            if type(rank) is not int or rank in ranks or not 1 <= rank <= len(hits):
                raise fail
            ranks[rank] = attempt
    # Keep original ranks when an HTTP-only or otherwise ineligible source is skipped.
    urls, keys, selected, origins = [], [], [], []
    for rank, (hit, page) in enumerate(zip(hits, pages), 1):
        trace = ranks.get(rank)
        if (not isinstance(hit, dict) or not isinstance(page, dict) or not trace
                or not isinstance(hit.get("url"), str) or hit["url"] != page.get("url")
                or hit["url"] != trace.get("url") or page.get("state") != trace.get("state")):
            raise fail
        if (hit.get("preferred_pick") != trace.get("preferred_pick") or
                "preferred_pick" in hit and type(hit["preferred_pick"]) is not int):
            raise fail
        seed = trace.get("seed_index")
        if (seed and (type(hit.get("seed_index")) is not int or hit["seed_index"] != seed
                      or hit.get("engine") != "direct" or hit.get("open_pdf") is not None)
                or not seed and "seed_index" in hit):
            raise fail
        try:
            url = public_link(hit["url"])
            if page.get("state") == "readable":
                public_link(page.get("final_url") or "")
        except TantalusError:
            continue
        if not args.accepts(url) or len(url) > 1500:
            continue
        urls.append(url)
        keys.append(str(rank))
        selected.append(page)
        origin = None if seed else provenance(hit, args)
        if args.prefer_open_pdf and isinstance(hit.get("open_pdf"), dict):
            if page.get("state") == "readable" and (not hit.get("title") or page.get("matched_paper_title") != hit["title"]):
                raise fail
            if origin:
                origin["open_pdf"] = {k: text(hit["open_pdf"].get(k), 80) for k in ("index", "version", "license")}
        origins.append(origin)
    report = space_sources.reading_report(args, dict(result, pages=selected), phrases, urls, keys)
    if args.passage_queries is not None:
        report["search_queries"] = queries
    if args.preferred_domains:
        report["preferred_domains"] = request["prefer"]
        for row, page in zip(report["rows"],selected):
            if row["state"]!="readable":
                continue
            final = page.get("final_url")
            if final:
                host = urlsplit(final).hostname.lower().rstrip(".")
                for site in request["prefer"]:
                    if host == site or host.endswith("."+site):
                        row["preferred_domain"] = site
                        break
    space_sources.citation_coverage(report, discovery=True)
    for row, origin in zip(report["rows"], origins):
        if origin and row["state"] != "outside_domains":
            row["discovery"] = origin
    if args.preferred_reads:
        retained = 0
        for row in report["rows"]:
            pick = ranks[int(row["key"])].get("preferred_pick")
            if pick:
                row["preferred_pick"] = pick
                retained += 1
        report["priority"] = dict(requested=args.preferred_reads, attempted=prioritized, retained=retained)
    if seeds:
        report["references"] = []
        rows = {row["key"]: row for row in report["rows"]}
        for pos, url in enumerate(seeds):
            attempt = attempts[pos]
            row = rows.get(str(attempt.get("selected_rank")))
            entry = dict(seed_index=pos+1, url=url, state=text(attempt["state"], 64))
            if row is not None:
                row["seed_index"] = pos+1
                entry.update(key=row["key"], state=row["state"])
            report["references"].append(entry)
    errors = result.get("errors") or {}
    if not isinstance(errors, dict):
        raise fail
    if args.answer_question is not None:
        answer_readings(svc, args, report)
        if args.answer_parts and "pending_parts" not in report["answer"]:
            report["answer"]["pending_parts"] = synthesis.part_labels(args.answer_parts)
    return dict(report, attempted=len(attempts), stop_reason=reason, provider_issues=len(errors),
                skipped=len(hits) - len(selected))


def answer_readings(svc, args, report):
    """Use only the returned readings. The question stays out of discovery."""
    selected = []
    order = []
    # Give each reading a turn before taking a second quote from one source.
    rows = report["rows"]
    for column in range(max((len(row["passages"]) for row in rows), default=0)):
        for row in rows:
            if len(selected) == 8 or column >= len(row["passages"]):
                continue
            span = row["passages"][column]
            if not span["text"].strip() or len(span["text"]) > 480:
                continue
            if any(item.snapshot == row["snapshot"] and item.start == span["start"]
                   and item.end == span["end"] for item in selected):
                continue
            selected.append(synthesis.Excerpt(url=row["url"], snapshot=row["snapshot"],
                text_sha256=row["text_sha256"], start=span["start"], end=span["end"], text=span["text"]))
            order.append(dict(key=row["key"], start=span["start"], end=span["end"]))
    report["answer_selection"] = order
    if not selected:
        report["answer"] = dict(status="no_passages")
        return
    try:
        request = synthesis.SynthesisArgs(question=args.answer_question, numbered=True,
                                         passages=selected, answer_parts=args.answer_parts, **args.filters())
        report["answer"] = synthesis.synthesize(svc, request, nearby=240)
    except TantalusError as exc:
        report["answer"] = dict(status="pending", code=exc.code)
        if exc.code == "rate_limited" and "retry_after_s" in exc.details:
            report["answer"]["retry_after_s"] = exc.details["retry_after_s"]
    except Exception:
        # Keep the original reading report on a model transport failure.
        report["answer"] = dict(status="pending", code="unavailable")
