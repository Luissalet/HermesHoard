from types import SimpleNamespace

import pytest

from tantalus_hoard import identifiers as ids, shopping as sh
from tantalus_hoard.offer_batches import OfferBatches

ISBN = "9780306406157"
GTIN = "4006381333931"
URL = "https://books.example/item/" + ISBN


def page(url, code, title="Another story", idx=1):
    text = "📚 nº " + code + " text"
    return dict(state="readable", url=url, final_url=url, title=title, snapshot="a"*64,
                text_sha256="b"*64, text_length=len(text), passages=[
                    dict(text=text, start=0, end=len(text), query_index=idx, match="phrase")])


def test_scoped_checks(monkeypatch):
    def call(tool, args):
        if tool == "discover":
            return {"hits": [dict(url=URL, title="Another story")]}
        assert tool == "research"
        assert set(args) == {"urls","queries","context_chars","exact","tier"}
        assert args["queries"] == [ISBN] and args["urls"] == [URL] and args["exact"]
        return dict(queries=[ISBN], pages=[page(URL,ISBN)])
    monkeypatch.setattr(sh, "magellan", call)
    monkeypatch.setattr(sh,"compare",lambda *a: {"offers":[]})
    a = sh.ResearchArgs(query="The Island ISBN "+ISBN,postcode="28001",province="Madrid",resale=False,market=False)
    result = sh.research(None,a)
    c = result["identifier_checks"][0]
    assert c["state"] == "terms_missing" and c["matched_pages"] == 1
    assert c["sources"][0]["start"] == 5 and c["sources"][0]["end"] == 18
    assert c["sources"][0]["title"] == "Another story" and c["kind"] == "ISBN"
    assert not result["offers"] and not result["best"]
    assert "isbn_title_match_unconfirmed" in result["issues"]


def test_gtin_observations_and_bounds():
    hits = [{"url":f"https://s{i}.example/{GTIN}"} for i in range(10)]
    hits.append(dict(url=URL))
    def call(tool, args):
        assert len(args["urls"]) == 6 and URL in args["urls"]
        pages = [page(url,ISBN,idx=2) if url==URL else page(url,GTIN,"Model X1" if i else "Model Y2")
                 for i,url in enumerate(args["urls"])]
        return dict(queries=args["queries"],pages=pages)
    checks=ids.check(call,hits,[GTIN,ISBN],ISBN,"",["model x1"])
    assert checks[0]["state"]=="mixed_titles" and checks[0]["kind"]=="GTIN"
    assert checks[0]["attempted"]==5 and len(checks[0]["sources"])==3
    assert checks[1]["state"]=="code_seen" and checks[1]["matched_pages"]==1


@pytest.mark.parametrize("change", ["redirect","state","offset","digits","missing","index","unbound","wrong","invalid"])
def test_no_false_confirmation(change):
    p=page(URL,ISBN)
    block=p["passages"][0]
    if change=="redirect":
        p["final_url"]="https://shop.example/other"
    elif change=="state":
        p["state"]="stale"
    elif change=="offset":
        block["end"]+=1
    elif change=="digits":
        block["text"]=block["text"].replace(" "+ISBN,"0"+ISBN)
    elif change=="missing":
        p.pop("snapshot")
    elif change=="index":
        block["query_index"]=2
    elif change=="unbound":
        p["url"]+="0"
    elif change=="wrong":
        block["text"]=block["text"].replace(ISBN,GTIN)
    elif change=="invalid":
        p["passages"]=[False]
    assert ids.occurrence(ISBN,1,URL,p) is None


def test_private_and_non_product_paths():
    urls=["https://shop.example/?query="+ISBN,URL+"0",URL+"?token=private","http://shop.example/"+ISBN,
          "https://127.0.0.1/"+ISBN,URL+"#a",URL+"#b"]
    assert ids.candidates([dict(url=u) for u in urls],[ISBN])=={URL:ISBN}


def test_no_discovery_and_optional_failure(monkeypatch):
    a=sh.ResearchArgs(query="ISBN "+ISBN,postcode="28001",province="Madrid",search=False,resale=False,market=False)
    monkeypatch.setattr(sh,"magellan",lambda *a:pytest.fail("unexpected call"))
    assert not sh.research(None,a)["identifier_checks"]
    def fail(*a):
        raise TimeoutError
    checks=ids.check(fail,[dict(url=URL)],[ISBN],ISBN,"",[])
    assert checks[0]["state"]=="unconfirmed" and not checks[0]["sources"]


def test_no_repeated_lookup(monkeypatch):
    svc=SimpleNamespace(offer_batches=OfferBatches())
    urls=[URL,"https://other.example/"+ISBN]
    calls=[]
    def call(tool,args):
        calls.append(tool)
        if tool=="discover":
            return {"hits":[dict(title="Island",url=url) for url in urls]}
        if tool=="research":
            return dict(queries=[ISBN],pages=[page(u,ISBN,"Island") for u in urls])
        assert tool=="quote"
        return dict(reason="product_http_403")
    monkeypatch.setattr(sh,"magellan",call)
    monkeypatch.setattr(sh,"compare",lambda *a:{"offers":[]})
    a=sh.ResearchArgs(query="Island ISBN "+ISBN,postcode="28001",province="Madrid",resale=False,market=False,limit=1)
    first=sh.research(svc,a)
    assert first["identifier_checks"][0]["state"]=="terms_present" and first["continuation"]
    second=sh.research(svc,a.model_copy(update={"continuation":first["continuation"]}))
    assert calls.count("research")==1 and first["identifier_checks"]==second["identifier_checks"]
    assert not second["best"]


@pytest.mark.parametrize("query,other,correct", [
    ("Sony WH1000XM5 negro", "Sony WH1000XM5 blanco", "Sony WH-1000XM5 negro"),
    ("Zapatillas Nike X10 talla 42", "Zapatillas Nike X10 talla 38", "Nike X10 Zapatillas talla 42"),
    ("ETB Fulgor Negro", "Fulgor Negro Sobre Individual", "Caja de Entrenador Élite Fulgor Negro"),
    ("Disco X1 512GB", "Disco X1 256GB", "Disco X1 512 GB"),
])
def test_gtin_title_includes_requested_options(query, other, correct):
    a = sh.ResearchArgs(query=query, postcode="28001", province="Madrid", resale=False, market=False)
    names, etb, *_ = sh.intent(a)
    url = "https://shop.example/" + GTIN
    for title, expected in ((other, False), (correct, True)):
        def call(tool, args):
            return dict(queries=[GTIN], pages=[page(url, GTIN, title)])
        c, = ids.check(call, [dict(url=url)], [GTIN], "", "", names, sh.ETB if etb else None)
        assert c["sources"][0]["title_terms_present"] is expected
        assert c["state"] == ("terms_present" if expected else "terms_missing")
