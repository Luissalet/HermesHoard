"""What a phone leaves in the notebook: sent twice, in pieces, late or damaged, it ends up once and whole."""
import hashlib
import io
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from PIL.TiffImagePlugin import IFDRational

from hermes_hoard import journal as notebook
from hermes_hoard.journal import tools

TRIP = {"id": "t_1", "title": "Cáceres", "start_date": "2026-12-22", "end_date": "2026-12-26", "cancelled": False}


class Shipments:
    def __init__(self, trips=(), segments=()):
        self.tstore = SimpleNamespace(trips=lambda: list(trips), segments=lambda trip_id=None: [s for s in segments if s["trip_id"] == trip_id])

    def setting(self, key):
        return "es"


def modules(trips=(), segments=()):
    return {"shipments": SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(services=Shipments(trips, segments))), stopping=False)}


@pytest.fixture
def make(tmp_path):
    made = []

    def build(**kw):
        app = FastAPI()
        app.state.build = "test"
        own = notebook.install(app, modules(**kw), tmp_path)
        own.wake = lambda: None                                   # the tests do its work step by step
        made.append(own)
        return own, TestClient(app)
    yield build
    for own in made:
        own.close()


def jpeg(when="2026:12:23 11:05:12", offset="+01:00", place=(39.4745, -6.3706), size=(800, 600), colour=(180, 120, 60)):
    image, exif = Image.new("RGB", size, colour), Image.Exif()
    exif[0x0110] = "Test"
    inner = exif.get_ifd(0x8769)
    inner[0x9003], inner[0x9011] = when, offset
    if place:
        def angle(v):
            v = abs(v)
            return (IFDRational(int(v)), IFDRational(int(v * 60 % 60)), IFDRational(round(v * 3600 % 60 * 1000), 1000))
        gps = exif.get_ifd(0x8825)
        gps[1], gps[2], gps[3], gps[4] = "N" if place[0] >= 0 else "S", angle(place[0]), "E" if place[1] >= 0 else "W", angle(place[1])
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif, quality=92)
    return out.getvalue()


def leave(client, ident="photo_0001", data=None, local="2026-12-24T09:00:00", piece=0, **extra):
    data = jpeg() if data is None else data
    body = {"kind": "photo", "local": local, "offset": 60, "time_from": "phone", "name": "IMG_1.jpg", **extra}
    assert client.put(f"/api/journal/entries/{ident}", json=body).status_code == 200
    at, step = 0, piece or len(data)
    while True:
        answer = client.put(f"/api/journal/entries/{ident}/media", params={"offset": at, "size": len(data), "sha": hashlib.sha256(data).hexdigest(), "type": "image/jpeg"}, content=data[at:at + step]).json()
        if answer["complete"]:
            return data
        at = answer["have"]


def test_a_photo_arrives_in_pieces_and_what_it_carries_is_read(make):
    own, client = make(trips=[TRIP])
    data = leave(client, piece=2000)
    entry = client.get("/api/journal/entries/photo_0001").json()["entry"]
    assert entry["media"] == "ready" and own.store.path(own.store.entry("photo_0001")).read_bytes() == data
    assert own.work() is True
    entry = client.get("/api/journal/entries/photo_0001").json()["entry"]
    assert (entry["local"], entry["day"]) == ("2026-12-23T11:05:12", "2026-12-23")          # the camera's time, not the phone's
    assert abs(entry["lat"] - 39.4745) < 1e-4 and abs(entry["lon"] + 6.3706) < 1e-4
    assert client.get(entry["image"] + "&w=640").headers["content-type"] == "image/jpeg"
    assert client.get("/api/journal/state").json()["book"]["trip"] == {"id": "t_1", "title": "Cáceres"}


def test_a_heic_keeps_its_original_and_gets_a_copy_any_browser_shows(make):
    heif = pytest.importorskip("pillow_heif")
    if not heif.libheif_info().get("HEIF"):
        pytest.skip("this build cannot write HEIC")
    own, client = make()
    with Image.open(io.BytesIO(jpeg(size=(1200, 900)))) as plain:
        out = io.BytesIO()
        heif.from_pillow(plain).save(out, exif=plain.info["exif"])
    data = out.getvalue()
    client.put("/api/journal/entries/photo_0001", json={"kind": "photo", "local": "2026-12-24T09:00:00", "offset": 60, "time_from": "phone", "name": "IMG_1.heic"})
    assert client.put("/api/journal/entries/photo_0001/media", params={"offset": 0, "size": len(data), "sha": hashlib.sha256(data).hexdigest(), "type": "image/heic"}, content=data).json()["complete"]
    own.work()
    entry = client.get("/api/journal/entries/photo_0001").json()["entry"]
    assert entry["readable"] and (entry["width"], entry["height"], entry["local"]) == (1200, 900, "2026-12-23T11:05:12") and abs(entry["lat"] - 39.4745) < 1e-4
    with Image.open(io.BytesIO(client.get(entry["image"] + "&w=640").content)) as copy:
        assert copy.format == "JPEG" and copy.width == 640
    assert client.get("/api/journal/entries/photo_0001/file").content == data


