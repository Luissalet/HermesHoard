"""Open by URI, «related across the family» and «family links» in both modules: the manifest against the Hub's own
resolver, the interface routes, the question built from the stored record (never from the page), the imposed personal
scope and the refusal of anything that is not a record. The memory is a fake (no hub); every record is invented."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hermes_hoard.app import create_app

ROOT = Path(__file__).resolve().parent.parent
HUB = Path(os.environ.get("HOARD_HUB_DIR") or ROOT.parent / "Hoard Hub")
PAGE_TEXT = "Zenobia Quarteroni zenobia@correo.invalid Calle Inventada 7 1Z999AA10123456784 149,90 EUR"

# (uri, path expected under the app's address)
CASES = [
    ("hoard://hermes/shipment/s_7f3a", "/shipments/#/envio/s_7f3a?from=family"),
    ("hoard://hermes/trip/t_41", "/shipments/#/viaje/t_41?from=family"),
    ("hoard://hermes/watcher/w_9", "/products/#/watchers/w_9?from=family"),
    ("hoard://hermes/target/tg%20x", "/products/#/target/tg%20x?from=family"),
    ("hoard://hermes/shipment/s_7f3a#page:2", "/shipments/#/envio/s_7f3a?from=family"),
    ("hoard://hermes/shipment/s_7f3a#line%3Aa%2Fb%20%26%20c",
     "/shipments/#/envio/s_7f3a?from=family&panel=purchase-lines&line=a%2Fb%20%26%20c&activity=1"),
]
CASES += [
    ("hoard://hermes/segment/g_1", "/shipments/#/tramo/g_1?from=family"),
    ("hoard://hermes/segment/g_1#departure-plan", "/shipments/#/tramo/g_1?from=family&panel=departure-plan"),
]
NOT_LINKED = ["hoard://hermes/deal/3"]

RESOLVER = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from hoard_link.hub.open_uri import declared_patterns, resolve
data = json.loads(sys.stdin.read())
family = data["manifest"].get("x-family") or {}
patterns, errors = declared_patterns(family)
apps = [{"id": data["manifest"]["id"], "name": data["manifest"]["name"], "url": "http://app.test", "state": "running",
         "launchable": True, "family": family}]
print(json.dumps({"patterns": len(patterns), "errors": errors,
                  "results": [resolve(c, None, apps) for c in data["cases"]]}))
"""


def _manifest() -> dict:
    return json.loads((ROOT / "faustus-plugin.json").read_text(encoding="utf-8"))


def _hub_resolve(tmp_path: Path, cases: list) -> dict:
    python = next((HUB / rel for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe",
                                         "venv/bin/python") if (HUB / rel).is_file()), None)
    if python is None or not (HUB / "hoard_link" / "hub" / "open_uri.py").is_file():
        pytest.skip("the Hub repository (with its venv) is not next to this one; set HOARD_HUB_DIR")
    script = tmp_path / "resolve_with_hub.py"
    script.write_text(RESOLVER, encoding="utf-8")
    out = subprocess.run([str(python), str(script), str(HUB)], input=json.dumps({"manifest": _manifest(), "cases": cases}),
                         capture_output=True, text=True, timeout=120, cwd=str(tmp_path))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_open_patterns_are_valid_for_the_hub(tmp_path):
    declared = _manifest()["x-family"]["open"]
    answer = _hub_resolve(tmp_path, [])
    assert answer["errors"] == [] and answer["patterns"] == len(declared) == 7


def test_each_uri_opens_the_exact_page(tmp_path):
    results = _hub_resolve(tmp_path, [u for u, _ in CASES] + NOT_LINKED)["results"]
    for (uri, path), res in zip(CASES, results):
        assert res["ok"] and res["exact"], (uri, res)
        assert res["url"] == "http://app.test" + path, (uri, res["url"])
    for uri, res in zip(NOT_LINKED, results[len(CASES):]):
        assert res["exact"] is False and res["url"] == "http://app.test/", uri


