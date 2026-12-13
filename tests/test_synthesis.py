import json

import pytest

from legacy_tests.tantalus_hoard.conftest import no_family_hub, tool
from legacy_tests.tantalus_hoard.test_radar import radar_svc
from tantalus_hoard import synthesis
from tantalus_hoard.errors import TantalusError


def passage(site, text, key):
    return dict(url="https://"+site+"/path", text=text, snapshot=key*64, text_sha256=key*64,
                start=41, end=41+len(text))


FIRST = passage("one.example", "🌐 La luz de la luna", "a")
SECOND = passage("two.example", "Moon light in July", "b")
PAIR = [dict(id=1, quote="La luz de la luna"), dict(id=2, quote="Moon light")]


def read(app, name, request, timeout):
    assert (app, name) == ("magellan", "magellan_read")
    p = FIRST if request["url"] == FIRST["url"] else SECOND
    assert request["revision"] == p["snapshot"] and request["text_offset"] == p["start"]
    return dict(ok=True, result=dict(p, state="readable", text_length=141, final_url=p["url"], text_offset=p["start"]))


def test_synthesis(radar_svc, monkeypatch):
    def ask(messages, **kwargs):
        assert kwargs["json"] and "example" not in messages[1]["content"]
        assert json.loads(messages[1]["content"])["excerpts"][0]["text"] == FIRST["text"]
        return dict(ok=True, json=dict(findings=[
            dict(kind="agreement", claim="Dos observaciones", citations=PAIR),
            dict(kind="conflict", claim="Misma fuente", citations=PAIR[:1]*2),
            dict(kind="observation", claim="Otra frase", citations=[dict(id=1,quote="Moon light")]),
            dict(kind="observation", claim="Origen omitido", citations=[]),
            dict(kind="observation", claim="Origen inexistente", citations=[dict(id=True,quote="La luz de la luna")]),
        ]))
    monkeypatch.setattr(synthesis.family,"call",read)
    monkeypatch.setattr(synthesis.family,"chat",ask)
    r = tool(radar_svc, "web_synthesis", question="¿Qué observan?", passages=[FIRST,SECOND])
    assert r["checked"] == 2 and r["discarded"] == 4 and len(r["findings"]) == 1
    finding = r["findings"][0]
    assert finding["host_count"] == 2
    q = finding["citations"][0]
    assert q["start"] == 43 and q["end"] == FIRST["end"] and q["snapshot"] == FIRST["snapshot"]


@pytest.mark.parametrize("reason", ["disabled", "url", "quote", "length", "hash", "expired", "budget", "domains"])
def test_failed_checks_do_not_prompt(radar_svc, monkeypatch, reason):
    monkeypatch.setattr(synthesis.family, "call", read if reason != "expired" else lambda *a, **k: {"ok":False})
    monkeypatch.setattr(synthesis.family, "chat", lambda *a, **k: pytest.fail("unexpected model call"))
    doc = dict(FIRST)
    if reason == "disabled":
        monkeypatch.setattr(radar_svc.llm, "enabled", lambda:False)
    if reason == "budget":
        monkeypatch.setattr(radar_svc.llm, "max_calls", 0)
    if reason == "url":
        doc["url"] += "?token=no"
    if reason == "hash":
        doc["text_sha256"] = "b"*64
    if reason == "quote":
        doc["text"] = doc["text"].replace("luz", "voz")
    if reason == "length":
        doc["end"] += 1
    with pytest.raises(TantalusError):
        tool(radar_svc, "web_synthesis", question="¿Qué observan?", passages=[doc],
             exclude_domains=["one.example"] if reason == "domains" else [])


@pytest.mark.parametrize("same", ["final_url","text_sha256"])
def test_duplicate_is_not_corroboration(same):
    docs=[dict(p,final_url=p["url"]) for p in (FIRST,SECOND)]
    docs[1][same] = docs[0][same]
    assert synthesis.supported_finding(dict(kind="agreement",claim="Dos",citations=PAIR), docs) is None

def test_synthesis_budget():
    from tantalus_hoard.llm import LLM
    now = [1000]
    llm = LLM(None, max_calls=1, window_s=600, clock=lambda:now[0])
    assert llm.reserve_hub_call() == 0 and llm.calls == 1
    now[0] += 300
    assert 300 <= llm.reserve_hub_call() <= 301 and llm.calls == 1
    now[0] += 300
    assert llm.reserve_hub_call() == 0 and llm.calls == 2
