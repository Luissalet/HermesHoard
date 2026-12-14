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


def test_compare_per_snapshot(radar_svc, monkeypatch):
    def ask(messages, **kwargs):
        data = json.loads(messages[1]["content"])
        assert "example" not in messages[1]["content"]
        assert [x["document"] for x in data["excerpts"]] == [1,2,1]
        assert data["criteria"][1] == dict(number=2, label="Mes")
        return dict(ok=True, json=dict(cells=[
            dict(criterion=1, **PAIR[1]), dict(criterion=1, **PAIR[0]),
            dict(criterion=1, id=3, quote=FIRST["text"]),
            dict(criterion=True, **PAIR[0]), dict(criterion=2, id=1, quote="Moon light"),
            dict(criterion=2, id=2, quote="in July"), dict(criterion=3, **PAIR[1]), None]))
    monkeypatch.setattr(synthesis.family, "call", read)
    monkeypatch.setattr(synthesis.family, "chat", ask)
    r = tool(radar_svc, "web_synthesis", question="¿Qué comparan?", passages=[FIRST,SECOND,FIRST],
             criteria=["Luz", " Mes "])
    assert [d["url"] for d in r["documents"]] == [FIRST["url"],SECOND["url"]]
    assert (r["cited"],r["missing"],r["discarded"]) == (3,1,5)
    first, second = r["comparisons"]
    assert first["cells"][0]["start"] == 43 and first["cells"][1]["text"] == "Moon light"
    assert second["cells"][0] is None and second["cells"][1]["end"] == SECOND["end"]


@pytest.mark.parametrize("criteria,items", [(["X"," x "],[FIRST,SECOND]),([" "],[FIRST,SECOND]),
    (["X"],[FIRST,FIRST]),(["x"*101],[FIRST,SECOND])])
def test_bad_compare_does_not_prompt(radar_svc, monkeypatch, criteria, items):
    monkeypatch.setattr(synthesis.family, "call", read)
    monkeypatch.setattr(synthesis.family, "chat", lambda *a, **k: pytest.fail("unexpected model call"))
    with pytest.raises(TantalusError):
        tool(radar_svc, "web_synthesis", question="¿Qué comparan?", passages=items, criteria=criteria)


def test_comparison_dimensions():
    docs = [dict(passage(str(i)+".example", "reading", str(i)),
                 final_url="https://"+str(i)+".example/", source_truncated=False) for i in range(6)]
    for count,size in [(4,4),(6,1)]:
        with pytest.raises(TantalusError):
            synthesis.comparison_request(list("abcd")[:size], docs[:count])
    labels, index = synthesis.comparison_request(list("abcd"), docs[:3])
    report = synthesis.compare_cells([], labels, docs[:3], index)
    assert report["status"] == "insufficient" and report["missing"] == 12

def test_numbered_synthesis(radar_svc, monkeypatch):
    def ask(messages, **kwargs):
        data = json.loads(messages[1]["content"])
        assert data["quotes"] == [dict(id=1, passage=1, text=FIRST["text"]), dict(id=2, passage=2, text=SECOND["text"])]
        assert "example" not in messages[1]["content"]
        return dict(ok=True, json=dict(findings=[
            dict(kind="agreement", claim="Dos observaciones", citations=[1, 2]),
            dict(kind="conflict", claim="Una fuente", citations=[1, 1]),
            dict(kind="observation", claim="Sin cita", citations=[0]),
            dict(kind="observation", claim="Cita alterada", citations=PAIR),
            dict(kind="observation", claim="Booleano", citations=[True]),
        ]))
    monkeypatch.setattr(synthesis.family, "call", read)
    monkeypatch.setattr(synthesis.family, "chat", ask)
    r = tool(radar_svc,"web_synthesis",question="¿Qué observan?", passages=[FIRST,SECOND], numbered=True)
    assert r["numbered"] and r["discarded"] == 4 and len(r["findings"]) == 1
    q = r["findings"][0]["citations"][0]
    assert q["quote_id"] == 1 and q["text"] == FIRST["text"] and q["start"] == FIRST["start"]