def test_the_routes_exist_in_the_interfaces():
    shipments = (ROOT / "ui" / "phileas_hoard" / "client" / "src" / "App.jsx").read_text(encoding="utf-8")
    assert re.search(r'path: "envio", component: Detalle', shipments) and re.search(r'path: "viaje", component: Viaje', shipments)
    products = (ROOT / "ui" / "tantalus_hoard" / "client" / "src" / "App.jsx").read_text(encoding="utf-8")
    assert re.search(r'path: "watchers"', products) and re.search(r'path: "target", component: Target', products)
    watchers = (ROOT / "ui" / "tantalus_hoard" / "client" / "src" / "pages" / "Watchers.jsx").read_text(encoding="utf-8")
    assert "return <WatcherDetail" in watchers
    for module, base in (("phileas_hoard", "/shipments/"), ("tantalus_hoard", "/products/")):
        config = (ROOT / "ui" / module / "vite.config.js").read_text(encoding="utf-8")
        assert f'base: "{base}"' in config


def test_the_shipped_pages_mount_the_element():
    for package in ("phileas_hoard", "tantalus_hoard"):
        bundles = list((ROOT / package / "static" / "assets").glob("index-*.js"))
        assert bundles, package
        text = "".join(b.read_text(encoding="utf-8") for b in bundles)
        assert "hoard-related" in text and "hoard://hermes/" in text, package
    products = "".join(b.read_text(encoding="utf-8") for b in (ROOT / "tantalus_hoard" / "static" / "assets").glob("index-*.js"))
    assert "uri-links.js" in products


