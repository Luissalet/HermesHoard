from types import SimpleNamespace
from tantalus_hoard.hoard_link import fam_web
from tantalus_hoard.search import WebSearch


def test_family_respects_offline_and_explicit_engines(monkeypatch):
    calls = []
    def answer(q, **kwargs):
        assert kwargs["engines"] == ["magellan"]
        calls.append(q)
        return {"via":"magellan","hits":[dict(title="A",url="https://example.org/",engine="web")]}
    monkeypatch.setattr(fam_web, "search", answer)
    config = SimpleNamespace(offline=False)
    ws = WebSearch(SimpleNamespace(use_hub=True,config=config))
    assert ws.search("maps")[0][0].title == "A"
    ws.search("explicit",engines=["bing"])
    config.offline = True
    ws.search("offline")
    assert calls == ["maps"]
