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