# ---- the routes, through the host ------------------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for key in ("TANTALUS_OFFLINE", "PHILEAS_OFFLINE"):
        monkeypatch.setenv(key, "1")
    for key in ("TANTALUS_BROWSER", "PHILEAS_BROWSER", "HOARD_EVENTS"):
        monkeypatch.setenv(key, "0")
    monkeypatch.setenv("HOARD_HUB_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("HOARD_FAUSTUS_URL", "http://127.0.0.1:1")


def hit(uri, title, scope=None):
    return {"uri": uri, "title": title, "kind": uri.split("/")[3], "by_app": uri.split("/")[2], "snippet": "An invented passage",
            "scope": scope or {"sphere": "personal", "project": None, "world": None}, "score": 0.5, "source": {}}


HITS = [hit("hoard://links/link/l1", "Review of the invented desk lamp"),
        hit("hoard://hermes/shipment/other", "Another parcel of this app"),
        hit("hoard://phileas/shipment/old", "The same app under its module's name"),
        hit("hoard://tantalus/watcher/old", "The other module"),
        hit("hoard://talos/minutes/m1", "Work meeting", scope={"sphere": "work"})]


def fake_memory(monkeypatch, package):
    fam_related = __import__(package + ".hoard_link.fam_related", fromlist=["x"])
    calls = []

    def recall(query, scope=None, **kw):
        calls.append({"query": query, "scope": scope, **kw})
        return {"ok": True, "result": {"hits": HITS}}

    monkeypatch.setattr(fam_related._know, "recall", recall)
    monkeypatch.setattr(fam_related, "_apps", lambda timeout: {"links": {"name": "Links Hoard", "url": "http://127.0.0.1:9"}})
    fam_related.forget()
    return calls


@pytest.fixture
def host(tmp_path):
    app = create_app(tmp_path, port=5221)
    with TestClient(app, base_url="http://127.0.0.1:5221") as c:
        c.host_app = app
        yield c


def enable(host, module):
    assert host.put(f"/api/modules/{module}", json={"enabled": True}).status_code == 200
    return host.host_app.state.modules[module].app.state.services


def test_shipment_question_comes_from_the_record_and_carries_no_identifier(host, monkeypatch):
    svc = enable(host, "shipments")
    calls = fake_memory(monkeypatch, "phileas_hoard")
    from phileas_hoard import family_related
    row = svc.store.create_shipment(tracking_number="1Z999AA10123456784", carrier="ups", label="Desk lamp Aurora order ZX81-0042",
                                    merchant="Lumen Invented Shop", order_ref="ZX81-0042", notes="Leave with zenobia@correo.invalid",
                                    pickup_code="778812", last_location="Calle Inventada 7", price=149.9, currency="EUR")
    uri = family_related.item_uri("shipment", row["id"])
    r = host.get("/shipments/api/family/related", params={"uri": uri, "title": "Page title ignored", "text": PAGE_TEXT, "scope": "work"})
    body = r.json()
    assert r.status_code == 200 and body["ok"] is True and r.headers["cache-control"] == "no-store"
    [call] = calls
    query = call["query"].lower()
    assert query.startswith("desk lamp aurora") and "lumen" not in query
    for secret in ("1z999aa10123456784", "zx81", "0042", "zenobia", "correo.invalid", "@", "778812", "inventada", "149", "ignored", "ups"):
        assert secret not in query, secret
    assert call["scope"] == {"sphere": "personal"}                      # whatever the page asked
    assert [item["uri"] for item in body["items"]] == ["hoard://links/link/l1"]   # not this app, its modules or another sphere
    # the module's older spelling of the same record is the same record: the same question, answered from the cache
    again = host.get("/shipments/api/family/related", params={"uri": f"hoard://phileas/shipment/{row['id']}"}).json()
    assert again["ok"] is True and len(calls) == 1


def test_trip_question_is_only_its_title(host, monkeypatch):
    svc = enable(host, "shipments")
    calls = fake_memory(monkeypatch, "phileas_hoard")
    from phileas_hoard import family_related
    trip = svc.tstore.create_trip(title="Invented science fair", destination="Porto", notes="Passport X1234567 in the blue bag")
    r = host.get("/shipments/api/family/related", params={"uri": family_related.item_uri("trip", trip["id"]), "text": PAGE_TEXT})
    assert r.status_code == 200 and r.json()["ok"] is True
    [call] = calls
    query = call["query"].lower()
    assert query.startswith("invented science fair") and "porto" not in query
    for secret in ("passport", "x1234567", "blue", "zenobia"):
        assert secret not in query, secret


def test_products_question_is_only_the_name(host, monkeypatch):
    svc = enable(host, "products")
    calls = fake_memory(monkeypatch, "tantalus_hoard")
    from tantalus_hoard import family_related
    watcher = svc.store.create_watcher(name="Aurora desk lamp under 120 EUR", mode="availability",
                                       config={"max_price": 120, "notes": "gift for Zenobia", "source_ref": "hoard://people/gift/12"})
    target = svc.store.create_target(watcher["id"], "https://shop.invalid/p/8412345678905?ref=zenobia", label="Aurora desk lamp",
                                     retailer="Lumen Invented Shop", ean="8412345678905", price_threshold=99.5)
    r = host.get("/products/api/family/related", params={"uri": family_related.item_uri("watcher", watcher["id"]), "text": PAGE_TEXT})
    assert r.status_code == 200 and r.json()["ok"] is True
    r = host.get("/products/api/family/related", params={"uri": family_related.item_uri("target", target["id"]), "title": "ignored"})
    assert r.status_code == 200 and r.json()["ok"] is True
    first, second = calls
    assert first["query"].lower().startswith("aurora desk lamp under")
    assert second["query"].lower().startswith("aurora desk lamp") and "lumen" not in second["query"].lower()
    for call in calls:
        query = call["query"].lower()
        for secret in ("120", "99", "eur", "8412345678905", "shop.invalid", "zenobia", "gift", "people", "ignored"):
            assert secret not in query, (secret, query)
        assert call["scope"] == {"sphere": "personal"}


@pytest.mark.parametrize("module,package,uris", [
    ("shipments", "phileas_hoard", ["hoard://hermes/shipment/nope", "hoard://hermes/watcher/w1", "hoard://kafka/document/7", "", "not a uri"]),
    ("products", "tantalus_hoard", ["hoard://hermes/target/nope", "hoard://hermes/shipment/s1", "hoard://links/link/3", ""]),
])
def test_anything_that_is_not_a_record_is_refused_without_asking(host, monkeypatch, module, package, uris):
    enable(host, module)
    calls = fake_memory(monkeypatch, package)
    for uri in uris:
        r = host.get(f"/{module}/api/family/related", params={"uri": uri, "title": "A page title", "text": PAGE_TEXT})
        assert r.status_code == 200 and r.json()["reason"] == "declined" and r.json()["items"] == [], uri
    assert calls == []


@pytest.mark.parametrize("module", ["shipments", "products"])
def test_shared_routes_are_served_under_the_module(host, module):
    enable(host, module)
    for path, mark in (("related.js", "hoard-related"), ("uri-links.js", "hoard-links")):
        script = host.get(f"/{module}/api/family/{path}")
        assert script.status_code == 200 and "javascript" in script.headers["content-type"] and mark in script.text, path
    assert host.get(f"/{module}/api/family/open", params={"uri": "nonsense"}).status_code == 400
    assert host.put(f"/api/modules/{module}", json={"enabled": False}).status_code == 200
    assert host.get(f"/{module}/api/family/related", params={"uri": "hoard://hermes/shipment/x"}).status_code == 409


def test_scrub_cuts_addresses_and_identifiers():
    from phileas_hoard import family_related as shipments
    from tantalus_hoard import family_related as products
    assert shipments.scrub("Desk lamp ZX81-0042 for zenobia@correo.invalid https://shop.invalid/x 600123456") == "Desk lamp for"
    assert shipments.scrub("Order 1Z999AA1 lamp", {"tracking_number": "1Z999AA1"}) == "Order lamp"
    assert products.scrub("Aurora RX9070XT 149,90 € 8412345678905 www.shop.invalid") == "Aurora RX9070XT"
    assert shipments.parse_uri("hoard://hermes/shipment/a%20b") == ("shipment", "a b")
    assert shipments.parse_uri("hoard://hermes/watcher/w") is None and products.parse_uri("hoard://tantalus/watcher/w") == ("watcher", "w")



def test_archived_and_untitled_shipments_do_not_ask_the_memory(host, monkeypatch):
    svc = enable(host, "shipments")
    calls = fake_memory(monkeypatch, "phileas_hoard")
    for row in (svc.store.create_shipment(label="Fictional lamp", archived=True),
                svc.store.create_shipment(merchant="Fictional shop")):
        result = host.get("/shipments/api/family/related", params={"uri": f"hoard://hermes/shipment/{row['id']}"}).json()
        assert result["reason"] == "declined"
    assert not calls


def test_segment_address_and_detail_use_the_same_id(host):
    svc = enable(host, "shipments")
    trip = svc.tstore.create_trip(title="Synthetic itinerary")
    segment = svc.tstore.create_segment(trip_id=trip["id"], kind="rail", from_name="Station One",
                                        to_name="Station Two", start_date="2030-01-02")
    reply = host.post("/shipments/api/ui/call", json={"name": "segment_get", "arguments": {"segment": segment["id"]}})
    assert reply.status_code == 200, reply.json()
    body = reply.json()
    assert body["uri"] == f"hoard://hermes/segment/{segment['id']}"
    assert body["segment"]["id"] == segment["id"] and body["trip"]["id"] == trip["id"]
    absent = host.post("/shipments/api/ui/call", json={"name": "segment_get", "arguments": {"segment": "missing"}})
    assert absent.status_code == 404 and absent.json()["code"] == "not_found"
