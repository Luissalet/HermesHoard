import pytest

from legacy_tests.tantalus_hoard.conftest import no_family_hub, tool
from legacy_tests.tantalus_hoard.test_radar import radar_svc
from tantalus_hoard import space_channels, space_sources
from tantalus_hoard.errors import TantalusError
from tantalus_hoard.model import SearchHit


def test_instant_and_legacy(radar_svc, monkeypatch):
    svc = radar_svc
    before = tool(svc, "search_spaces")
    calls = []

    def search(app, name, request, timeout):
        assert (app, name) == ("magellan", "magellan_search")
        calls.append(request)
        return dict(ok=True, result=dict(hits=[
            dict(title="Python video", url="https://video.example/watch", routes=[dict(route="videos/en")],
                 engine="index", video=dict(provider="Vimeo", author="Author",
                                            duration_seconds=42, metadata_status="oembed")),
            dict(title="Python book", url="https://paper.example/book", routes=[dict(route="papers")],
                 authors=["Author"], doi="10.1234/5678"),
            dict(title="Python", url="https://site.example/path?api_key=no", routes=[dict(route="papers")]),
            dict(title="Python", url="https://127.0.0.1/x", routes=[dict(route="papers")])],
            errors={"provider":"timeout"}))
    monkeypatch.setattr(space_channels.family, "call", search)
    out = tool(svc, "web_search", channels=["videos","papers"], query=" Python ", language="en",
               limit=5, freshness_days=30, fresh=True)
    assert calls == [dict(query="Python",channels=["videos","papers"],languages=["en"],
                          limit=5, freshness_days=30, page=1, fresh=True)]
    assert out["via"] == "magellan" and out["skipped"] == 2 and out["errors"]["provider"] == "timeout"
    clip, paper = out["hits"]
    assert clip["discovery"]["duration_seconds"] == 42 and paper["discovery"]["authors"] == ["Author"]
    assert tool(svc, "search_spaces") == before

    def legacy(q, limit, *, freshness_days, engines):
        assert q == "Python" and limit == 10 and engines == ["gnews","bingnews"]
        return [SearchHit("https://news.example/1", "Article")], {}
    monkeypatch.setattr(svc.websearch,"search",legacy)
    assert tool(svc,"web_search",query="Python",news=True)["hits"][0]["title"] == "Article"
    assert len(calls) == 1


@pytest.mark.parametrize("opts", [
    {"channels":["news"],"news":True}, {"page":2}, {"fresh":True}, {"channels":["code"],"language":"es"},
    {"channels":["news","news"]}, {"channels":["images","papers"],"page":3}
])
def test_bad_options(radar_svc,monkeypatch,opts):
    monkeypatch.setattr(space_channels.family,"call",lambda *a,**kw:pytest.fail("unexpected call"))
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_search",query="Python",**opts)


def captions(request):
    return dict(ok=True,result=dict(queries=request["queries"],pages=[
        dict(url=u,state="readable",text_length=4,title="WebVTT",reader="webvtt",caption_sha256="b"*64,
             snapshot="a"*64,text_sha256="c"*64,passages=[dict(text="luz🌞",query_index=1,start=0,end=4,
             time_range=dict(start_ms=200,end_ms=2300,other="ignore"))])
        for u in request["urls"]]))


def test_direct(radar_svc,monkeypatch):
    before = tool(radar_svc,"search_spaces")
    urls = ["https://a.example/one.vtt","https://b.example/two.vtt"]
    def read(app,name,request,timeout):
        assert (app,name) == ("magellan","magellan_research")
        assert request == dict(urls=urls, queries=["luz"],exact=True, context_chars=4000,
                               published_from="",published_through="",fresh=True)
        return captions(request)
    monkeypatch.setattr(space_sources.family,"call",read)
    data = tool(radar_svc,"web_evidence",urls=urls,queries=["luz"],exact=True)
    assert data["read_count"] == 2 and [row["url"] for row in data["rows"]] == urls
    assert data["rows"][0]["passages"][0]["time_range"] == dict(start_ms=200,end_ms=2300)
    assert data["rows"][1]["caption_sha256"] == "b"*64
    assert tool(radar_svc,"search_spaces") == before


@pytest.mark.parametrize("urls", [
    ["https://localhost/x"], ["https://site.example/a?session=secret"],
    ["https://site.example/a","https://site.example/a#clip"], ["https://user@site.example/"],
])
def test_direct_refused(radar_svc,monkeypatch,urls):
    monkeypatch.setattr(space_sources.family,"call",lambda *a,**kw: pytest.fail("unexpected fetch"))
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_evidence",urls=urls,queries=["luz"])


@pytest.mark.parametrize("change", ["signature","time","missing","invalid","title","reader"])
def test_direct_validation(radar_svc,monkeypatch,change):
    def fetch(app,name,request,timeout):
        v = captions(request)
        p = v["result"]["pages"][0]
        if change == "signature":
            p["caption_sha256"] = ""
        elif change == "time":
            p["passages"][0]["time_range"]["end_ms"] = 20
        elif change == "missing":
            p["passages"][0].pop("time_range")
        elif change == "invalid":
            p["passages"] = [42]
        elif change == "title":
            p["title"] = {"x": 1}
        elif change == "reader":
            p["reader"] = "html"
        return v
    monkeypatch.setattr(space_sources.family,"call",fetch)
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_evidence",urls=["https://a.example/one.vtt"],queries=["luz"])


