import pytest

from legacy_tests.tantalus_hoard.conftest import no_family_hub, tool
from legacy_tests.tantalus_hoard.test_radar import radar_svc
from tantalus_hoard import space_channels as channels
from tantalus_hoard.errors import TantalusError


def create(svc):
    return tool(svc, "search_space_save", kind="web", name="Local card", query="Python",
                context="course", exclude="trailer", notes="private", max_price=90,
                origin="local", minutes=30, daily=True)["space_id"]


def hit(n, route="videos", **extra):
    item = dict(title="Python course", url=f"https://video.example/{n}", snippet="A course",
                video=dict(author="Instructor", duration_seconds=102, provider="Vimeo",
                           metadata_status="oembed", html="ignore"), routes=[dict(route=route, rank=1)])
    return dict(item, **extra)


def test_scoped_multichannel(radar_svc, monkeypatch):
    svc = radar_svc
    sid = create(svc)
    existing = tool(svc, "search_space_entry", space_id=sid, url=hit(0)["url"], title="Custom",
                    price=5, notes="Verified locally", verified=True, minutes=10)["key"]
    tool(svc, "search_space_update", space_id=sid, key=existing, action="hide")
    before = tool(svc, "search_spaces", space_id=sid, section="hidden")

    def search(app, name, request, timeout):
        assert (app, name) == ("magellan", "magellan_search")
        assert request == dict(query="Python course", channels=["videos", "papers", "web"],
                               languages=["en"], page=1, fresh=True, limit=50)
        hits = [hit(0), hit(1, routes=[dict(route="web/en"), dict(route="videos/en")]),
                hit(2, "papers", authors=["First", "Second"], doi="10.1234/example"),
                hit(1), hit(3, snippet="trailer"), hit(4, title="Other"),
                hit(5, url="https://127.0.0.1/x"), hit(6, url="https://video.example/?access_token=x"),
                hit(7, "unknown"), hit(8, video=None), hit(9, routes=[None]), None]
        return dict(ok=True, result=dict(hits=hits, errors={"index": "private provider message"}))

    monkeypatch.setattr(channels.family, "call", search)
    args = dict(space_id=sid, channels=["videos", "papers", "web"], language="en")
    out = tool(svc, "search_space_scan", **args)
    assert out["added"] == out["duplicates"] == 2
    assert out["added_by_channel"] == {"videos":1, "web":1, "papers":1}
    assert out["provider_issues"] == 1 and out["issue"] == "partial" and out["skipped"] == 8
    assert "private provider" not in str(out)
    assert tool(svc, "search_spaces", space_id=sid, section="hidden")["items"] == before["items"]
    view = tool(svc, "search_spaces", space_id=sid)
    assert view["space"] == before["space"] and view["counts"]["pending"] == 2
    assert view["counts"]["inbox"] == 2 and view["counts"]["qualified"] == 0
    items = {i["key"]: i for i in view["items"]}
    clip, paper = [items[k] for k in out["keys"]]
    info = clip["discovery"]
    assert info["author"] == "Instructor" and info["duration_seconds"] == 102 and "html" not in info
    assert paper["discovery"]["authors"] == ["First","Second"]
    tool(svc,"search_space_entry",space_id=sid,url=clip["url"],title="Edited",notes="Local")
    assert tool(svc,"search_space_scan",**args)["added"] == 0
    updated = tool(svc,"search_spaces",space_id=sid,text="Edited")["items"][0]
    assert updated["discovery"] == info and updated["notes"] == "Local"


@pytest.mark.parametrize("opts", [
    {"channels":["web","web"]}, {"channels":["news"],"page":2}, {"language":"en"},
    {"channels":["images"],"language":"en"}, {"channels":["videos"],"language":"xx/"}
])
def test_bad_options(radar_svc, monkeypatch, opts):
    sid = create(radar_svc)
    monkeypatch.setattr(channels.family, "call",lambda *a,**k: pytest.fail("unexpected call"))
    with pytest.raises(TantalusError):
        tool(radar_svc, "search_space_scan", space_id=sid, **opts)


def test_archive_during_search(radar_svc, monkeypatch):
    sid = create(radar_svc)
    def search(*args, **kw):
        tool(radar_svc,"search_space_update",space_id=sid,action="archive")
        return dict(ok=True,result=dict(hits=[hit(0)]))
    monkeypatch.setattr(channels.family, "call",search)
    out = tool(radar_svc, "search_space_scan", space_id=sid,channels=["videos"])
    assert out == {"added":0,"issue":"changed"}
    assert tool(radar_svc, "search_spaces", space_id=sid)["total"] == 0


def test_single_channel(radar_svc, monkeypatch):
    sid = create(radar_svc)
    args = dict(space_id=sid,channels=["images"],page=3)
    def search(app, name, req, timeout):
        assert req["page"] == 3 and "languages" not in req
        return dict(ok=True, result=dict(hits=[hit(0, routes=None,
                    media=dict(provider="Commons", creator="Maker", license="CC0"))]))
    monkeypatch.setattr(channels.family, "call",search)
    assert tool(radar_svc,"search_space_scan",**args)["added"] == 1
    v = tool(radar_svc,"search_spaces",space_id=sid)["items"][0]["discovery"]
    assert v["channels"] == ["images"] and v["creator"] == "Maker" and "author" not in v
    monkeypatch.setattr(channels.family, "call",lambda *a,**k: dict(ok=True,result=dict(hits=None)))
    with pytest.raises(TantalusError):
        tool(radar_svc,"search_space_scan",**args)


def test_scoped_space(radar_svc,monkeypatch):
    sid=create(radar_svc)
    args=dict(space_id=sid,include_domains=["video.example"],exclude_domains=["blog.video.example"])
    def request(app,name,req,timeout):
        assert req["include_domains"]==args["include_domains"]
        return dict(ok=True,result=dict(hits=[hit(0),hit(1,url="https://blog.video.example/item"),
            hit(2,url="https://video.example.net/item")]))
    monkeypatch.setattr(channels.family,"call",request)
    with pytest.raises(TantalusError):
        tool(radar_svc,"search_space_scan",**args)
    out=tool(radar_svc,"search_space_scan",channels=["videos"],**args)
    assert out["added"]==1 and out["skipped"]==2