def test_numbered_unicode_spans():
    text = "  🌐 海抜634m。  海抜634m。\n1.60 °C.  Hola!\n"+("x"*530)
    rows = synthesis.numbered_quotes([dict(FIRST,text=text,end=41+len(text),page=8)])
    assert [r["text"] for r in rows[:4]] == ["🌐 海抜634m。","海抜634m。","1.60 °C.","Hola!"]
    for i, row in enumerate(rows,1):
        assert row["text"] == text[row["start"]-41:row["end"]-41]
        assert row["page"] == 8 and row["quote_id"] == i and 0 < len(row["text"]) <= 480


def test_numbered_criteria_not_combined(radar_svc,monkeypatch):
    monkeypatch.setattr(synthesis.family, "call", lambda *a, **k: pytest.fail("unexpected call"))
    with pytest.raises(TantalusError):
        synthesis.synthesize(radar_svc,synthesis.SynthesisArgs(
            question="what?",passages=[FIRST,SECOND],criteria=["one"],numbered=True))

@pytest.mark.parametrize("compare", [False, True])
def test_report_files(radar_svc, monkeypatch, compare):
    import base64
    import hashlib
    from io import BytesIO
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile

    def ask(messages, **kwargs):
        return dict(ok=True, json=dict(cells=[dict(criterion=1, **PAIR[0])],
                    findings=[dict(kind="observation", claim="Check & <note>", citations=PAIR)]))
    monkeypatch.setattr(synthesis.family, "call", read)
    monkeypatch.setattr(synthesis.family, "chat", ask)
    r = tool(radar_svc, "web_synthesis", question="Quote 🌐 <img> ![x](file:///t)", passages=[FIRST,SECOND],
             report_language="en", **({"criteria":["Example"]} if compare else {}))
    doc, md = r["report_files"]
    for entry in (doc,md):
        assert hashlib.sha256(base64.b64decode(entry["data"])).hexdigest() == entry["sha256"]
    text = base64.b64decode(md["data"]).decode()
    assert "La luz de la luna" in text and "](file:" not in text and "<img>" not in text
    assert ("No verified quotation" in text) == compare
    with ZipFile(BytesIO(base64.b64decode(doc["data"]))) as z:
        for name in z.namelist():
            ET.fromstring(z.read(name))
        doc = ET.fromstring(z.read("word/document.xml"))
        assert "La luz de la luna" in "".join(doc.itertext())
        rels = ET.fromstring(z.read("word/_rels/document.xml.rels"))
        assert [x.get("Target") for x in rels if x.get("TargetMode")=="External"] == [FIRST["url"],SECOND["url"]]


def test_question_parts(radar_svc, monkeypatch):
    labels=["Who?", "When?", "Where?"]
    def ask(messages, **opts):
        body=json.loads(messages[1]["content"])
        assert [x["question"] for x in body["parts"]]==labels
        assert "Moon light in July" in body["quotes"][1]["text"]
        base=dict(claim="Month of July", value="July", citations=[2])
        return dict(ok=True,json=dict(findings=[
            dict(base,part=True), dict(base,part=2), dict(base,part=2),
            dict(base,part=1,value="Unknown"), dict(base,part=3,citations=[1])]))
    monkeypatch.setattr(synthesis.family,"call",read)
    monkeypatch.setattr(synthesis.family,"chat",ask)
    r=tool(radar_svc,"web_synthesis",question="Moon",answer_parts=labels,passages=[FIRST,SECOND],report_language="en")
    assert r["pending_parts"]==["Who?","Where?"] and r["discarded"]==4 and r["numbered"]
    assert len(r["findings"])==1
    f=r["findings"][0]
    assert f["part_index"]==2 and f["part"]=="When?" and f["value"]=="July"
    assert f["value"] in f["citations"][0]["text"]


@pytest.mark.parametrize("opts",[dict(answer_parts=["a","A"]),dict(answer_parts=["x"*141]),
    dict(answer_parts=["  "]),dict(answer_parts=["X"],criteria=["A"])])
def test_bad_answer_parts(radar_svc,monkeypatch,opts):
    monkeypatch.setattr(synthesis.family,"call",lambda *a,**kw:pytest.fail("unexpected read"))
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_synthesis",question="Moon",passages=[FIRST],**opts)