@pytest.mark.parametrize("bad", [[], None, ["."], ["https://a.org"], ["*.a.org"], ["localhost"],
    ["127.0.0.1"], ["example.org/x"], ["a.local"], ["WWW.www.paper.example"], ["foo.bar"]*7])
def test_bad_allow_list(bad):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        space_channels.SourceRules(include_domains=bad)


def test_scoped_search(radar_svc, monkeypatch):
    filters=dict(include_domains=["www.Python.ORG."], exclude_domains=["docs.python.org"])
    def search(app, name, request, timeout):
        assert request["include_domains"]==["python.org"] and request["exclude_domains"]==["docs.python.org"]
        return dict(ok=True,result=dict(hits=[dict(title="Python",url="https://"+host+"/docs") for host in
            ["python.org","learn.python.org","docs.python.org","fr.docs.python.org","nopython.org","python.org.example"]]))
    monkeypatch.setattr(space_channels.family,"call",search)
    out=tool(radar_svc,"web_search",query="Python",channels=["web"],**filters)
    assert [r["url"] for r in out["hits"]]==["https://python.org/docs","https://learn.python.org/docs"]
    assert out["skipped"]==4
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_search",query="Python",**filters)


@pytest.mark.parametrize("final",["https://paper.example/x","https://private.paper.example/x",
    "https://paper.example.net/","",None,"https://outside.org@paper.example/"])
def test_scoped_evidence_redirects(radar_svc, monkeypatch, final):
    url="https://public.paper.example/ref"
    def research(app,name,request,timeout):
        assert request["include_domains"]==["paper.example"] and request["urls"]==[url]
        out=captions(request)
        out["result"]["pages"][0]["final_url"]=final
        return out
    monkeypatch.setattr(space_sources.family,"call",research)
    args=dict(queries=["luz"],include_domains=["paper.example"],exclude_domains=["private.paper.example"])
    out=tool(radar_svc,"web_evidence",urls=[url],**args)
    if final=="https://paper.example/x":
        assert out["read_count"]==1 and out["rows"][0]["title"]=="WebVTT"
    else:
        row=out["rows"][0]
        assert row["state"]=="outside_domains" and not row["passages"] and not row["title"] and "snapshot" not in row
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_evidence",urls=["https://private.paper.example/x"],**args)


def test_omitted_allow_list_round_trip():
    rules = space_channels.SourceRules(exclude_domains=["www.Bad.example."])
    forwarded = rules.model_dump(mode="json")
    assert forwarded == {"exclude_domains": ["bad.example"]}
    assert space_channels.SourceRules(**forwarded).filters() == forwarded


def research_reply(request):
    urls = ["https://paper.example/a", "https://paper.example/b"]
    result = captions(dict(request, urls=urls))["result"]
    result["selection"] = dict(stop_reason="budget", attempts=[dict(state="blocked")])
    result["hits"] = [dict(url=u) for u in urls]
    for i, page in enumerate(result["pages"], 1):
        page["final_url"] = page["url"]
        result["selection"]["attempts"].append(dict(url=page["url"], state="readable", selected_rank=i))
    result["pages"][0]["passages"][0]["match"] = "partial"
    result["pages"][1]["passages"][0]["match"] = "phrase"
    result["context"] = dict(omitted=1)
    return dict(ok=True, result=result)


def test_web_research(radar_svc, monkeypatch):
    def fetch(app, name, request, timeout):
        assert name == "magellan_research" and request["cover_queries"]
        assert request["queries"] == ["luz", "sol"] and "urls" not in request
        assert request["channels"] == ["web"] and request["languages"] == ["es"]
        assert request["include_domains"] == ["paper.example"]
        assert request["limit"] == 2 and request["read_budget"] == 3
        return research_reply(request)
    monkeypatch.setattr(space_sources.family, "call", fetch)
    report = tool(radar_svc, "web_research", queries=["luz", "sol"], language="es",
                  limit=2, read_budget=3, include_domains=["paper.example"])
    assert report["attempted"] == 3 and report["read_count"] == 2
    assert report["citation_ranks"] == [[2], []] and report["missing_indices"] == [2]
    assert report["omitted"] == 1 and report["rows"][1]["discovery"]["channels"] == ["web"]


@pytest.mark.parametrize("change", ["rank", "page", "trace", "questions", "state", "count"])
def test_invalid_research_selection(radar_svc, monkeypatch, change):
    def fetch(app, name, request, timeout):
        reply = research_reply(request)
        result = reply["result"]
        attempts = result["selection"]["attempts"]
        if change == "rank":
            attempts[1]["selected_rank"] = 2
        if change == "page":
            result["pages"][0]["url"] = "https://other.example/x"
        if change == "trace":
            del result["selection"]
        if change == "questions":
            result["queries"] = ["other"]
        if change == "state":
            attempts[-1]["state"] = "blocked"
        if change == "count":
            attempts.extend([{}] * 10)
        return reply
    monkeypatch.setattr(space_sources.family, "call", fetch)
    with pytest.raises(TantalusError):
        tool(radar_svc, "web_research", queries=["luz"])


