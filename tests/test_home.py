"""The home page's answer, the way back from each interface and what a phone gets."""
import re
import time

import pytest
from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("TANTALUS_OFFLINE", "PHILEAS_OFFLINE"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setenv("HOARD_HUB_URL", "http://127.0.0.1:1")
    with TestClient(create_app(tmp_path, port=5221), base_url="http://127.0.0.1:5221") as c:
        c.headers["Authorization"] = "Bearer " + c.app.state.token
        yield c


def on(c, *modules):
    for key in modules:
        assert c.put(f"/api/modules/{key}", json={"enabled": True}).status_code == 200


def call(c, tool, /, **arguments):
    answer = c.post("/api/agent/call", json={"name": tool, "arguments": arguments})
    body = answer.json()
    assert answer.status_code == 200, body
    return body.get("result", body)


def test_the_board_gathers_what_needs_the_person_and_the_trip_in_hand(client):
    on(client, "shipments", "products")
    svc = client.app.state.modules["shipments"].app.state.services
    waiting = call(client, "shipment_add", tracking_number="1Z999AA10123456784", label="Tostadora", check_now=False)["shipment"]["id"]
    svc.store.update_shipment(waiting, status="available_for_pickup", pickup_place="Oficina", pickup_code="482913", pickup_deadline=time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400)))
    call(client, "shipment_add", tracking_number="JJD000390007893456", carrier="dhl", label="Auriculares", check_now=False)
    tomorrow = time.strftime("%Y-%m-%d", time.localtime(time.time() + 86400))
    trip = call(client, "trip_create", title="Oporto", start_date=tomorrow, end_date=tomorrow)["trip"]["id"]
    call(client, "segment_add", trip=trip, kind="flight", number="VY8468", booking_ref="K7QW2M", from_code="VLC", to_code="OPO", dep_local=tomorrow + "T13:25", seat="12C")
    board = client.get("/api/today/board").json()
    parcel = next(r for r in board["shipments"]["needs"] if r["reason"] == "pickup")
    assert parcel["code"] == "482913" and parcel["place"] == "Oficina" and parcel["id"] == waiting
    assert [r["title"] for r in board["shipments"]["coming"]] == ["Auriculares"]
    hand = board["shipments"]["trip"]
    assert hand["id"] == trip and hand["segments"][0]["booking_ref"] == "K7QW2M" and hand["segments"][0]["seat"] == "12C"
    assert board["counts"]["coming"] == 1 and board["products"]["state"] == "ready"
    said = call(client, "hermes_board")["shipments"]["needs"]
    row = next(r for r in said if r["reason"] == "pickup")
    assert "code" not in row and row["has_code"] is True                       # an agent asks for the code when the person does


def test_a_module_that_is_off_or_breaks_does_not_hide_the_other(client, monkeypatch):
    on(client, "shipments")
    board = client.get("/api/today/board").json()
    assert board["products"] == {"offers": [], "state": "off"} and board["shipments"]["state"] == "ready"
    svc = client.app.state.modules["shipments"].app.state.services
    monkeypatch.setattr(svc.travel, "overview", lambda **_: 1 / 0)
    on(client, "products")
    board = client.get("/api/today/board").json()
    assert board["shipments"]["state"] == "error" and board["products"]["state"] == "ready"


def test_every_page_has_its_way_back_and_asks_only_for_files_that_exist(client):
    on(client, "shipments", "products")
    mark = client.app.state.build
    for path in ("/", "/shipments/", "/products/"):
        page = client.get(path).text
        assert page.count('class="fusion-bar"') == (path != "/"), path
        parts = re.findall(r'(?:src|href)="(/[^"#?]+\.(?:js|css|png|ico))"', page)
        assert parts
        for part in parts:
            answer = client.get(part, headers={"referer": "http://127.0.0.1:5221" + path})
            assert answer.status_code == 200, part
            if path == "/" and part.endswith((".js", ".css")) and part.startswith("/static/"):
                assert f"/v-{mark}/" in part and "immutable" in answer.headers["cache-control"], part


def test_one_worker_keeps_the_pages_and_the_answers_of_the_reads(client):
    on(client, "shipments", "products")
    for scope in ("/", "/shipments/", "/products/"):
        answer = client.get(scope + "sw.js")
        assert answer.headers["service-worker-allowed"] == scope and client.app.state.build in answer.text
        assert "__MARK__" not in answer.text and "__READS__" not in answer.text
    reads = answer.text.split("const READS = new Set(")[1].split(");")[0]
    assert '"trip_get"' in reads and '"shipment_received"' not in reads