@pytest.mark.parametrize("language, marker", [("en","Quote"),("es","Cita")])
def test_export_retains_quote_ids(language, marker):
    import base64
    from io import BytesIO
    from zipfile import ZipFile
    from tantalus_hoard import research_files
    citations=[dict(FIRST, quote_id=i, final_url=FIRST["url"]) for i in (5,14)]
    r=dict(findings=[dict(kind="observation", claim="Test", citations=citations)],
           checked=2, discarded=0, pending_parts=["Next question"])
    exports=research_files.attach("Question", r, language)["report_files"]
    for entry in exports:
        data=base64.b64decode(entry["data"])
        if entry["name"].endswith(".docx"):
            with ZipFile(BytesIO(data)) as z:
                data=z.read("word/document.xml")
        for value in (marker+" 5", marker+" 14", "Next question"):
            assert value.encode("utf-8") in data


def test_public_quote_links(radar_svc, monkeypatch):
    from urllib.parse import unquote
    import base64
    from io import BytesIO
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile

    literal = "Alfa-beta, con tildes y más &text=otra"
    source = passage("one.example", "Intro. " + literal + ". Fin.", "c")
    def capture(app, name, request, timeout):
        return dict(ok=True, result=dict(source, state="readable", text_length=141,
                                         final_url=source["url"], text_offset=source["start"]))
    def ask(messages, **kwargs):
        return dict(ok=True, json=dict(findings=[
            dict(kind="observation", claim="Alfa", citations=[dict(id=1, quote=literal)])]))
    monkeypatch.setattr(synthesis.family, "call", capture)
    monkeypatch.setattr(synthesis.family, "chat", ask)
    original = tool(radar_svc, "web_citation", **source, context_chars=0)
    assert original["jump_kind"] == "text" and "Intro" in original["jump_url"]
    result = tool(radar_svc, "web_synthesis", question="Alfa", passages=[source], report_language="es")
    q = result["findings"][0]["citations"][0]
    link = q["jump_url"]
    assert q["url"] == source["url"] == q["final_url"]
    assert unquote(link.split("#:~:text=")[1]) == literal
    assert "%2D" in link and "%2C" in link and "%26text%3D" in link and "&" not in link
    doc, md = result["report_files"]
    assert link in base64.b64decode(md["data"]).decode()
    with ZipFile(BytesIO(base64.b64decode(doc["data"]))) as z:
        rels = ET.fromstring(z.read("word/_rels/document.xml.rels"))
        assert [x.get("Target") for x in rels if x.get("TargetMode")=="External"] == [link, source["url"]]


def test_navigation_hints():
    from tantalus_hoard.space_sources import add_locator
    url = "https://one.example/path"
    pdf = dict(final_url=url, page=12)
    add_locator(pdf, "pdf")
    assert pdf["jump_url"] == url + "#page=12"
    item = dict(final_url=url, text="word " * 80 + "last")
    add_locator(item, "text")
    lines = dict(final_url=url, text="uncated words\nA complete line of the quoted passage.\nAnother block")
    add_locator(lines, "text")
    assert "A%20complete" in lines["jump_url"] and "Another" not in lines["jump_url"]
    assert item["jump_url"].count(",") == 1 and item["jump_url"].endswith("last")
    for address, text, kind in [(url, "short", "text"), (url, "words " * 5, "webvtt"),
                                 (url+"#x", "words " * 5, "text"), (url, "字" * 400, "text")]:
        result = dict(final_url=address, text=text)
        add_locator(result, kind)
        assert "jump_url" not in result


@pytest.mark.parametrize("date", ["13. August 1961", "9. November 1989", "2. März 2025",
    "1. Dez. 2025", "Dec. 13, 2025", "Sept. 2023", "v. 20.0.0", "Ver. 18.1", "rev. 21"])
def test_numbered_keeps_date_or_version(date):
    for pad in ("", "word " * 94):
        text = f"🌐 Done. {pad}On {date} it changed. New."
        rows = synthesis.numbered_quotes([dict(FIRST,text=text,end=41+len(text))])
        assert sum(date in row["text"] for row in rows) == 1
        assert rows[0]["text"] == "🌐 Done." and rows[-1]["text"] == "New."
        for row in rows:
            assert 0 < len(row["text"]) <= 480
            assert row["text"] == text[row["start"]-41:row["end"]-41]


def test_numbered_preserves_sentences_after_numbers():
    text = "Answer 13. August was sunny. This was version 2. Next."
    rows = synthesis.numbered_quotes([dict(FIRST,text=text,end=41+len(text))])
    assert [r["text"] for r in rows][-2:] == ["This was version 2.", "Next."]