def test_research_doi_and_exclusions(radar_svc, monkeypatch):
    url = "https://doi.org/10.1234/AB"
    def fetch(app, name, request, timeout):
        reply = captions(request)
        reply["result"]["pages"][0].update(resolved_doi="10.1234/ab", final_url="https://paper.example/x")
        return reply
    monkeypatch.setattr(space_sources.family, "call", fetch)
    opts = dict(queries=["luz"], urls=[url])
    report = tool(radar_svc, "web_evidence", **opts, resolve_doi=True)
    assert report["rows"][0]["resolved_doi"] == "10.1234/ab"
    with pytest.raises(TantalusError):
        tool(radar_svc, "web_evidence", **opts)
    with pytest.raises(TantalusError):
        tool(radar_svc, "web_evidence", urls=[url+"z"], queries=["luz"], resolve_doi=True)
    report = tool(radar_svc, "web_evidence", **opts, resolve_doi=True, exclude_domains=["paper.example"])
    assert report["read_count"] == 0 and "resolved_doi" not in report["rows"][0]


def test_web_citation_unicode_context(radar_svc, monkeypatch):
    url = "https://paper.example/reports"
    def fetch(app, name, request, timeout):
        assert (app, name) == ("magellan", "magellan_read")
        assert request == dict(url=url, revision="a"*64, text_offset=50000, include_domains=["paper.example"])
        return dict(ok=True, result=dict(url=url, final_url=url, state="readable", text="🟠 ABñ 🌎 ☂🦉.",
                    text_offset=50000, text_length=51000, text_sha256="b"*64, snapshot="a"*64,
                    units=[dict(number=5, start=49800, end=50700)], file_sha256="c"*64))
    monkeypatch.setattr(space_sources.family, "call", fetch)
    args = dict(url=url, snapshot="a"*64, text_sha256="b"*64, start=50002, end=50007,
                text="ABñ 🌎", context_chars=2, include_domains=["paper.example"])
    result = tool(radar_svc, "web_citation", **args)
    assert result["verified"] and result["page"] == 5 and result["file_sha256"] == "c"*64
    assert (result["before"], result["text"], result["after"]) == ("🟠 ", "ABñ 🌎", " ☂")
    with pytest.raises(TantalusError):
        tool(radar_svc, "web_citation", **dict(args, text="ABn 🌎"))


@pytest.mark.parametrize("change", ["expired", "hash", "snapshot", "offset", "redirect", "range", "offline"])
def test_citation_cannot_rebind(radar_svc, monkeypatch, change):
    url = "https://paper.example/x"
    requests = []
    def fetch(app, name, request, timeout):
        requests.append(request)
        page = dict(state="readable", url=url, final_url=url, snapshot="a"*64, text_sha256="b"*64,
                    text_length=7, text="example")
        if change == "expired":
            return dict(ok=False)
        if change == "hash":
            page["text_sha256"] = "d"*64
        if change == "snapshot":
            page["snapshot"] = "e"*64
        if change == "offset":
            page.update(text_offset=1, text_length=8)
        if change == "redirect":
            page["final_url"] = "https://excluded.example/x"
        return dict(ok=True, result=page)
    monkeypatch.setattr(space_sources.family, "call", fetch)
    if change == "offline":
        monkeypatch.setattr(radar_svc.config, "offline", True)
    with pytest.raises(TantalusError):
        tool(radar_svc, "web_citation", url=url, snapshot="a"*64, text_sha256="b"*64,
             start=0, end=4 if change == "range" else 7, text="example", include_domains=["paper.example"])
    assert len(requests) == (0 if change in {"offline", "range"} else 1)
    assert all(r["revision"] == "a"*64 for r in requests)


def test_open_paper_identity(radar_svc, monkeypatch):
    def fetch(app, name, request, timeout):
        assert request["prefer_open_pdf"]
        reply = research_reply(request)
        result = reply["result"]
        result["hits"][0].update(open_pdf=dict(index="openalex", license="cc-by"), title="Public article")
        result["pages"][0].update(matched_paper_title="Public article", title_page=2, file_sha256="d"*64)
        if request["queries"] == ["other"]:
            result["hits"][0]["title"] = "Another article"
        return reply
    monkeypatch.setattr(space_sources.family, "call", fetch)
    opts = dict(prefer_open_pdf=True, channels=["papers"])
    item = tool(radar_svc, "web_research", queries=["luz"], **opts)["rows"][0]
    assert item["title_page"] == 2 and item["discovery"]["open_pdf"]["license"] == "cc-by"
    with pytest.raises(TantalusError):
        tool(radar_svc, "web_research", queries=["other"], **opts)
    with pytest.raises(TantalusError):
        tool(radar_svc, "web_research", queries=["luz"], prefer_open_pdf=True)

@pytest.mark.parametrize("change", ["", "origin", "position", "parent", "query", "label", "blocked", "rank", "replace", "credentials", "redirect", "size"])
def test_direct_links(radar_svc, monkeypatch, change):
    parent = "https://a.example/one"
    child = "https://a.example/two"
    if change == "origin":
        child = "https://b.a.example/two"
    elif change == "credentials":
        child += "?token=no"
    elif change == "size":
        child += "a"*1500

    def fetch(app, name, request, timeout):
        assert request["follow_links"] == 2 and request["urls"] == [parent]
        reply = captions(dict(request, urls=[parent,child]))
        r = reply["result"]
        for page in r["pages"]:
            page["final_url"] = page["url"]
        via = dict(parent_rank=1, query_index=1, anchor="Más luz")
        r["hits"] = [dict(rank=1,engine="direct",url=parent),dict(rank=2,engine="linked",url=child,via=via)]
        r["input_positions"] = [[1], []]
        r["pages"][0]["passages"][0]["match"] = "partial"
        r["pages"][1]["passages"][0]["match"] = "terms"
        if change == "position":
            r["input_positions"][1] = [1]
        elif change == "parent":
            via["parent_rank"] = 2
        elif change == "query":
            via["query_index"] = True
        elif change == "label":
            via["anchor"] = ""
        elif change == "blocked":
            r["pages"][0]["state"] = "blocked"
        elif change == "rank":
            r["hits"][1]["rank"] = 3
        elif change == "replace":
            r["pages"][1]["url"] = parent
        elif change == "redirect":
            r["pages"][1]["final_url"] = "https://b.a.example/two"
        return reply
    monkeypatch.setattr(space_sources.family, "call", fetch)
    def run():
        return tool(radar_svc, "web_evidence", urls=[parent], queries=["luz", "sol"], follow_links=2)
    if change:
        with pytest.raises(TantalusError):
            run()
    else:
        r = run()
        assert r["linked_count"] == 1 and r["rows"][1]["via"]["anchor"] == "Más luz"
        assert r["citation_ranks"] == [[2],[]] and r["missing_indices"] == [2]