def test_every_page_carries_the_family_gestures_once(client):
    on(client, "shipments", "products")
    for path in ("/", "/shipments/", "/products/"):
        assert client.get(path).text.count("/api/family/gestures.js") == 1, path
    assert client.get("/api/family/gestures/info").json()["app"] == "hermes"
    assert client.get("/api/family/fonts/radio-canada.woff2").headers["content-type"] == "font/woff2"


def test_pages_travel_compressed_and_files_keep_their_bytes(client):
    on(client, "shipments")
    assert client.get("/", headers={"Accept-Encoding": "gzip"}).headers.get("content-encoding") == "gzip"
    trip = call(client, "trip_create", title="Oporto", start_date="2027-01-04")["trip"]["id"]
    added = client.post(f"/shipments/api/trip-files?name=nota.txt&trip={trip}", content=b"Clave del portal: 4821 " * 200, headers={"Content-Type": "text/plain"}).json()["file"]
    answer = client.get(added["url"], headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in answer.headers and len(answer.content) == added["bytes"]


def test_a_page_asked_from_a_phone_is_whole_and_compressed_once(client, monkeypatch):
    from phileas_hoard.hoard_link import fast
    monkeypatch.setattr(fast, "SMALL", 1)
    on(client, "shipments")
    page = client.get("/shipments/", headers={"accept-encoding": "gzip", "tailscale-user-login": "x"})
    assert page.headers.get("content-encoding") == "gzip" and "fusion-bar" in page.text and "</html>" in page.text


def test_the_board_asks_about_what_was_due_and_puts_the_parcel_to_collect_first(client):
    on(client, "shipments", "products")
    svc = client.app.state.modules["shipments"].app.state.services
    now, day = time.time(), lambda n: time.strftime("%Y-%m-%d", time.localtime(time.time() + n * 86400))

    def parcel(label, **fields):
        ident = svc.store.create_shipment(label=label, merchant=label, source="mail", carrier="seur", **{"status": "in_transit", "status_ts": now, "created_ts": now, **fields})["id"]
        svc.store.update_shipment(ident, last_change_ts=fields.get("status_ts") or now)
        svc.engine.recompute_eta(ident, quiet=True)
        return ident

    late = parcel("Manta", status_ts=now - 9 * 86400, shipped_ts=now - 9 * 86400, merchant_eta_from=day(-6), merchant_eta_to=day(-6))
    parcel("Taza", shipped_ts=now, merchant_eta_from=day(3), merchant_eta_to=day(5))
    parcel("Funda", status="ordered", ordered_ts=now)
    parcel("Tostadora", status="available_for_pickup", pickup_code="482913", pickup_place="Oficina")
    side = client.get("/api/today/board").json()["shipments"]
    assert [(r["title"], r["reason"]) for r in side["needs"]] == [("Tostadora", "pickup"), ("Manta", "overdue")] and side["needs"][0]["since"] == day(0)
    assert side["needs"][1]["due"] == day(-6) and side["needs"][1]["overdue"] == 6
    assert [(r["title"], r["unsent"]) for r in side["coming"]] == [("Taza", False), ("Funda", True)]
    call(client, "shipment_waiting", shipment=late)
    side = client.get("/api/today/board").json()["shipments"]
    assert [r["title"] for r in side["needs"]] == ["Tostadora"] and [r["title"] for r in side["coming"]] == ["Taza", "Manta", "Funda"]


def test_pages_found_by_a_watcher_are_told_by_its_name(client):
    on(client, "products")
    svc = client.app.state.modules["products"].app.state.services
    watcher = call(client, "watcher_add", title="Figura", url="https://www.example.com/figura")["watcher_id"]
    svc.store.add_event({"watcher_id": watcher, "type": "CANDIDATE_FOUND", "severity": "low", "status": "confirmed", "confidence": 60, "dedupe_key": "x1", "url": "https://www.example.com/a",
                         "title": "2 página(s) nueva(s) para «Figura · menos de 60 €»", "summary": "Tienda A: Figura; Tienda B: Figura", "data": {"count": 2}})
    row = next(r for r in client.get("/api/today/board").json()["products"]["offers"] if r["reason"] == "CANDIDATE_FOUND")
    assert row["title"] == "Figura · menos de 60 €" and row["count"] == 2
