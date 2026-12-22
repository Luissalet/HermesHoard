"""Boarding passes and tickets kept with a trip, over the real app."""
import pytest
from fastapi.testclient import TestClient

from hermes_hoard.app import create_app

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in ("TANTALUS_OFFLINE", "PHILEAS_OFFLINE"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setenv("HOARD_HUB_URL", "http://127.0.0.1:1")
    with TestClient(create_app(tmp_path, port=5221), base_url="http://127.0.0.1:5221") as c:
        assert c.put("/api/modules/shipments", json={"enabled": True}).status_code == 200
        c.headers["Authorization"] = "Bearer " + c.app.state.token
        yield c


def call(c, tool, /, **arguments):
    answer = c.post("/api/agent/call", json={"name": tool, "arguments": arguments})
    body = answer.json()
    return body.get("result", body)


def trip(c, title="Oporto"):
    ident = call(c, "trip_create", title=title, start_date="2026-12-22", end_date="2026-12-27")["trip"]["id"]
    seg = call(c, "segment_add", trip=ident, kind="flight", number="VY8468", from_code="VLC", to_code="OPO", dep_local="2026-12-22T13:25")
    return ident, seg["segment"]["id"]


def test_a_boarding_pass_added_from_the_phone_opens_and_follows_its_flight(client, tmp_path):
    first, flight = trip(client)
    added = client.post(f"/shipments/api/trip-files?name=Embarque.pdf&segment={flight}", content=PDF, headers={"Content-Type": "application/pdf"}).json()["file"]
    opened = client.get(added["url"])
    assert opened.content == PDF and opened.headers["content-type"] == "application/pdf" and "immutable" in opened.headers["cache-control"]
    assert opened.headers["content-disposition"].startswith("inline")
    assert call(client, "trip_get", trip=first)["files"][0]["segment_id"] == flight

    second, _ = trip(client, "Lisboa")
    call(client, "trip_update", trip=first, move_segment=flight, to_trip=second)
    assert [f["name"] for f in call(client, "trip_files", trip=second)["files"]] == ["Embarque.pdf"]
    assert call(client, "trip_files", trip=first)["files"] == []


def test_a_boarding_pass_outlives_the_trip_its_flight_left(client, tmp_path):
    source = tmp_path / "embarque.pdf"
    source.write_bytes(PDF)
    first, flight = trip(client)
    second, _ = trip(client, "Lisboa")
    kept = call(client, "trip_file_add", path=str(source), segment=flight)["file"]
    call(client, "trip_update", trip=first, move_segment=flight, to_trip=second)
    gone = call(client, "trip_update", trip=first, delete=True, confirm=True)
    assert gone.get("deleted") == first, gone
    assert [f["id"] for f in call(client, "trip_files", trip=second)["files"]] == [kept["id"]]
    kept_too = call(client, "trip_update", trip=second, delete=True, keep_segments=True, confirm=True)
    assert kept_too.get("segments_kept") == 2, kept_too
    assert client.get(kept["url"]).status_code == 200, "the flight stays, and so does what it carries"


def test_a_trip_left_without_bookings_stays_while_it_keeps_a_file(client, tmp_path):
    source = tmp_path / "codigo.txt"
    source.write_text("Portal 4821", encoding="utf-8")
    flight = call(client, "segment_add", kind="flight", number="VY8468", from_code="VLC", to_code="OPO", dep_local="2026-12-22T13:25")["segment"]
    ident = flight["trip_id"]
    kept = call(client, "trip_file_add", path=str(source), trip=ident)["file"]
    call(client, "segment_delete", segment=flight["id"], confirm=True)
    assert [f["id"] for f in call(client, "trip_files", trip=ident)["files"]] == [kept["id"]]


def test_the_same_file_is_kept_once_and_merging_trips_keeps_it(client, tmp_path):
    first, _ = trip(client)
    second, _ = trip(client, "Lisboa")
    source = tmp_path / "bono.pdf"
    source.write_bytes(PDF)
    one = call(client, "trip_file_add", path=str(source), trip=first, name="Bono del hotel")["file"]
    again = call(client, "trip_file_add", path=str(source), trip=first)["file"]
    assert one["name"] == "Bono del hotel.pdf" and again["existing"] and again["id"] == one["id"]
    call(client, "trip_update", trip=second, merge_from=first, confirm=True)
    assert [f["id"] for f in call(client, "trip_files", trip=second)["files"]] == [one["id"]]
    call(client, "trip_file_delete", file=one["id"], confirm=True)
    assert client.get(one["url"]).status_code == 404


def test_programs_and_unknown_files_are_refused(client):
    ident, _ = trip(client)
    answer = client.post(f"/shipments/api/trip-files?name=x.exe&trip={ident}", content=b"MZ\x00", headers={"Content-Type": "application/octet-stream"})
    assert answer.status_code == 400