@pytest.mark.parametrize("change", ["ok", "expired", "hash", "location", "quote", "page", "late", "missing", "domain", "index"])
def test_web_occurrence(radar_svc, monkeypatch, change):
    url = "https://paper.example/x"
    requests = []
    def fetch(app, name, request, timeout):
        requests.append(request)
        assert (app, name) == ("magellan", "magellan_read")
        assert request["revision"] == "a"*64 and request["include_domains"] == ["paper.example"]
        assert request["url"] == url
        base = dict(url=url, final_url=url, state="readable", text_sha256="b"*64, snapshot="a"*64)
        if "text_offset" in request:
            assert request["text_offset"] == 10
            return dict(ok=True, result=dict(base, text_offset=10, text_length=30,
                        text="😀 AxC" if change=="quote" else "😀 AİΣ", units=[dict(number=3, start=0, end=20)]))
        assert request["exact"] and request["occurrence"] == 2
        if change == "expired":
            return dict(ok=False)
        if change == "domain":
            base["final_url"] = "https://outside.example/doc"
        if change == "hash":
            base["text_sha256"] = "c"*64
        if change in ("late", "missing"):
            return dict(ok=True, result=dict(base, occurrence=dict(total=int(change == "late"))))
        return dict(ok=True, result=dict(base, occurrence=dict(index=1 if change=="index" else 2, total=3,
                    start=11 if change=="location" else 12, end=15),
                    passages=[dict(start=10, end=15, text="😀 AİΣ", page=2 if change=="page" else 3)]))
    monkeypatch.setattr(space_sources.family, "call", fetch)
    args = dict(url=url, snapshot="a"*64, text_sha256="b"*64, query="aiσ", occurrence=2, include_domains=["paper.example"])
    if change == "ok":
        result = tool(radar_svc, "web_occurrence", **args)
        assert result["total"] == 3 and result["match_start"] == 12 and result["page"] == 3
        assert result["passage"]["text"] == "😀 AİΣ" and len(requests) == 2
    elif change in ("late", "missing"):
        result = tool(radar_svc, "web_occurrence", **args)
        assert result["state"] == ("outside" if change=="late" else "empty") and len(requests) == 1
        assert "passage" not in result
    else:
        with pytest.raises(TantalusError):
            tool(radar_svc, "web_occurrence", **args)


@pytest.mark.parametrize("change", ["none", "missing", "search", "phrases"])
def test_separate_passage_queries(radar_svc, monkeypatch, change):
    def fetch(app, name, request, timeout):
        assert request["queries"] == ["energía"]
        assert request["passage_queries"] == ["luz", "sol"]
        reply = research_reply(dict(request, queries=request["passage_queries"]))
        if change != "missing":
            reply["result"]["search_queries"] = ["other"] if change == "search" else request["queries"]
        if change == "phrases":
            reply["result"]["queries"] = ["luz"]
        return reply
    monkeypatch.setattr(space_sources.family, "call", fetch)
    args = dict(queries=["energía"], passage_queries=["luz", " sol "])
    if change != "none":
        with pytest.raises(TantalusError):
            tool(radar_svc, "web_research", **args)
        return
    report = tool(radar_svc, "web_research", **args)
    assert report["search_queries"] == ["energía"] and report["queries"] == ["luz", "sol"]
    assert report["citation_ranks"] == [[2], []] and report["missing_indices"] == [2]


@pytest.mark.parametrize("phrases", [[" "], ["x"*181], ["a b", "A  B"]])
def test_bad_passage_queries(radar_svc, phrases):
    with pytest.raises(TantalusError):
        tool(radar_svc, "web_research", queries=["luz"], passage_queries=phrases)


@pytest.mark.parametrize("change", ["none","url","final_url","snapshot","text_sha256","file_sha256","page",
                                      "image","image_sha256","height","width","format","different","html"])
