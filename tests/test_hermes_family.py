"""Hermes in the family: what it holds and hands over, and an agent's changes waiting apart until they are kept."""
import json
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from hermes_hoard.app import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("TANTALUS_OFFLINE", "PHILEAS_OFFLINE"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setenv("HOARD_HUB_URL", "http://127.0.0.1:1")
    with TestClient(create_app(tmp_path, port=5221), base_url="http://127.0.0.1:5221") as c:
        for key in ("shipments", "products"):
            assert c.put(f"/api/modules/{key}", json={"enabled": True}).status_code == 200
        c.headers["Authorization"] = "Bearer " + c.app.state.token
        yield c


def call(c, tool, /, extra=None, **arguments):
    answer = c.post("/api/agent/call", json={"name": tool, "arguments": arguments, **(extra or {})})
    body = answer.json()
    assert answer.status_code == 200, body
    return body.get("result", body)


@pytest.fixture
def trip(client):
    ident = call(client, "trip_create", title="Oporto", start_date="2026-12-22", end_date="2026-12-27", notes="Llave en la caja.")["trip"]["id"]
    seg = call(client, "segment_add", trip=ident, kind="flight", number="VY8468", booking_ref="K7QW2M", from_code="VLC", to_code="OPO",
               dep_local="2026-12-22T13:25", seat="12C")["segment"]["id"]
    call(client, "trip_preparation_set", trip=ident, title="Descargar las tarjetas", due="2026-12-21")
    return ident, seg


def test_the_calendar_of_the_family_is_answered_with_the_one_key(client):
    today = date.today()
    ident = call(client, "trip_create", title="Oporto", start_date=today.isoformat())["trip"]["id"]
    call(client, "segment_add", trip=ident, kind="flight", number="VY8468", from_code="VLC", to_code="OPO", dep_local=f"{today}T13:25")
    days = {"from": str(today - timedelta(days=2)), "to": str(today + timedelta(days=8))}
    for module in ("shipments", "products"):
        answer = client.get(f"/{module}/api/family/agenda", params=days)
        assert answer.status_code == 200 and answer.json()["ok"], (module, answer.text)
        if module == "shipments":
            assert "VY8468" in answer.text


def test_things_previews_and_materials_of_each_kind(client, trip):
    ident, seg = trip
    ship = call(client, "shipment_add", tracking_number="1Z999AA10123456784", label="Lámpara", check_now=False)["shipment"]["id"]
    watcher = call(client, "watcher_add", name="Cafetera", url="https://www.example.com/cafetera", budget=40)
    rows = {t["kind"]: t for t in client.get("/api/family/things").json()["things"]}
    assert set(rows) == {"shipment", "trip", "segment", "target", "watcher"}
    assert rows["segment"]["project"]["uri"] == f"hoard://hermes/trip/{ident}" and "K7QW2M" in rows["segment"]["summary"]
    for row in rows.values():
        view = client.get("/api/family/things/preview", params={"uri": row["uri"]}).json()
        assert view["ok"] and view["blocks"], row
        for block in view["blocks"]:
            assert block["as"] != "facts" or all(set(i["label"]) == {"es", "en"} and i["value"] for i in block["items"]), block
        for wanted in row["formats"]:
            answer = client.get("/api/family/material", params={"uri": row["uri"], "type": wanted}).json()
            assert answer["ok"] and answer["type"] == wanted and (answer.get("text") or answer.get("json") or answer.get("url")), (row["kind"], wanted, answer)
    text = client.get("/api/family/material", params={"uri": rows["trip"]["uri"], "type": "text/markdown"}).json()["text"]
    assert "K7QW2M" in text and "Descargar las tarjetas" in text and "12C" in text
    assert client.get("/api/family/things", params={"q": "lampara"}).json()["things"][0]["uri"].endswith(ship)
    before = rows["watcher"]["revision"]
    assert client.get("/api/family/things", params={"uri": f"hoard://hermes/watcher/{watcher['watcher_id']}"}).json()["things"][0]["revision"] == before
    assert client.get("/api/family/things/preview", params={"uri": "hoard://hermes/trip/none"}).status_code == 404


def test_a_module_that_is_off_has_nothing_to_show(client, trip):
    client.put("/api/modules/shipments", json={"enabled": False})
    assert {t["kind"] for t in client.get("/api/family/things").json()["things"]} <= {"target", "watcher"}


FLIGHT = ("Confirmación de reserva\nLocalizador: ABC123\nVuelo IB3254 Madrid (MAD) - Bolonia (BLQ)\nSalida: 09/05/2027 10:00\nLlegada: 09/05/2027 12:20\n"
          "Pasajero: Marina Soler")
PARCEL = ("Tu pedido de Bazar Oriente ha salido.\nTransportista: Correos Express\nNúmero de seguimiento: 3231234567890123456789A\n"
          "Entrega prevista: 24/12/2026")


def undo(c, *ids, op):
    select = {"ids": list(ids)}
    plan = c.post("/api/agent/changes/plan", json={"select": select}).json()
    return c.post("/api/agent/changes/apply", json={"op": op, "select": select, "digest": plan["digest"]}).json()


def steps(line):
    return [(s["uri"].split("/")[3], s["op"], s["path"].split("/")[0]) for s in line["steps"]]


def changes(c):
    return c.get("/api/agent/changes").json()["changes"]


def test_what_was_pasted_goes_away_whole_and_can_be_pasted_again(client):
    who = {"agent": "hub", "session": "m1", "reason": "Guardar lo que llega"}
    for n, (tool, text, kind) in enumerate((("trip_paste", FLIGHT, "trip"), ("mail_paste", PARCEL, "shipment"))):
        got = call(client, tool, text=text, subject="Correo", extra=who)
        line = changes(client)[0]
        assert (line["tool"], steps(line)) == (tool, [(kind, "insert", "")]), got
        uri = line["steps"][0]["uri"]
        there = lambda: client.get("/api/family/things", params={"uri": uri}).json().get("things")  # noqa: E731, B023
        assert there()
        done = undo(client, line["id"], op=f"a{n}")
        assert (len(done["undone"]), done["left"], done["failed"]) == (1, [], []) and not there(), done
        undo(client, changes(client)[0]["id"], op=f"b{n}")                          # the undo is undone: it is back under its own address
        assert there()
        undo(client, changes(client)[0]["id"], op=f"c{n}")
        call(client, tool, text=text, subject="Correo", extra=who)
        assert steps(changes(client)[0]) == [(kind, "insert", "")]


def test_a_booking_that_falls_into_a_trip_leaves_the_rest_of_it(client, trip):
    ident, seg = trip
    call(client, "trip_paste", text=FLIGHT.replace("09/05/2027 10:00", "24/12/2026 10:00").replace("09/05/2027 12:20", "24/12/2026 12:20").replace("BLQ", "OPO").replace("Bolonia", "Oporto"),
         subject="Correo", trip=ident, extra={"agent": "hub", "session": "m2", "reason": "Guardar la reserva"})
    line = changes(client)[0]
    assert ("trip", "insert", "segments") in steps(line) and all(s["uri"].endswith(ident) for s in line["steps"]), line
    done = undo(client, line["id"], op="x")
    assert done["left"] == [] and [s["id"] for s in call(client, "trip_get", trip=ident)["segments"]] == [seg]


def test_changes_wait_until_kept_and_can_be_undone(client, trip):
    ident, seg = trip
    uri = f"hoard://hermes/trip/{ident}"
    pid = call(client, "proposal_open", uri=uri, request="Pon al día el viaje", extra={"agent": "faustus", "session": "s1"})["id"]
    apart = {"agent": "faustus", "session": "s1", "reason": "Lo dice el correo nuevo"}
    changed = call(client, "segment_update", segment=seg, seat="3A", gate="B4", extra=apart)
    assert changed["segment"]["seat"] == "3A" and changed["proposal"]["applied"] is False
    call(client, "trip_update", trip=ident, title="Oporto en Navidad", extra=apart)
    call(client, "trip_preparation_set", trip=ident, title="Imprimir el bono", due="2026-12-22", extra=apart)
    call(client, "segment_add", trip=ident, kind="train", number="IC 721", from_name="Porto", to_name="Coimbra", dep_local="2026-12-24T09:45", extra=apart)
    now = call(client, "trip_get", trip=ident, extra={"session": "other"})
    assert now["trip"]["title"] == "Oporto" and len(now["segments"]) == 1 and now["segments"][0]["seat"] == "12C"

    proposal = client.get(f"/api/family/proposals/{pid}").json()
    by_path = {c["path"]: c for c in proposal.get("proposal", proposal)["changes"]}
    seat, gate = by_path[f"segments/{seg}/seat"], by_path[f"segments/{seg}/gate"]
    assert seat["before"] == "12C" and seat["after"] == "3A" and seat["label"].endswith("Asiento")
    title = by_path["title"]
    task = next(c for p, c in by_path.items() if p.startswith("preparations/"))
    train = next(c for p, c in by_path.items() if p.startswith("segments/") and c["op"] == "insert")
    done = client.post(f"/api/family/proposals/{pid}/decide", json={"keep": [seat["n"], task["n"], train["n"]], "discard": [title["n"]]}).json()
    assert done["ok"] and len(done["kept"]) == 3 and not done["failed"], done
    now = call(client, "trip_get", trip=ident, extra={"session": "other"})
    kept = {s["id"]: s for s in now["segments"]}
    assert now["trip"]["title"] == "Oporto" and kept[seg]["seat"] == "3A" and not kept[seg]["gate"] and len(kept) == 2
    assert [t["title"] for t in call(client, "trip_preparations", trip=ident)["items"]] == ["Descargar las tarjetas", "Imprimir el bono"]
    back = client.post(f"/api/family/proposals/{pid}/undo", json={"changes": [seat["n"], train["n"]]}).json()
    assert back["ok"], back
    now = call(client, "trip_get", trip=ident, extra={"session": "other"})
    assert now["segments"][0]["seat"] == "12C" and len(now["segments"]) == 1


def test_a_write_that_cannot_wait_is_refused_in_propose_mode(client, trip):
    answer = client.post("/api/agent/call", json={"name": "itinerary_archive_nope", "arguments": {}, "mode": "propose"})
    assert answer.status_code == 404
    answer = client.post("/api/agent/call", json={"name": "trip_budget_set", "arguments": {"trip": trip[0]}, "mode": "propose"})
    assert answer.status_code in (404, 409)


def test_the_manifest_names_real_tools_and_arguments(client):
    from pathlib import Path

    from phileas_hoard.hoard_link import fam_materials
    manifest = json.loads((Path(__file__).resolve().parent.parent / "faustus-plugin.json").read_text(encoding="utf-8"))
    declared = fam_materials.read_declaration(manifest["x-family"], app="hermes")
    assert not declared.get("errors") and not declared.get("problems")
    assert fam_materials.check_tools(declared, client.get("/api/agent/tools").json()["tools"]) == []


def test_the_hub_is_asked_with_the_key_it_knows(tmp_path, monkeypatch):
    """Its pages reach the Hub through the package of a module, which used to show the module's own key: 401 to Ctrl K, the tray and the rest."""
    asked = []

    class Hub(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            asked.append((self.path, self.headers.get("Authorization")))
            raw = b'{"ok": true, "items": []}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Hub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in ("TANTALUS_OFFLINE", "PHILEAS_OFFLINE"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setenv("HOARD_HUB_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("HERMES_FAMILY_TOKEN_FILE", "")
    try:
        with TestClient(create_app(tmp_path, port=5221), base_url="http://127.0.0.1:5221") as c:
            for key in ("shipments", "products"):
                assert c.put(f"/api/modules/{key}", json={"enabled": True}).status_code == 200
            assert c.get("/api/family/hub/api/tray").json()["ok"] is True
            assert [who for path, who in asked if path == "/api/tray"] == ["Bearer " + c.app.state.token]
    finally:
        server.shutdown()
        server.server_close()