def test_sending_again_changes_nothing_and_a_lost_answer_is_repeated(make):
    own, client = make()
    data = leave(client)
    leave(client, data=data)
    assert len(own.store.entries()) == 1 and len(list(own.store.media_dir.iterdir())) == 1
    answer = client.put("/api/journal/entries/photo_0001/media", params={"offset": 0, "size": len(data), "type": "image/jpeg"}, content=data[:10]).json()
    assert answer == {"ok": True, "have": len(data), "complete": True}


def test_a_piece_that_overlaps_or_jumps_does_not_damage_the_file(make):
    own, client = make()
    data = jpeg()
    client.put("/api/journal/entries/photo_0001", json={"kind": "photo", "local": "2026-12-23T10:00:00", "offset": 60})
    send = lambda offset, body: client.put("/api/journal/entries/photo_0001/media", params={"offset": offset, "size": len(data), "sha": hashlib.sha256(data).hexdigest(), "type": "image/jpeg"}, content=body).json()  # noqa: E731
    assert send(0, data[:1000])["have"] == 1000
    assert send(5000, data[5000:]) == {"ok": True, "have": 1000, "complete": False}              # there is a hole: it says from where
    assert client.put("/api/journal/entries/photo_0001", json={"kind": "photo", "local": "2026-12-23T10:00:00", "offset": 60}).json()["have"]["original"] == 1000
    assert send(500, data[500:])["complete"] is True
    assert own.store.path(own.store.entry("photo_0001")).read_bytes() == data


def test_a_file_that_arrives_damaged_is_asked_for_again(make):
    own, client = make()
    data = jpeg()
    client.put("/api/journal/entries/photo_0001", json={"kind": "photo", "local": "2026-12-23T10:00:00", "offset": 60})
    bad = client.put("/api/journal/entries/photo_0001/media", params={"offset": 0, "size": len(data), "sha": "0" * 64, "type": "image/jpeg"}, content=data).json()
    assert bad == {"ok": True, "have": 0, "complete": False, "damaged": True}
    assert not list(own.store.media_dir.iterdir()) and own.store.entry("photo_0001")["media"] == "waiting"


def test_the_light_copy_goes_first_and_the_original_replaces_it(make):
    own, client = make()
    original, light = jpeg(size=(1200, 900)), jpeg(size=(300, 225), place=None)
    client.put("/api/journal/entries/photo_0001", json={"kind": "photo", "local": "2026-12-23T11:05:12", "offset": 60, "time_from": "photo", "lat": 39.4, "lon": -6.3, "place_from": "photo"})
    put = lambda part, data: client.put("/api/journal/entries/photo_0001/media", params={"part": part, "offset": 0, "size": len(data), "type": "image/jpeg"}, content=data).json()  # noqa: E731
    assert put("reduced", light)["complete"]
    own.work()
    assert own.store.entry("photo_0001")["width"] == 300 and own.store.entry("photo_0001")["lat"] == 39.4
    assert put("original", original)["complete"]
    own.work()
    entry = own.store.entry("photo_0001")
    assert (entry["media"], entry["width"]) == ("ready", 1200) and len(list(own.store.media_dir.iterdir())) == 1


def test_what_was_corrected_here_is_not_undone_by_the_phone(make):
    own, client = make()
    body = {"kind": "text", "local": "2026-12-23T23:30:00", "offset": 60, "text": "La torre estava cerrada."}
    client.put("/api/journal/entries/text_00001", json=body)
    client.patch("/api/journal/entries/text_00001", json={"text": "La torre estaba cerrada.", "place": "Bujaco"})
    entry = client.put("/api/journal/entries/text_00001", json={**body, "lat": 39.47, "lon": -6.37, "place_from": "phone"}).json()["entry"]
    assert (entry["text"], entry["place"], entry["lat"]) == ("La torre estaba cerrada.", "Bujaco", 39.47)
    client.patch("/api/journal/entries/text_00001", json={"deleted": True})
    assert client.put("/api/journal/entries/text_00001", json=body).json()["gone"] is True
    assert client.get("/api/journal/days/2026-12-23").json()["entries"] == []
    client.patch("/api/journal/entries/text_00001", json={"deleted": False})
    assert len(client.get("/api/journal/days/2026-12-23").json()["entries"]) == 1


def test_small_hours_belong_to_the_day_before_and_days_go_to_their_trip(make):
    own, client = make(trips=[TRIP])
    for ident, local in (("text_00001", "2026-12-24T01:40:00"), ("text_00002", "2026-12-27T12:00:00"), ("text_00003", "2027-03-01T12:00:00")):
        client.put(f"/api/journal/entries/{ident}", json={"kind": "text", "local": local, "offset": 60, "text": "x"})
    first, second, third = (own.store.entry(f"text_0000{n}") for n in (1, 2, 3))
    assert first["day"] == "2026-12-23" and first["book_id"] == second["book_id"] != third["book_id"]      # the day after the trip is still the trip
    assert own.store.book(third["book_id"])["title"] == "Marzo de 2027"