def test_citation_page(radar_svc, monkeypatch, change):
    import base64
    import hashlib
    url = "https://paper.example/reports"
    def fetch(app, name, request, timeout):
        assert request["include_domains"] == ["paper.example"]
        assert request["url"] == url and request["revision"] == "a"*64
        identity = dict(url=url, final_url=url, snapshot="a"*64, text_sha256="b"*64, file_sha256="c"*64)
        if name == "magellan_read":
            return dict(ok=True, result=dict(identity, state="readable", text="🟠 ABñ 🌎 ☂🦉.",
                        text_length=12, units=[dict(number=5, start=0, end=12)],
                        document_format="html" if change=="html" else "pdf"))
        assert name == "magellan_document_page" and request["page"] == 5 and change != "html"
        data = b"\xff\xd8\xff" + b"x" * 240000 + b"\xff\xd9" if change != "format" else b"text"
        result = dict(identity, page=5, width=800, height=920, image=base64.b64encode(data).decode(),
                      image_sha256=hashlib.sha256(data).hexdigest())
        if change in result:
            result[change] = {"page":True,"height":-1,"width":20000}.get(change, "wrong")
        return dict(ok=change!="different", result=result)
    monkeypatch.setattr(space_sources.family, "call", fetch)
    args = dict(url=url, snapshot="a"*64, text_sha256="b"*64, start=2, end=7,
                text="ABñ 🌎", include_domains=["paper.example"])
    if change != "none":
        with pytest.raises(TantalusError):
            tool(radar_svc, "web_citation_page", **args)
        return
    r = tool(radar_svc, "web_citation_page", **args)
    assert r["verified"] and r["page"] == 5 and len(r["image"]) > 320000 and r["width"] == 800


@pytest.mark.parametrize("bad", [None, "missing", "empty", "wrong", "error"])
def test_public_plan(radar_svc, monkeypatch, bad):
    def fetch(app, name, request, timeout):
        assert (app, name) == ("magellan","magellan_plan") and request == dict(query="Prueba uno")
        plan = dict(queries=["Uno", " uno ", "!one", "site:x", 42, "a"*181, "Dos", "Tres", "Cuatro"],
                    passage_queries=["local  a", "LOCAL A", "https://a.example", "segunda"], prefer=["example.org"])
        if bad == "missing":
            plan = {}
        if bad == "empty":
            plan["queries"] = []
        if bad == "wrong":
            plan["queries"] = "suggestion"
        return dict(ok=bad!="error", result=dict(model="test", plan=plan))
    monkeypatch.setattr(space_channels.family, "call", fetch)
    if bad:
        with pytest.raises(TantalusError):
            tool(radar_svc, "web_research_plan", question=" Prueba uno ")
        return
    r = tool(radar_svc, "web_research_plan", question=" Prueba uno ")
    assert r["queries"] == ["Uno","Dos","Tres"] and r["passage_queries"] == ["local a","segunda"]
    assert r["question"] == "Prueba uno" and r["model"] == "test" and "prefer" not in r


def test_research_plan_needs_question(radar_svc):
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_research_plan",question="   ")


@pytest.mark.parametrize("value,pos,ok", [
    ("🌎 ñ", None, True), ("ñ x", 50005, True), ("ñ", None, False), ("ñ", 50008, True),
    ("ñ", 50006, False), ("y", None, False), ("z", None, False), ("ñ", 50005, True),
    ("y🟠", None, False), ("🟠 🌎", None, True), ("outside", None, False), (None, 50001, False),
])
def test_context_excerpt(radar_svc, monkeypatch, value, pos, ok):
    url = "https://paper.example/x"
    body = "y🟠 🌎 ñ xñ z"
    def fetch(app, name, request, timeout):
        assert request == dict(url=url, revision="a"*64, text_offset=50000)
        return dict(ok=True, result=dict(url=url, final_url=url, state="readable", text=body,
                    text_offset=50000, text_length=51000, text_sha256="b"*64, snapshot="a"*64,
                    units=[dict(number=5, start=50001, end=50010)]))
    monkeypatch.setattr(space_sources.family, "call", fetch)
    args = dict(url=url, snapshot="a"*64, text_sha256="b"*64, start=50003, end=50006,
                text="🌎 ñ", context_chars=3, excerpt=value, excerpt_start=pos)
    if not ok:
        with pytest.raises(TantalusError):
            tool(radar_svc, "web_citation", **args)
        return
    r = tool(radar_svc, "web_citation", **args)["selection"]
    start = pos if pos is not None else 50000+body.find(value)
    assert r == dict(url=url, snapshot="a"*64, text_sha256="b"*64, start=start, end=start+len(value), text=value)


@pytest.mark.parametrize("change", ["none","index","hit","url","trace","engine","extra","missing"])
def test_known_sources(radar_svc, monkeypatch, change):
    url = "https://paper.example/a"
    other = "https://paper.example/unread"
    def fetch(app, name, request, timeout):
        assert request["seed_urls"] == [other,url]
        reply = research_reply(request)
        hits = reply["result"]["hits"]
        attempts = reply["result"]["selection"]["attempts"]
        attempts[0].update(seed_index=1, url=other)
        attempts[1].update(seed_index=2)
        hits[0].update(seed_index=2, engine="direct")
        if change == "index": attempts[0]["seed_index"] = True
        if change == "hit": hits[0]["seed_index"] = 1
        if change == "url": attempts[0]["url"] = url
        if change == "trace": attempts[1].pop("seed_index")
        if change == "engine": hits[0]["engine"] = "web"
        if change == "extra": attempts[-1]["seed_index"] = 2
        if change == "missing": attempts.pop(0)
        return reply
    monkeypatch.setattr(space_sources.family, "call", fetch)
    args = dict(queries=["luz"], seed_urls=[other,url], limit=2)
    if change!="none":
        with pytest.raises(TantalusError):
            tool(radar_svc,"web_research",**args)
        return
    r = tool(radar_svc,"web_research",**args)
    assert r["references"] == [dict(seed_index=1,url=other,state="blocked"), dict(seed_index=2,url=url,state="readable",key="1")]
    assert r["rows"][0]["seed_index"] == 2 and "discovery" not in r["rows"][0]
    assert "seed_index" not in r["rows"][1]


