"""The page of a day: what goes in, in whose words, and that nothing the person did not say or do ends up in it."""
import importlib.util
import json

import pytest

from hermes_hoard.journal import page, sketch, words
from test_notebook_capture import TRIP, jpeg, leave, make  # noqa: F401

DAY = "2026-12-23"
TRAIN = {"id": "g_1", "trip_id": "t_1", "kind": "train", "status": "confirmed", "number": "17902", "carrier": "Renfe", "provider": "", "from_name": "Madrid", "from_city": "Madrid", "from_country": "ES",
         "to_name": "Cáceres", "to_city": "Caceres", "to_country": "BR", "to_code": "", "from_code": "", "dep_local": "2026-12-23T10:30", "arr_local": "2026-12-23T14:12"}


def say(client, ident, text, local=f"{DAY}T11:00:00", **extra):
    client.put(f"/api/journal/entries/{ident}", json={"kind": "text", "local": local, "offset": 60, "text": text, **extra})


def picture(seed, blur=0, size=(900, 675)):
    import random

    from PIL import Image, ImageDraw, ImageFilter
    import io
    rnd, im = random.Random(seed), Image.new("RGB", size, tuple(random.Random(seed).randrange(40, 215) for _ in range(3)))
    draw = ImageDraw.Draw(im)
    for _ in range(60):
        x, y, s = rnd.randrange(size[0]), rnd.randrange(size[1]), rnd.randrange(30, 220)
        draw.rectangle((x, y, x + s, y + s // 2), fill=tuple(rnd.randrange(256) for _ in range(3)))
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=90)
    return out.getvalue()


def shots(own, client, *photos):
    for n, (seed, minute, more) in enumerate(photos):
        blur = more.pop("blur", 0)
        leave(client, f"photo_{n:04d}", picture(seed, blur, more.pop("size", (900, 675))), local=f"{DAY}T12:{minute:02d}:00", time_from="photo", **more)
    while own.work():
        pass


def test_the_page_carries_their_words_and_their_bookings(make):  # noqa: F811
    own, client = make(trips=[TRIP], segments=[TRAIN])
    say(client, "text_00001", "Migas en un bar sin nombre", lat=39.4745, lon=-6.3706)
    say(client, "text_00002", "El hotel cruje como un barco.", local=f"{DAY}T23:50:00")
    out = client.post(f"/api/journal/days/{DAY}/page", json={"do": "make"}).json()["page"]
    assert [b["text"] for b in out["doc"]["blocks"]] == ["Migas en un bar sin nombre.", "El hotel cruje como un barco."]
    assert out["title"] == "Cáceres" and out["state"] == "proposed"
    assert "Tren Renfe 17902" in out["html"] and "Madrid 10:30" in out["html"] and "Cáceres 14:12" in out["html"]
    way = own.store.page(out["book"], DAY)["doc"]["route"]
    assert [p["name"] for p in way] == ["Madrid", "Cáceres", "Cáceres"] or [p["name"] for p in way][0] == "Madrid"
    assert all(p["lon"] < 0 and p["lat"] > 39 for p in way)                      # the Cáceres of the trip, not the one in Brazil


def test_the_same_scene_goes_once_and_a_blurred_photo_stays_out(make):  # noqa: F811
    own, client = make()
    shots(own, client, (1, 0, {}), (1, 1, {"blur": 1}), (2, 10, {}), (3, 20, {}), (4, 30, {"blur": 22}), (5, 40, {}))
    client.post(f"/api/journal/days/{DAY}/page", json={"do": "make"})
    doc = own.store.pages()[0]["doc"]
    why = {r["id"]: r["why"] for r in doc["left"]}
    assert why == {"photo_0001": "same", "photo_0004": "blurred"}
    assert sorted(page.photos_in(doc)) == ["photo_0000", "photo_0002", "photo_0003", "photo_0005"]
    client.patch("/api/journal/entries/photo_0004", json={"star": True})
    client.post(f"/api/journal/days/{DAY}/page", json={"do": "make"})
    assert own.store.pages()[0]["doc"]["hero"] == "photo_0004"                    # what they mark wins


def test_many_photos_leave_the_varied_ones(make):  # noqa: F811
    own, client = make()
    shots(own, client, *[(seed, seed * 2, {}) for seed in range(16)])
    client.post(f"/api/journal/days/{DAY}/page", json={"do": "make"})
    doc = own.store.pages()[0]["doc"]
    assert 5 <= len(page.photos_in(doc)) <= 6 and {r["why"] for r in doc["left"]} == {"enough"}


def test_what_the_person_corrects_is_theirs(make):  # noqa: F811
    own, client = make()
    say(client, "text_00001", "La torre estaba cerrada.")
    shots(own, client, (1, 0, {}), (2, 30, {}))
    client.post(f"/api/journal/days/{DAY}/page", json={"do": "make"})
    client.patch(f"/api/journal/days/{DAY}/page", json={"title": "El gato de Bujaco"})
    client.patch(f"/api/journal/days/{DAY}/page", json={"block": "p1", "text": "La torre estaba cerrada.\n\nEl gato, no."})
    other = next(i for i in ("photo_0000", "photo_0001") if i != own.store.pages()[0]["doc"]["hero"])
    out = client.patch(f"/api/journal/days/{DAY}/page", json={"photo": other, "remove": True}).json()["page"]
    assert [b.get("text") for b in out["doc"]["blocks"]] == ["La torre estaba cerrada.", "El gato, no."]
    say(client, "text_00002", "Cena en la plaza.", local=f"{DAY}T21:00:00")          # it arrives later
    out = client.get(f"/api/journal/days/{DAY}").json()["page"]
    assert out["title"] == "El gato de Bujaco" and out["fresh"] == {"photos": [], "notes": ["text_00002"]}
    out = client.post(f"/api/journal/days/{DAY}/page", json={"do": "add"}).json()["page"]
    assert [b.get("text") for b in out["doc"]["blocks"]] == ["La torre estaba cerrada.", "El gato, no.", "Cena en la plaza."] and out["fresh"] is None
    again = client.post(f"/api/journal/days/{DAY}/page", json={"do": "another"}).json()["page"]
    assert again["title"] == "El gato de Bujaco" and other not in json.dumps(again["doc"]["blocks"])
    for _ in range(5):
        out = client.post(f"/api/journal/days/{DAY}/page", json={"do": "undo"}).json()["page"]
    assert out["title"] != "El gato de Bujaco" and out["back"] == 0


def test_the_night_prepares_what_is_missing_and_respects_what_was_decided(make):  # noqa: F811
    own, client = make()
    say(client, "text_00001", "Uno.")
    from datetime import datetime, timedelta, timezone
    at = lambda day, hour: datetime.fromisoformat(f"{day}T{hour}:00").replace(tzinfo=timezone(timedelta(hours=1))).timestamp()  # noqa: E731
    own.pages.no_model_until = 9e12
    own.clock = own.store.clock = lambda: at(DAY, "18:00")
    own.store.db.execute("UPDATE entries SET created_ts = ?", (at(DAY, "11:00"),))
    own.pages.nightly()
    assert own.store.pages() == []                                                # the day is not over
    own.clock = own.store.clock = lambda: at(DAY, "22:40")
    told = []
    own.on_page.append(lambda book, made: told.append((made["day"], made["state"])))
    own.pages.nightly()
    assert told == [(DAY, "proposed")] and own.store.pages()[0]["doc"]["blocks"][0]["text"] == "Uno."
    say(client, "text_00002", "Dos.", local=f"{DAY}T23:10:00")
    own.store.db.execute("UPDATE entries SET created_ts = ?", (at(DAY, "22:00"),))
    own.pages.nightly()
    assert "Dos." in json.dumps(own.store.pages()[0]["doc"])                      # untouched, it follows the day
    client.post(f"/api/journal/days/{DAY}/page", json={"do": "keep"})
    say(client, "text_00003", "Tres.", local=f"{DAY}T23:20:00")
    own.store.db.execute("UPDATE entries SET created_ts = ?", (at(DAY, "22:00"),))
    own.pages.nightly()
    assert "Tres." not in json.dumps(own.store.pages()[0]["doc"]) and own.store.pages()[0]["state"] == "kept"


SAID = ["Eh, bueno, pues el tren ha salido con veinte minutos de retraso. El señor de al lado se ha dormido antes de Leganés y y lleva la cabeza en mi hombro.",
        "La torre de Bujaco estaba cerrada, así que hemos subido por la muralla. Un gato dormía en la puerta."]


def test_a_recording_loses_its_stammers_and_nothing_else():
    assert words.clean(SAID[0], spoken=True) == "El tren ha salido con veinte minutos de retraso. El señor de al lado se ha dormido antes de Leganés y lleva la cabeza en mi hombro."
    assert words.clean("bueno, me voy", spoken=False) == "Bueno, me voy."          # what is typed stays as typed


@pytest.mark.parametrize("text, verdict", [
    ("El tren ha salido con veinte minutos de retraso y el señor de al lado se ha dormido antes de Leganés, con la cabeza en mi hombro. La torre de Bujaco estaba cerrada, así que hemos subido por la muralla. Un gato dormía en la puerta.", ""),
    ("El tren ha salido con 20 minutos de retraso. El señor de al lado se ha dormido antes de Leganés y lleva la cabeza en mi hombro. La torre de Bujaco estaba cerrada: hemos subido por la muralla. Un gato dormía en la puerta.", ""),
    ("El tren ha salido con treinta y cinco minutos de retraso, 35. El señor se ha dormido.", "number"),
    ("El tren ha salido con veinte minutos de retraso hacia Mérida. El señor de al lado se ha dormido antes de Leganés.", "name"),
    ("El tren ha salido con veinte minutos de retraso, bajo una lluvia melancólica que presagiaba aventuras inolvidables. El señor de al lado se ha dormido antes de Leganés y lleva la cabeza en mi hombro.", "added"),
    ("El tren ha salido con retraso.", "left out"),
])
def test_what_a_model_adds_or_loses_is_noticed(text, verdict):
    found = words.faithful(text, [words.clean(s, spoken=True) for s in SAID])
    assert found.startswith(verdict) and bool(found) == bool(verdict), found


def test_a_model_that_invents_is_answered_with_their_own_words(make):  # noqa: F811
    own, client = make()
    say(client, "text_00001", "La torre estaba cerrada y hemos subido por la muralla.", local=f"{DAY}T11:00:00")
    say(client, "text_00002", "Un gato dormía en la puerta. Un gato gris dormía allí, en la puerta.", local=f"{DAY}T17:00:00")
    client.post(f"/api/journal/days/{DAY}/page", json={"do": "make"})
    own.pages._ask = lambda messages, schema: {"paragraphs": [{"from": ["n1"], "text": "Una torre medieval majestuosa nos cerró sus puertas centenarias."}, {"from": ["n2"], "text": "Un gato gris dormía allí, en la puerta."}]}
    out = client.post(f"/api/journal/days/{DAY}/page", json={"do": "tidy"}).json()["page"]
    assert [b["text"] for b in out["doc"]["blocks"]] == ["La torre estaba cerrada y hemos subido por la muralla.", "Un gato gris dormía allí, en la puerta."]
    assert out["tidied"]["refused"] and out["versions"] == ["said", "model"]
    out = client.post(f"/api/journal/days/{DAY}/page", json={"do": "said"}).json()["page"]
    assert "Un gato dormía en la puerta. Un gato gris" in out["doc"]["blocks"][1]["text"]


def test_the_map_is_drawn_here_and_says_the_names(make):  # noqa: F811
    own, _ = make()
    way = [{"lat": 39.4745, "lon": -6.3706, "name": "Cáceres"}, {"lat": 39.4606, "lon": -5.8813, "name": "Trujillo"}]
    svg = sketch.draw(own.pages.places, way)
    assert svg.startswith("<svg") and "Cáceres" in svg and "Trujillo" in svg and "km</text>" in svg and "http" not in svg.replace("http://www.w3.org/2000/svg", "")
    assert sketch.draw(own.pages.places, []) == ""


def test_the_notebook_goes_out_whole(make, tmp_path):  # noqa: F811
    own, client = make(trips=[TRIP], segments=[TRAIN])
    say(client, "text_00001", "Migas en un bar sin nombre.", lat=39.4745, lon=-6.3706)
    shots(own, client, (1, 0, {"text": "la plaza"}), (2, 20, {"size": (600, 800)}))
    client.post(f"/api/journal/days/{DAY}/page", json={"do": "make"})
    book = own.store.books()[0]
    out = client.post(f"/api/journal/books/{book['id']}/export", json={"format": "web"}).json()
    import zipfile
    names = zipfile.ZipFile(out["path"]).namelist()
    assert {"caceres/index.html", "caceres/texto.md", "caceres/letras/literata.woff2"} <= set(names) and sum(n.startswith("caceres/fotos/") for n in names) >= 2
    html = zipfile.ZipFile(out["path"]).read("caceres/index.html").decode()
    assert "Migas en un bar sin nombre." in html and "La plaza" in html and "/api/" not in html
    if importlib.util.find_spec("typst"):
        out = client.post(f"/api/journal/books/{book['id']}/export", json={"format": "pdf"}).json()
        assert out["name"] == "caceres.pdf" and client.get(out["url"]).content.startswith(b"%PDF")


def test_a_trip_makes_its_book_with_every_day_of_it(make):  # noqa: F811
    from hermes_hoard.journal import tools

    own, client = make(trips=[TRIP], segments=[TRAIN])
    bare = own.books.of_trip(TRIP["id"])                                           # nobody has written anything: its bookings are the book
    assert [p["day"] for p in bare["pages"]] == [DAY] and "Tren Renfe 17902" in own.books.markdown(bare) and not own.store.books()
    assert bare["pages"][0]["doc"]["blocks"][0]["text"] == "Tren Renfe 17902, Madrid 10:30, Cáceres 14:12."
    say(client, "text_00001", "Migas en un bar sin nombre.", lat=39.4745, lon=-6.3706)
    say(client, "text_00002", "Subimos a la torre.", local="2026-12-24T10:00:00")
    client.post(f"/api/journal/days/{DAY}/page", json={"do": "make"})
    client.post(f"/api/journal/days/{DAY}/page", json={"do": "keep"})
    whole = own.books.of_trip(TRIP["id"])
    assert [p["day"] for p in whole["pages"]] == [DAY, "2026-12-24"] and len(own.store.pages()) == 1            # the other day is composed, not stored
    out = tools.call(own, "notebook_export", {"trip": TRIP["id"], "format": "markdown"})
    text = open(out["path"], encoding="utf-8").read()
    assert out["days"] == 2 and out["title"] == whole["title"] and "Subimos a la torre." in text and "Migas en un bar sin nombre." in text
    if importlib.util.find_spec("typst"):
        assert tools.call(own, "notebook_export", {"trip": TRIP["id"], "format": "pdf"})["pages"] >= 3
    with pytest.raises(Exception, match="no_trip"):
        own.books.of_trip("t_none")


FLIGHT = {**TRAIN, "id": "g_2", "kind": "flight", "number": "AL 1121", "carrier": "", "from_name": "Porto", "from_city": "Porto", "from_country": "PT", "from_code": "OPO", "to_name": "Valencia", "to_city": "Valencia",
          "to_country": "ES", "to_code": "VLC", "dep_local": "2026-12-25T20:15", "arr_local": "2026-12-25T22:55"}


def test_days_with_only_bookings_share_a_page_and_an_airport_is_that_of_the_city(make):  # noqa: F811
    own, _ = make(trips=[TRIP], segments=[TRAIN, FLIGHT, {**TRAIN, "id": "g_3", "kind": "lodging", "provider": "Casa do Farol", "dep_local": "2026-12-24T15:00", "arr_local": "2026-12-25T11:00"}])
    pages = own.books.of_trip(TRIP["id"])["pages"]
    assert len(pages) == 1 and pages[0]["label"] == "23 a 25 de diciembre de 2026" and len(pages[0]["doc"]["blocks"]) == 3
    assert pages[0]["doc"]["blocks"][2]["text"].startswith("Viernes 25 de diciembre. Casa do Farol, salida 11:00. Vuelo AL 1121")
    end = pages[0]["doc"]["route"][-1]
    assert end["name"] in ("Valencia", "València") and abs(end["lat"] - 39.47) < 0.3 and abs(end["lon"] + 0.38) < 0.4           # not the village near A Coruña
