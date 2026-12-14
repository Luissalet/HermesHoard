import pytest

from legacy_tests.tantalus_hoard.conftest import no_family_hub, tool
from legacy_tests.tantalus_hoard.test_radar import radar_svc
from tantalus_hoard import space_sources as sources
from tantalus_hoard.errors import TantalusError


def sample(svc):
    sid = tool(svc, "search_space_save", kind="web", name="Private card", query="catalogue",
               notes="Not public", origin="My address")["space_id"]
    keys = [tool(svc, "search_space_entry", space_id=sid, url=f"https://paper.example/{idx}",
                 title="Lead", notes="My note", verified=idx==1, price=499)["key"] for idx in range(2)]
    return dict(space_id=sid, keys=keys, queries=["Guide"])


def response(url):
    return dict(url=url, final_url=url, state="readable", title="Example",
                snapshot="a"*64, text_sha256="b"*64, text_length=7,
                publication=dict(published="2026-03-17", modified="2026-04-20"),
                passages=[dict(start=0, end=7, query_index=1, text="Guide ①", match="phrase")])


def test_scoped_read_only(radar_svc, monkeypatch):
    svc = radar_svc
    args = sample(svc)
    sid = args["space_id"]
    before = tool(svc, "search_spaces", space_id=sid)["items"]

    def call(app, name, payload, timeout):
        assert app == "magellan" and name == "magellan_research"
        assert set(payload) == {"urls", "queries", "fresh", "exact", "context_chars", "published_from", "published_through"}
        assert payload["urls"] == ["https://paper.example/0", "https://paper.example/1"]
        assert payload["queries"] == ["Guide"]
        return dict(ok=True, result=dict(queries=["Guide"], pages=[
            response(payload["urls"][0]), dict(response(payload["urls"][1]), state="blocked")]))
    monkeypatch.setattr(sources.family, "call", call)
    out = tool(svc, "search_space_evidence", **args)
    assert out["read_count"] == 1
    assert out["rows"][0]["passages"][0]["text"] == "Guide ①"
    assert out["rows"][1]["passages"] == [] and "snapshot" not in out["rows"][1]
    assert tool(svc, "search_spaces", space_id=sid)["items"] == before


@pytest.mark.parametrize("changes", [
    {"url": "https://other.example/"}, {"snapshot": "invalid"},
    {"passages": [dict(start=4,end=7,text="too long",query_index=1)]},
    {"publication": dict(published="2026-03-01")}, {"publication": dict(modified="2026-03-17")},
    {"publication": dict(published="2026-03-17",published_conflict=True)},
])
def test_reject_wrong_source_or_dates(radar_svc, monkeypatch, changes):
    args = sample(radar_svc)
    args["keys"] = args["keys"][:1]
    page = dict(response("https://paper.example/0"), **changes)
    monkeypatch.setattr(sources.family, "call", lambda *a, **k: dict(ok=True, result=dict(
        queries=["Guide"], pages=[page],publication_window={"from":"2026-03-15","through":""})))
    with pytest.raises(TantalusError):
        tool(radar_svc, "search_space_evidence", **args, published_from="2026-03-15")


@pytest.mark.parametrize("link", [
    "https://hostname.invalid.local/", "https://localhost/", "https://127.0.0.1/",
    "https://10.1.1.1/", "https://user@example.com/", "https://paper.example/?access_token=secret",
    "https://paper.example/?%73ig=secret", "http://paper.example/",
])
def test_public_links(link):
    with pytest.raises(TantalusError):
        sources.public_link(link)


def test_hidden_or_other_keys(radar_svc, monkeypatch):
    args = sample(radar_svc)
    monkeypatch.setattr(sources.family, "call", lambda *a, **k: pytest.fail("unexpected fetch"))
    for changes in [{"keys":["unknown"]}, {"queries":[" "]}, {"published_from":"2026-02-29"},
                    {"published_from":"2026-11-02","published_through":"2026-11-01"}]:
        with pytest.raises(TantalusError):
            tool(radar_svc, "search_space_evidence", **dict(args,**changes))
    tool(radar_svc, "search_space_update", space_id=args["space_id"], action="hide", key=args["keys"][0])
    with pytest.raises(TantalusError):
        tool(radar_svc, "search_space_evidence", **args)

def recall_args():
    pin = dict(url="https://paper.example/0", snapshot="a"*64, text_sha256="b"*64)
    return dict(readings=[pin, dict(pin, snapshot="c"*64)], queries=["Guide"],
                include_domains=["paper.example"], published_from="2026-03-15", exact=True)