@pytest.mark.parametrize("urls", [["https://a.example/x"]*2, ["https://a.example/x","https://a.example/y"],
    ["https://outside.example/x"], ["http://a.example/x"], ["https://a.example/?token=hidden"]])
def test_bad_seed_sources(radar_svc, urls):
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_research",queries=["luz"],limit=1,seed_urls=urls,include_domains=["a.example"])


@pytest.mark.parametrize("opts", [
    dict(language="en",languages=["es"]), dict(languages=["es","es"]), dict(languages=["E"]),
    dict(languages=["en","es"], channels=["videos"]),
    dict(languages=["en","fr","es"], include_domains=["a.example","b.example","c.example"]),
])
def test_bad_locales(radar_svc,opts):
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_research",queries=["luz"],**opts)


def test_matching_indices(radar_svc,monkeypatch):
    def fetch(app,name,request,timeout):
        assert request["languages"] == ["en","ja","es-ES"]
        hit = dict(url="https://paper.example/a",title="Luz",engine="one",
                   routes=[dict(route="web/ja/example"),dict(route="web/de"),dict(route="web/ja"),
                           dict(route="videos/ja"),dict(route="web/es-ES")])
        if name == "magellan_search":
            return dict(ok=True,result=dict(hits=[hit]))
        reply = research_reply(request)
        reply["result"]["hits"][0] = hit
        return reply
    monkeypatch.setattr(space_channels.family,"call",fetch)
    args = dict(channels=["web"],languages=["en","ja","es-ES"])
    research = tool(radar_svc,"web_research",queries=["luz"],**args)
    assert research["rows"][0]["discovery"]["index_locales"] == ["ja","es-ES"]
    assert "index_locales" not in research["rows"][1]["discovery"]
    search = tool(radar_svc,"web_search",query="luz",**args)
    assert search["hits"][0]["discovery"]["index_locales"] == ["ja","es-ES"]
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_search",query="luz",languages=["en","ja"])


@pytest.mark.parametrize("bad", ["hash", "offset", "literal", "source", "duplicate", "none", "ok"])
def test_continue_from_passages(radar_svc, monkeypatch, bad):
    passage = dict(url="https://example.org/a",snapshot="a"*64,text_sha256="b"*64,
                   text="東京🌎 title here", start=20, end=34)
    def ask(app, name, request, timeout):
        assert request["include_domains"]==["example.org"]
        if name=="magellan_read":
            assert bad=="ok" and request["text_offset"]==24
            return dict(ok=True, result=dict(passage, state="readable", text_length=34, final_url=passage["url"],
                                             text_offset=24,text="title here"))
        assert app=="magellan" and name=="magellan_plan"
        assert request["queries"]==["previous"] and "text" not in request["pinned"][0]
        proof = dict(passage, text="title here", start=24, source=0)
        if bad=="offset":
            proof["start"]+=1
        if bad=="literal":
            proof["text"]="other text"
        if bad=="hash":
            proof["text_sha256"]="c"*64
        if bad=="source":
            proof["source"]=False
        if bad=="none":
            return dict(ok=True,result=dict(leads=[]))
        query="Previous" if bad=="duplicate" else "new"
        return dict(ok=True, result=dict(plan=dict(queries=[query],passage_queries=["local"]),
                    leads=[dict(query=query,phrase="local",reason="check",evidence=proof)]))
    monkeypatch.setattr(space_channels.family,"call",ask)
    r=tool(radar_svc,"web_research_plan",question="¿Otra búsqueda?",passages=[passage],
           previous_queries=["previous"],include_domains=["example.org"])
    if bad!="ok":
        assert not r["leads"] and not r["queries"] and not r["passage_queries"]
        return
    assert r["queries"]==["new"] and r["passage_queries"]==["local"]
    assert r["leads"][0]["citation"]["start"]==24 and r["leads"][0]["passage_index"]==1


def test_restricted_follow_up(radar_svc, monkeypatch):
    monkeypatch.setattr(space_channels.family,"call",lambda *a,**kw:pytest.fail("unexpected call"))
    p=dict(url="https://example.org/a",snapshot="a"*64,text_sha256="b"*64,text="example",start=1,end=8)
    for opts in [dict(passages=[p],exclude_domains=["example.org"]),dict(previous_queries=["query"]),
                 dict(passages=[dict(p,start=0)]),dict(passages=[p],previous_queries=[" "])]:
        with pytest.raises(TantalusError):
            tool(radar_svc,"web_research_plan",question="Otra pregunta",**opts)

def test_suggested_sources_are_scoped(radar_svc, monkeypatch):
    def fetch(app, name, request, timeout):
        assert request=={"query":"Catálogo"}
        return dict(ok=True,result=dict(plan=dict(queries=["Catálogo"],
            languages=["bad tag", "es-ES", "en", "en", "ja"],
            prefer=["draft.example","invalid.local","https://bad.example","WWW.paper.example.",None,"outside.org"])))
    monkeypatch.setattr(space_channels.family,"call",fetch)
    plan=tool(radar_svc,"web_research_plan",question="Catálogo",suggest_sources=True,
              include_domains=["paper.example","draft.example","other.example"],exclude_domains=["draft.example"])
    assert plan["languages"] == ["es-ES","en"]
    assert plan["preferred_domains"] == ["paper.example"]