def test_a_notebook_opened_before_the_booking_becomes_the_trips(make):
    own, client = make()
    client.put("/api/journal/entries/text_00001", json={"kind": "text", "local": "2026-12-22T12:00:00", "offset": 60, "text": "x"})
    own.trips.modules = modules(trips=[TRIP])
    client.put("/api/journal/entries/text_00002", json={"kind": "text", "local": "2026-12-23T12:00:00", "offset": 60, "text": "y"})
    books = own.store.books()
    assert [(b["title"], b["trip_id"]) for b in books] == [("Cáceres", "t_1")]


def test_what_a_disk_put_back_from_an_old_copy_lost_is_asked_for_again(make, tmp_path, capsys):
    own, client = make()
    data = leave(client)
    client.put("/api/journal/entries/text_00001", json={"kind": "text", "local": "2026-12-23T12:00:00", "offset": 60, "text": "x"})
    client.put("/api/journal/entries/text_00002", json={"kind": "text", "local": "2026-12-23T12:00:00", "offset": 60, "text": "y"})
    client.patch("/api/journal/entries/text_00002", json={"deleted": True})
    held = lambda: client.post("/api/journal/held", json={"ids": ["photo_0001", "text_00001", "text_00002", "photo_0009"]}).json()["missing"]  # noqa: E731
    assert held() == ["photo_0009"]                                          # what the person deleted is not asked for
    path = own.store.path(own.store.entry("photo_0001"))
    check = lambda: (main(["check", "--data", str(tmp_path), "--sums"]), capsys.readouterr().out)  # noqa: E731
    from hermes_hoard.journal.__main__ import main
    assert check() == (0, f"journal{os.sep}journal.db: ok\nnotebook: 2 things, 1 files whole\n")
    path.write_bytes(b"")                                                    # what a power cut leaves
    assert held() == ["photo_0001", "photo_0009"] and check()[0] == 1
    assert client.put("/api/journal/entries/photo_0001", json={"kind": "photo", "local": "2026-12-23T10:00:00", "offset": 60}).json()["media"] == "waiting"
    leave(client, data=data)
    assert held() == ["photo_0009"] and path.read_bytes() == data


def test_an_agent_leaves_a_photo_by_its_path_and_a_sentence(make, tmp_path):
    from hermes_hoard.journal import tools
    own, _ = make()
    (tmp_path / "torre.jpg").write_bytes(jpeg())
    photo = tools.call(own, "notebook_add", {"path": str(tmp_path / "torre.jpg"), "text": "La torre"})["entry"]
    assert (photo["kind"], photo["local"], photo["name"], photo["text"]) == ("photo", "2026-12-23T11:05:12", "torre.jpg", "La torre") and "lat" in photo
    note = tools.call(own, "notebook_add", {"text": "Mañana, pan.", "when": "2026-12-23T21:15", "place": "Cáceres"})["entry"]
    assert (note["local"], note["place"]) == ("2026-12-23T21:15:00", "Cáceres")
    assert [e["id"] for e in tools.call(own, "notebook_day", {"day": "2026-12-23"})["entries"]] == [photo["id"], note["id"]]


def test_a_correction_that_does_not_say_of_what_is_refused(make):
    own, _ = make(trips=[TRIP])
    with pytest.raises(HTTPException) as refused:
        tools.call(own, "notebook_set", {"text": "Otra cosa"})
    assert refused.value.status_code == 404


def test_the_address_for_the_phone_is_the_one_in_use_or_the_private_one(make, monkeypatch):
    from phileas_hoard.hoard_link import phone
    _, client = make()
    said = client.get("/api/journal/phone", headers={"host": "casa.example.net:5221", "x-forwarded-proto": "https"}).json()
    assert said["url"] == "https://casa.example.net:5221/cuaderno/" and said["qr"].startswith("<svg")
    for there, url in (({"published": True, "url": "https://casa.example.net:5221/"}, "https://casa.example.net:5221/cuaderno/"), ({"published": True, "public": True, "url": "https://x"}, ""), ({"published": False}, "")):
        monkeypatch.setattr(phone, "private_network", lambda port, there=there: there)
        assert client.get("/api/journal/phone", headers={"host": "127.0.0.1:5221"}).json()["url"] == url


def test_the_page_and_its_worker_are_served_with_the_build_in_their_addresses(make):
    _, client = make()
    assert '"/static/v-test/cuaderno/cola.js"' in client.get("/cuaderno/").text
    worker = client.get("/cuaderno/sw.js")
    assert "__MARK__" not in worker.text and 'importScripts("/static/v-test/cuaderno/cola.js")' in worker.text
    manifest = client.get("/cuaderno/manifest.webmanifest").json()
    assert manifest["share_target"]["action"] == "/cuaderno/compartir" and manifest["scope"] == "/cuaderno/"


def test_the_worker_of_the_rest_of_hermes_leaves_the_notebooks_storage_alone():
    text = (Path(notebook.__file__).parent.parent / "web" / "sw.js").read_text(encoding="utf-8")
    assert '!n.startsWith("cuaderno-")' in text.split("activate", 1)[1].split("clients.claim", 1)[0]
