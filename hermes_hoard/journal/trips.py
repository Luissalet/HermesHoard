"""What the trips module knows about a day: its trip and its bookings. With the module off there is simply nothing."""
from __future__ import annotations

from datetime import date, datetime

from phileas_hoard.travel import airports
from phileas_hoard.travel.model import CANCELLED

from .words import plain

NAMES = {"es": {"flight": "Vuelo", "train": "Tren", "bus": "Autobús", "ferry": "Barco", "car": "Coche", "lodging": "Alojamiento", "event": "Reserva"},
         "en": {"flight": "Flight", "train": "Train", "bus": "Bus", "ferry": "Ferry", "car": "Car", "lodging": "Stay", "event": "Booking"}}
WORDS = {"es": {"in": "entrada", "out": "salida", "to": "a", "night": "noche"}, "en": {"in": "check-in", "out": "check-out", "to": "to", "night": "night"}}


def hour(value):
    return value[11:16] if value and "T" in value else ""


class Trips:
    def __init__(self, modules):
        self.modules = modules

    def service(self):
        module = self.modules.get("shipments")
        app = getattr(module, "app", None)
        return None if app is None or getattr(module, "stopping", False) else getattr(app.state, "services", None)

    def lang(self):
        svc = self.service()
        try:
            return "en" if svc is not None and svc.setting("ui.language") == "en" else "es"
        except Exception:  # noqa: BLE001
            return "es"

    def all(self):
        svc = self.service()
        if svc is None:
            return []
        try:
            return [t for t in svc.tstore.trips() if not t.get("cancelled") and t.get("start_date")]
        except Exception:  # noqa: BLE001 - the notebook goes on without them
            return []

    def segments(self, trip_id):
        svc = self.service()
        if svc is None or not trip_id:
            return []
        try:
            return [s for s in svc.tstore.segments(trip_id=trip_id) if s["status"] != CANCELLED]
        except Exception:  # noqa: BLE001
            return []

    @staticmethod
    def place(segment, side, lang):
        city, name = segment.get(side + "_city") or "", segment.get(side + "_name") or ""
        if city and plain(name) == plain(city):
            return name                                             # the same town, with the accents the table leaves out
        return (airports.city_name(city, lang) if city else "") or name or segment.get(side + "_code") or ""

    def bookings(self, trip_id, day, lang="es"):
        """The bookings that touch a day, in order, as short facts: nothing here is guessed."""
        names, words, out = NAMES[lang], WORDS[lang], []
        for s in self.segments(trip_id):
            kind, start = s["kind"], (s.get("dep_local") or s.get("start_date") or "")
            end = s.get("arr_local") or s.get("end_date") or ""
            row = {"id": s["id"], "uri": "hoard://hermes/segment/" + s["id"], "kind": kind, "at": start}
            if kind in ("flight", "train", "bus", "ferry"):
                if start[:10] != day and end[:10] != day:
                    continue
                number = " ".join(dict.fromkeys(x for x in ((s.get("carrier") or s.get("provider") or "") if kind != "flight" else "", s.get("number") or "") if x))
                row.update(title=" ".join(x for x in (names[kind], number) if x),
                           lines=[" ".join(x for x in (self.place(s, "from", lang), hour(start)) if x), " ".join(x for x in (self.place(s, "to", lang), hour(end)) if x)],
                           places=[self.where(s, "from"), self.where(s, "to")])
            elif kind == "lodging":
                first, last = start[:10], end[:10]
                if not first or not first <= day <= (last or first):
                    continue
                note = f"{words['in']} {hour(start)}".strip() if day == first else f"{words['out']} {hour(end)}".strip() if day == last else ""
                row.update(title=s.get("provider") or s.get("to_name") or names[kind], lines=[x for x in (note,) if x], places=[self.where(s, "to") or self.where(s, "from")])
            else:
                if not start[:10] <= day <= (end[:10] or start[:10]):
                    continue
                row.update(title=s.get("provider") or s.get("to_name") or names.get(kind, names["event"]), lines=[x for x in (hour(start) if start[:10] == day else "",) if x],
                           places=[self.where(s, "from") or self.where(s, "to")])
            row["places"] = [p for p in row["places"] if p]
            out.append(row)
        return sorted(out, key=lambda r: r["at"])

    @staticmethod
    def where(segment, side):
        city = segment.get(side + "_city") or ""
        if not city and not segment.get(side + "_name"):
            return None
        # the country is only sure when an airport code gave it: for a train it is the guess of an airport with the same name
        code = segment.get(side + "_code") or ""
        return {"city": city, "name": segment.get(side + "_name") or "", "country": segment.get(side + "_country") or "" if code else "", "code": code}


def days_of(trip):
    try:
        first, last = date.fromisoformat(trip["start_date"]), date.fromisoformat(trip.get("end_date") or trip["start_date"])
    except (KeyError, ValueError):
        return []
    return [date.fromordinal(n).isoformat() for n in range(first.toordinal(), min(last.toordinal(), first.toordinal() + 120) + 1)]


def moment(ts, offset):
    return datetime.fromtimestamp(ts + offset * 60)