def test_preferred_web_hosts(radar_svc, monkeypatch):
    def fetch(app, name, request, timeout):
        assert request["prefer"] == ["paper.example"]
        assert request["exclude_domains"] == ["draft.paper.example"]
        d=research_reply(request)
        pages=d["result"]["pages"]
        pages[0]["final_url"]="https://notpaper.example/1"
        pages[1]["final_url"]="https://blog.paper.example/2"
        return d
    monkeypatch.setattr(space_channels.family,"call",fetch)
    report=tool(radar_svc,"web_research",queries=["luz","sol"],limit=2,read_budget=3,
                preferred_domains=["WWW.paper.example.","paper.example"],exclude_domains=["draft.paper.example"])
    assert report["preferred_domains"] == ["paper.example"]
    assert "preferred_domain" not in report["rows"][0]
    assert report["rows"][1]["preferred_domain"] == "paper.example"


@pytest.mark.parametrize("opts",[dict(include_domains=["other.example"]),dict(exclude_domains=["paper.example"]),
                                 dict(channels=["code"]),dict(preferred_domains=["www.www.paper.example"])])
def test_preferred_domains_keep_filters(radar_svc, monkeypatch,opts):
    monkeypatch.setattr(space_channels.family,"call",lambda *a,**k:pytest.fail("unexpected request"))
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_research",queries=["luz"],**dict({"preferred_domains":["paper.example"]},**opts))


@pytest.mark.parametrize("mode", ["answer", "empty", "limit", "missing", "transport", "expired"])
def test_answer_research(radar_svc, monkeypatch, mode):
    import json
    def fetch(app, name, request, timeout):
        assert request["include_domains"] == ["paper.example"]
        if name == "magellan_research":
            assert "privada" not in str(request)
            reply = research_reply(request)
            for i, p in enumerate(reply["result"]["pages"]):
                p["snapshot"] = "ab"[i]*64
                if mode == "empty":
                    p["passages"] = []
            return reply
        assert name == "magellan_read" and request["text_offset"] == 0
        if mode == "expired":
            return {"ok":False}
        text = "luz🌞 del amanecer. secreto"
        return dict(ok=True, result=dict(url=request["url"], final_url=request["url"],
            text=text, state="readable", text_length=len(text), snapshot=request["revision"],
            text_sha256="c"*64, units=[dict(start=0,end=18,number=1),dict(start=18,end=len(text),number=2)]))
    def ask(messages, **opts):
        if mode=="transport":
            raise RuntimeError("private transport")
        assert mode in ("answer","missing")
        data=json.loads(messages[1]["content"])
        assert data["question"]=="Pregunta privada"
        assert data["quotes"][0]["text"]=="luz🌞 del amanecer."
        assert "secreto" not in str(data)
        return dict(ok=True,json=dict(findings=[] if mode=="missing" else [
            dict(kind="observation",claim="El amanecer.",citations=[1])]))
    if mode=="limit":
        monkeypatch.setattr(radar_svc.llm,"reserve_hub_call",lambda:17)
    monkeypatch.setattr(space_sources.family,"call",fetch)
    monkeypatch.setattr(space_sources.family,"chat",ask)
    r=tool(radar_svc,"web_research",queries=["luz"],limit=2,read_budget=3,
           answer_question="Pregunta privada",include_domains=["paper.example"])
    assert r["read_count"]==2
    a = r["answer"]
    if mode=="answer":
        assert a["status"]=="review" and a["checked"]==2
        q=a["findings"][0]["citations"][0]
        assert q["end"]==18 and q["start"]==0 and q["page"]==1
    elif mode=="missing":
        assert a["status"]=="insufficient"
    elif mode=="empty":
        assert a["status"]=="no_passages" and not r["answer_selection"]
    else:
        assert a["status"]=="pending" and "private transport" not in str(a)
        if mode=="limit":
            assert a["retry_after_s"]==17


def test_research_open_parts(radar_svc, monkeypatch):
    args=dict(queries=["luz"],limit=2,read_budget=3,answer_parts=["Día de publicación"])
    def fetch(app,name,request,timeout):
        assert "Día" not in str(request)
        reply=research_reply(request)
        for p in reply["result"]["pages"]:
            p["passages"]=[]
        return reply
    monkeypatch.setattr(space_sources.family,"call",fetch)
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_research",**args)
    r=tool(radar_svc,"web_research",**args,answer_question="¿Cuándo se publicó?")
    assert r["answer"]==dict(status="no_passages",pending_parts=args["answer_parts"])


def test_prioritized_web_evidence(radar_svc, monkeypatch):
    def fetch(app,name,request,timeout):
        assert request["prefer"] == ["paper.example"] and request["preferred_reads"] == 2
        reply = research_reply(request)
        r = reply["result"]
        r["selection"]["attempts"][0].update(url="https://paper.example/x",preferred_pick=1)
        r["selection"]["attempts"][1]["preferred_pick"]=2
        r["hits"][0]["preferred_pick"]=2
        r["pages"][0]["final_url"]="https://else.example/a"
        return reply
    monkeypatch.setattr(space_sources.family, "call", fetch)
    report = tool(radar_svc, "web_research", queries=["luz", "sol"], preferred_domains=["paper.example"],
                  preferred_reads=2,limit=3, read_budget=4)
    assert report["priority"]==dict(requested=2,attempted=2,retained=1)
    assert report["rows"][0]["preferred_pick"]==2
    assert "preferred_domain" not in report["rows"][0]
    assert "preferred_pick" not in report["rows"][1]


