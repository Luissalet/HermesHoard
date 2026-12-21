"""Hermes in the family: what it holds and hands over, and an agent's changes waiting apart until they are kept."""
import json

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
