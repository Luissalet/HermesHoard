import hashlib

import pytest

from legacy_tests.tantalus_hoard.conftest import no_family_hub, tool
from legacy_tests.tantalus_hoard.test_radar import radar_svc
from tantalus_hoard import web_table
from tantalus_hoard.errors import TantalusError

URL = "https://data.example/file.csv"
TEXT = 'Group\tValue\n東京\t.70\n"Line\nbreak"\t2.1\n東京\t-0.1\n東京\t.70\n'


def fake(text=TEXT, **changes):
    p = dict(url=URL, final_url=URL, state="readable", text_length=len(text), document_format="csv",
             snapshot="a"*64, file_sha256="b"*64, text_sha256=hashlib.sha256(text.encode()).hexdigest(),
             table=dict(count=5, columns=2))
    p.update(changes)
    def call(app, name, req, timeout):
        assert app=="magellan" and req["url"]==URL
        if name=="magellan_table":
            return dict(ok=True, result=dict(capture=p))
        assert req["revision"]==p["snapshot"] and name=="magellan_read"
        start = req["text_offset"]
        return dict(ok=True, result=dict(p, text_offset=start, text=text[start:start+48000]))
    return call


def test_table(radar_svc, monkeypatch):
    monkeypatch.setattr(web_table.family, "call", fake())
    result = tool(radar_svc, "web_table", url=URL, separator="csv", header=True, filter_column=1,
                  equals="東京", measure_column=2, offset=1)
    assert result["statistics"] == dict(column=2, sum="1.30", mean="0.433333333333",
        minimum=dict(value="-0.1", number=4, offset=1), maximum=dict(value="0.70",number=2,offset=0))
    assert result["header"]==["Group","Value"] and result["matched"]==3
    assert [r["number"] for r in result["rows"]]==[4,5]
    second = tool(radar_svc,"web_table",url=URL,snapshot=result["snapshot"],column=2)
    assert TEXT[second["rows"][2]["start"]:second["rows"][2]["end"]]=='"Line\nbreak"\t2.1'
    assert second["rows"][1]["cells"]==[".70"]


@pytest.mark.parametrize("changes", [dict(text_sha256="f"*64),dict(table=dict(count=4,columns=2)),
    dict(state="blocked"),dict(source_truncated=True),dict(final_url="https://else.example"),
    dict(table=dict(count=5,columns=2,partial=True)),dict(file_sha256=""),dict(document_format="tsv")])
def test_bad_table(radar_svc,monkeypatch,changes):
    monkeypatch.setattr(web_table.family, "call", fake(**changes))
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_table",url=URL,separator="csv")


@pytest.mark.parametrize("options", [dict(measure_column=2),dict(measure_column=3),dict(column=3),
    dict(snapshot="a"*64),dict(equals="x"),dict(filter_column=2),dict(include_domains=["other.example"])])
def test_invalid_table_args(radar_svc,monkeypatch,options):
    monkeypatch.setattr(web_table.family, "call", fake())
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_table",url=URL,separator="csv",**options)


def test_late_non_decimal(radar_svc,monkeypatch):
    text = "a\t10\n"*10000+"a\t1,5\n"
    monkeypatch.setattr(web_table.family,"call",fake(text,table=dict(count=10001,columns=2)))
    with pytest.raises(TantalusError, match="10001"):
        tool(radar_svc,"web_table",url=URL,separator="csv",measure_column=2)
    r = tool(radar_svc,"web_table",url=URL,separator="csv",filter_column=1,equals="b",measure_column=2)
    assert r["matched"]==0 and "statistics" not in r

def test_json_table(radar_svc, monkeypatch):
    s='a\tb\n"""ES"""\t12\nnull\t2\n\t3\n'
    response=fake(s,document_format="json",table=dict(count=4,columns=2,header_rows=1,json_pointer="/1"))
    def call(app, name, request, timeout):
        if name=="magellan_table" and "revision" not in request:
            assert request["target"]=="/1"
        return response(app,name,request,timeout)
    monkeypatch.setattr(web_table.family,"call",call)
    result=tool(radar_svc,"web_table",url=URL,separator="json",json_pointer="/1",measure_column=2,filter_column=1,equals='"ES"')
    assert result["statistics"]["sum"]=="12" and result["json_pointer"]=="/1" and result["header"]==["a","b"]
    second=tool(radar_svc,"web_table",url=URL,snapshot=result["snapshot"],measure_column=2,filter_column=1,equals="")
    assert second["statistics"]["sum"]=="3" and second["excluded_header"]
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_table",url=URL,snapshot=result["snapshot"],json_pointer="/1")


@pytest.mark.parametrize("pointer", ["abc","/bad~", "/bad~2", "/"*21, "/"+"字"*175])
def test_bad_pointer(radar_svc,monkeypatch,pointer):
    monkeypatch.setattr(web_table.family,"call",lambda *a,**kw:pytest.fail("unexpected request"))
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_table",url=URL,separator="json",json_pointer=pointer)


def test_pointer_mismatch(radar_svc, monkeypatch):
    monkeypatch.setattr(web_table.family,"call",fake("x\n1\n",document_format="json",table=dict(count=2,columns=1,header_rows=1,json_pointer="/a")))
    with pytest.raises(TantalusError):
        tool(radar_svc,"web_table",url=URL,separator="json",json_pointer="/b")
    assert tool(radar_svc,"web_table",url=URL,separator="json",json_pointer="/a")["matched"]==1