@pytest.mark.parametrize("opts",[dict(limit=2),dict(preferred_domains=None),
    dict(preferred_domains=["paper.example","sub.paper.example"]),
    dict(seed_urls=["https://paper.example/x"])])
def test_preferred_read_limits(radar_svc, monkeypatch, opts):
    monkeypatch.setattr(space_sources.family, "call", lambda *a, **k:pytest.fail("unexpected search"))
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_research",queries=["luz"],**dict(dict(preferred_domains=["paper.example"],
            preferred_reads=2,limit=3),**opts))


@pytest.mark.parametrize("bad",["position","host","rank","type","missing","excluded"])
def test_check_preferred_attempts(radar_svc,monkeypatch,bad):
    def fetch(app,name,request,timeout):
        reply=research_reply(request)
        r=reply["result"]
        r["selection"]["attempts"][0].update(url="https://paper.example/x",preferred_pick=1)
        r["selection"]["attempts"][1]["preferred_pick"]=2
        r["hits"][0]["preferred_pick"]=2
        if bad=="position": r["selection"]["attempts"][0]["preferred_pick"]=2
        if bad=="host": r["selection"]["attempts"][0]["url"]="https://paper.example.other/x"
        if bad=="excluded": r["selection"]["attempts"][0]["url"]="https://draft.paper.example/a"
        if bad=="rank": r["hits"][0]["preferred_pick"]=1
        if bad=="type": r["selection"]["attempts"][0]["preferred_pick"]=True
        if bad=="missing": del r["hits"][0]["preferred_pick"]
        return reply
    monkeypatch.setattr(space_sources.family,"call",fetch)
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_research",queries=["luz","sol"],preferred_domains=["paper.example"],
             preferred_reads=2,limit=3,read_budget=4,exclude_domains=["draft.paper.example"])


@pytest.mark.parametrize("value", [[], "abc", ["abc", 3], ["url https://test.org"], ["!code"],
    ["uno", "DOS", " dos "], ["abc", " "], ["x"*141], list("12345"), ["SITE:example.org"]])
def test_bad_proposed_parts(value):
    assert space_channels._proposed_parts(value) == []


def test_suggest_parts_are_local(radar_svc, monkeypatch):
    def fetch(app, name, request, timeout):
        assert request=={"query":"Catálogo", "suggest_parts":True}
        return dict(ok=True,result=dict(plan=dict(queries=["Catálogo"],
            answer_parts=[" A  fecha ", "東京 駅"])))
    monkeypatch.setattr(space_channels.family,"call",fetch)
    plan=tool(radar_svc,"web_research_plan",question="Catálogo",suggest_parts=True)
    assert plan["queries"] == ["Catálogo"]
    assert plan["answer_parts"] == ["A fecha", "東京 駅"]
    pin=dict(url="https://example.org/a",snapshot="a"*64,text_sha256="b"*64,text="example",start=1,end=8)
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_research_plan",question="Catálogo",passages=[pin],suggest_parts=True)


@pytest.mark.parametrize("domains", [["paper.example", "research.paper.example"],
            ["research.paper.example", "paper.example"]])
def test_suggested_sites_ready_for_priority(radar_svc, monkeypatch, domains):
    def fetch(app, name, request, timeout):
        return dict(ok=True,result=dict(plan=dict(queries=["Catálogo"],prefer=domains)))
    monkeypatch.setattr(space_channels.family,"call",fetch)
    plan=tool(radar_svc,"web_research_plan",question="Catálogo",suggest_sources=True)
    assert plan["preferred_domains"] == domains[:1]


@pytest.mark.parametrize("opts", [dict(section_id="#x"),dict(section_id="x y"),dict(section_id="a",follow_links=1),
    dict(section_id="a", resolve_doi=True),dict(section_id="a",exclude_domains=["example.org"]),
    dict(section_id="a",urls=["https://example.org/#b"]),dict(section_id="a",urls=["https://example.org/a","https://example.org/b"])])
def test_bad_section(radar_svc, monkeypatch, opts):
    monkeypatch.setattr(space_sources.family,"call",lambda *a,**kw:pytest.fail("unexpected call"))
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_evidence",queries=["data"],**dict({"urls":["https://example.org/"]},**opts))


@pytest.mark.parametrize("bad",[None,"snapshot","section_id","final_url"])
def test_scoped_section(radar_svc,monkeypatch,bad):
    url="https://example.org/data"
    p=dict(url=url,final_url=url,state="readable",section_id="data",text_length=128,snapshot="a"*64,text_sha256="b"*64)
    def fetch(app, name, request, timeout):
        assert request["include_domains"]==["example.org"]
        if name=="magellan_read":
            assert request["url"]==url and request["target"]=="data" and request["value"]=="section"
            return dict(ok=True,result={**p,**({bad:"x"} if bad else {})})
        assert name=="magellan_recall" and request["revisions"]==["a"*64] and request["exact"]
        return dict(ok=True,result=dict(local=True,pages=[dict(p,passages=[])],queries=["value"]))
    monkeypatch.setattr(space_sources.family,"call",fetch)
    args=dict(queries=["value"],urls=[url+"#data"],section_id="data",exact=True,include_domains=["example.org"])
    if bad:
        with pytest.raises(TantalusError):
            tool(radar_svc,"web_evidence",**args)
    else:
        row=tool(radar_svc,"web_evidence",**args)["rows"][0]
        assert row["section_url"]==url+"#data" and row["url"]==url