def test_recall_distinct_versions(radar_svc, monkeypatch):
    def call(app, name, request, timeout):
        assert (app, name) == ("magellan", "magellan_recall")
        assert request["revisions"] == ["a"*64, "c"*64]
        assert request["include_domains"] == ["paper.example"] and request["exact"]
        assert request["published_from"] == "2026-03-15"
        a, b = request["urls"]
        return dict(ok=True, result=dict(local=True, queries=["Guide"], pages=[
            response(a), dict(url=b, state="unavailable")], publication_window={"from":"2026-03-15"}))
    monkeypatch.setattr(sources.family, "call", call)
    out = tool(radar_svc, "web_recall", **recall_args())
    assert out["local"] and out["citation_ranks"] == [[1]] and out["read_count"] == 1
    assert out["rows"][1]["state"] == "unavailable" and not out["rows"][1]["passages"]


@pytest.mark.parametrize("changes", [dict(local=False), dict(snapshot="d"*64), dict(text_sha256="d"*64)])
def test_recall_mismatch(radar_svc, monkeypatch, changes):
    args = recall_args()
    args["readings"].pop()
    page = dict(response(args["readings"][0]["url"]), **changes)
    monkeypatch.setattr(sources.family, "call", lambda *a, **k: dict(ok=True, result=dict(
        local=changes.get("local", True), queries=["Guide"], pages=[page],publication_window={"from":"2026-03-15"})))
    with pytest.raises(TantalusError):
        sources.recall(radar_svc, sources.RecallArgs(**args))


def test_recall_scope(radar_svc, monkeypatch):
    monkeypatch.setattr(sources.family, "call", lambda *a, **k: pytest.fail("unexpected call"))
    args = recall_args()
    for change in (dict(exclude_domains=["paper.example"]), dict(readings=args["readings"]*2)):
        with pytest.raises(TantalusError):
            sources.recall(radar_svc, sources.RecallArgs(**dict(args, **change)))

@pytest.mark.parametrize("change", [{}, dict(occurrence_index=1), dict(occurrence_total=4),
                                    dict(occurrence_index=True), dict(start=4,end=11), dict(text="Other ①")])
def test_sample_readings(radar_svc, monkeypatch, change):
    args = recall_args()
    args["readings"].pop()
    args["passages_per_query"] = 2
    page = response(args["readings"][0]["url"])
    page["text_length"] = 102
    first = page["passages"][0]
    first.update(occurrence_index=1, occurrence_total=3)
    second = dict(first, occurrence_index=3, start=95, end=102)
    second.update(change)
    page["passages"].append(second)
    def call(app, name, request, timeout):
        assert request["limit"] == 2 and request["exact"]
        return dict(ok=True, result=dict(local=True, queries=["Guide"], pages=[page],
                    publication_window={"from":"2026-03-15"}))
    monkeypatch.setattr(sources.family, "call", call)
    if change:
        with pytest.raises(TantalusError):
            sources.recall(radar_svc, sources.RecallArgs(**args))
        return
    report = tool(radar_svc, "web_recall", **args)
    assert report["citation_ranks"] == [[1]] and report["rows"][0]["passages"][1] == second
    with pytest.raises(TantalusError):
        sources.recall(radar_svc, sources.RecallArgs(**dict(args, exact=False)))


@pytest.mark.parametrize("change", [{}, dict(start=True), dict(end=14), dict(near_start=3),
    dict(near_end=6), dict(gap=-1), dict(gap=1), dict(near_start=6,near_end=7,gap=0)])
def test_proximity_recall(radar_svc, monkeypatch, change):
    args = recall_args()
    args["readings"].pop()
    args["near"] = "🌐"
    page = response(args["readings"][0]["url"])
    page["text_length"] = 20
    pair = dict(start=7, end=12, near_start=4, near_end=5, gap=2)
    span = page["passages"][0]
    span.update(start=4,end=12,text="🌐  GUIDE",occurrence_index=1,occurrence_total=2,nearby=dict(pair))
    span["nearby"].update(change)
    def call(app, name, request, timeout):
        assert request["near"]=="🌐" and request["include_domains"]==["paper.example"]
        return dict(ok=True, result=dict(local=True, queries=["Guide"], pages=[page],
                    publication_window={"from":"2026-03-15"}))
    monkeypatch.setattr(sources.family,"call",call)
    if change:
        with pytest.raises(TantalusError):
            sources.recall(radar_svc,sources.RecallArgs(**args))
        return
    r=tool(radar_svc,"web_recall",**args)
    assert r["near"]=="🌐" and r["rows"][0]["passages"][0]["nearby"]==pair
    for invalid in [dict(exact=False),dict(near=" ")]:
        with pytest.raises(TantalusError):
            sources.recall(radar_svc,sources.RecallArgs(**dict(args,**invalid)))
