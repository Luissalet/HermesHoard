"""The family agenda: what Phileas knows is coming, answered to the hub as ``GET /api/family/agenda``.

Real dated things only:

* **delivery** — the expected arrival day (``eta_likely``) of every parcel on its way, or the last day of its window when it
  could still take days (a parcel due «by 13 Jan» is not something of today); a parcel out for delivery is today;
* **deadline** — the last day to pick up a parcel that is waiting at a point (``pickup_deadline``);
* **trip** — the whole days of a trip, with the clock of the place where most of it happens;
* **travel** — its flights, trains, buses and ferries, from the hour and zone they leave to the hour and zone they arrive;
* **stay** — the nights of a hotel or a flat; **appointment** — a visit, a show, a car to pick up.

Nothing that is over is listed (delivered and returned parcels, trips that ended) and a parcel that is late stays on its expected day
so the hub shows it as overdue. The legs already travelled of a trip that goes on are listed: they tell the hub on which clock the
person is now. ``provider(...)`` is what ``fam_agenda.install_fastapi`` calls; it never raises.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any, Callable
from urllib.parse import quote
from zoneinfo import ZoneInfo

from . import numbers
from .eta import _h, _span
from .model import ACTIVE, AVAILABLE_FOR_PICKUP, OUT_FOR_DELIVERY, label as status_label
from .travel import trips as tripslib
from .travel.model import CANCELLED, CAR, EVENT, FLIGHT, LODGING, PAST, TRANSPORT, kind_label

MAX_ITEMS = 300
OPEN_WINDOW_DAYS = 2            # from this many days between the likely day and the last one, the parcel goes on the last one
DATES_AT_THE_END = re.compile(r" · \d[\w\s–-]*\d{4}$")          # «Tokio · 23 dic – 3 ene 2027»: a calendar already says the days
BY_CARRIER = {"es": "La fecha la dice el transportista", "en": "The carrier says the date"}
BY_AIRLINE = {"es": "La hora la pone la aerolínea", "en": "The airline sets the time"}
BY_BOOKING = {"es": "La hora es la de la reserva; se corrige en el viaje", "en": "The time is the one of the booking; correct it in the trip"}


def _day(value: Any) -> str:
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def _inside(day: str, date_from: date, date_to: date) -> bool:
    return bool(day) and date_from <= date.fromisoformat(day) <= date_to


def _parcel_items(svc: Any, date_from: date, date_to: date, today: date, base: str, lang: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for s in svc.store.shipments(archived=False, history_only=False, active=True, limit=500):
        if s.get("status") not in ACTIVE:
            continue
        name = (s.get("label") or s.get("item") or s.get("merchant") or s.get("tracking_number") or "").strip()
        if not name:
            continue
        url = f"{base}/#/envio/{quote(s['id'])}"
        carrier = numbers.carrier_name(s.get("carrier") or "")
        status = s.get("status") or ""
        if status == AVAILABLE_FOR_PICKUP:
            deadline = _day(s.get("pickup_deadline"))
            if _inside(deadline, date_from, date_to):
                where = " · ".join(x for x in (s.get("pickup_place"), f"{'código' if lang == 'es' else 'code'} {s['pickup_code']}" if s.get("pickup_code") else "") if x)
                items.append({"id": f"phileas:deadline:{s['id']}", "title": ("Recoger: " if lang == "es" else "Pick up: ") + name, "start": deadline,
                              "all_day": True, "kind": "deadline", "priority": "high", "url": url, "detail": (where or carrier)[:240],
                              "uri": f"hoard://hermes/shipment/{s['id']}", "place": s.get("pickup_place") or "",
                              "fixed": {"es": "Después lo devuelven", "en": "After that it goes back"}})
            continue
        bits = [carrier, status_label(status, lang)]
        if status == OUT_FOR_DELIVERY:
            day, priority = today.isoformat(), "high"
        else:
            day, priority = _day(s.get("eta_likely")), "normal"
            first, last = _day(s.get("eta_from")), _day(s.get("eta_to"))
            if day and last and (date.fromisoformat(last) - date.fromisoformat(day)).days >= OPEN_WINDOW_DAYS:
                day = last
            if day and date.fromisoformat(day) < today:
                priority = "high"                                   # late: the hub lists it as overdue
            if first and last and first != last:
                a, b, es = date.fromisoformat(first), date.fromisoformat(last), lang == "es"
                bits.append((f"antes del {_h(b)}" if es else f"by {_h(b, False)}") if day == last and a <= today else _span(a, b, es))
        if not _inside(day, date_from, date_to):
            continue
        items.append({"id": f"phileas:delivery:{s['id']}", "title": name, "start": day, "all_day": True, "kind": "delivery",
                      "priority": priority, "url": url, "detail": " · ".join(b for b in bits if b)[:240],
                      "uri": f"hoard://hermes/shipment/{s['id']}", "fixed": BY_CARRIER})
    return items


def _moment(seg: dict[str, Any], side: str = "dep") -> str:
    """The departure (``dep``) or the arrival (``arr``) as an ISO date-time: with the offset of its place when its time zone is known, local otherwise."""
    local = str(seg.get(f"{side}_local") or "").strip()
    if not local:
        return ""
    if len(local) <= 10:                                            # only its day is known: no hour is made up
        return _day(local)
    stamp = seg.get(f"{side}_ts")
    zone = str(seg.get(f"{side}_tz") or "")
    if stamp and zone:
        try:
            return datetime.fromtimestamp(float(stamp), tz=ZoneInfo(zone)).isoformat(timespec="seconds")
        except Exception:  # noqa: BLE001 - an unknown zone: the local time stands
            pass
    try:
        return datetime.fromisoformat(local).isoformat(timespec="seconds")
    except ValueError:
        return _day(local)


def _main_zone(segs: list[dict[str, Any]]) -> str:
    """The clock where most of a trip happens: the place of the longest stop between two legs, or the one of its first stay."""
    legs = sorted((s for s in segs if s.get("kind") in TRANSPORT and s.get("dep_ts") and s.get("arr_ts") and s.get("arr_tz")), key=lambda s: float(s["dep_ts"]))
    stops = [(float(after["dep_ts"]) - float(leg["arr_ts"]), leg["arr_tz"]) for leg, after in zip(legs, legs[1:])]
    if stops:
        return str(max(stops)[1])
    stay = next((s for s in segs if s.get("kind") == LODGING and s.get("dep_tz")), None)
    return str(stay["dep_tz"]) if stay else str(legs[-1]["arr_tz"]) if legs else ""


def _segment_item(seg: dict[str, Any], trip_title: str, url: str, lang: str) -> dict[str, Any] | None:
    kind, when = seg.get("kind"), _moment(seg)
    base = {"id": f"phileas:segment:{seg['id']}", "uri": f"hoard://hermes/segment/{seg['id']}", "priority": "normal", "url": url, "tz": seg.get("dep_tz") or ""}
    place = ", ".join(dict.fromkeys(x for x in (seg.get("address"), seg.get("from_city")) if x))
    if kind == LODGING:
        first, last = _day(seg.get("start_date")) or when[:10], _day(seg.get("end_date")) or _moment(seg, "arr")[:10]
        if not first:
            return None
        hour = when[11:16]
        entry = (f"Entrada desde las {hour}" if lang == "es" else f"Check-in from {hour}") if hour and hour != "00:00" else ""
        return {**base, "title": (seg.get("from_name") or seg.get("provider") or kind_label(kind, lang))[:200], "start": first, **({"end": last} if last > first else {}), "all_day": True, "kind": "stay",
                "place": place, "detail": " · ".join(x for x in (entry, seg.get("booking_ref")) if x)[:240], "fixed": BY_BOOKING}
    if not when:
        return None
    end = _moment(seg, "arr")
    if kind in (EVENT, CAR):
        name = seg.get("from_name") or seg.get("provider") or ""
        title = name if kind == EVENT and name else " ".join(x for x in (kind_label(kind, lang), name) if x)
        same_day = kind == EVENT and end[:10] == when[:10] and len(end) > 10 and len(when) > 10
        return {**base, "title": title[:200], "start": when, **({"end": end} if same_day else {}), "all_day": len(when) <= 10, "kind": "appointment", "place": place,
                "detail": " · ".join(x for x in (trip_title, seg.get("booking_ref")) if x)[:240], "fixed": BY_BOOKING}
    route = " → ".join(x for x in (seg.get("from_code") or seg.get("from_city"), seg.get("to_code") or seg.get("to_city")) if x)
    name = " ".join(x for x in (kind_label(kind, lang), seg.get("number") or seg.get("carrier"), route) if x)
    where = ", ".join(x for x in (seg.get("from_name") or seg.get("from_city"), seg.get("terminal") and f"T{seg['terminal']}".replace("TT", "T")) if x)
    seat = seg.get("seat") and (f"asiento {seg['seat']}" if lang == "es" else f"seat {seg['seat']}")
    return {**base, "title": name[:200], "start": when, **({"end": end} if end and (len(end) > 10) == (len(when) > 10) else {}), "all_day": len(when) <= 10, "kind": "travel",
            "end_tz": seg.get("arr_tz") or "", "place": where, "detail": " · ".join(x for x in (trip_title, seg.get("booking_ref"), seat) if x)[:240],
            "fixed": BY_AIRLINE if kind == FLIGHT else BY_BOOKING}


def _trip_items(svc: Any, date_from: date, date_to: date, today: date, base: str, lang: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        if not svc.travel.cfg().enabled:
            return items
        trips = svc.tstore.trips(include_history=False)
    except Exception:  # noqa: BLE001 - the travel facet is optional
        return items
    for trip in trips:
        segs = [g for g in svc.tstore.segments(trip_id=trip["id"], include_cancelled=False)]
        if trip.get("cancelled") or tripslib.trip_status(trip, segs, today) in (CANCELLED, PAST):
            continue
        start, end = _day(trip.get("start_date")), _day(trip.get("end_date")) or _day(trip.get("start_date"))
        url = f"{base}/#/viaje/{quote(trip['id'])}"
        title = DATES_AT_THE_END.sub("", (trip.get("title") or trip.get("destination") or "").strip())
        if title and start and date.fromisoformat(start) <= date_to and date.fromisoformat(end) >= date_from:
            item = {"id": f"phileas:trip:{trip['id']}", "title": title, "start": start, "all_day": True, "kind": "trip", "uri": f"hoard://hermes/trip/{trip['id']}", "tz": _main_zone(segs),
                    "place": (trip.get("destination") or "")[:200], "priority": "normal", "url": url, "detail": ""}
            if end != start:
                item["end"] = end
            items.append(item)
        for seg in segs:
            item = _segment_item(seg, title, url, lang)
            if item and item["start"][:10] <= date_to.isoformat() and str(item.get("end") or item["start"])[:10] >= date_from.isoformat():
                items.append(item)
    return items


def build_items(svc: Any, date_from: date, date_to: date, *, base_url: str) -> list[dict[str, Any]]:
    today = datetime.fromtimestamp(svc.clock()).date()
    lang = "en" if svc.setting("ui.language") == "en" else "es"
    items = _parcel_items(svc, date_from, date_to, today, base_url, lang)
    items += _trip_items(svc, date_from, date_to, today, base_url, lang)
    items.sort(key=lambda i: (i["start"], i["title"]))
    return items[:MAX_ITEMS]


def make_provider(get_services: Callable[[], Any], base_url: Callable[[], str]) -> Callable[[date, date, str], list[dict[str, Any]]]:
    """``provider(date_from, date_to, sphere)`` for ``fam_agenda.install_fastapi``; ``sphere`` is ignored (Phileas has no spheres)."""
    def provider(date_from: date, date_to: date, sphere: str) -> list[dict[str, Any]]:
        svc = get_services()
        if svc is None:
            return []
        return build_items(svc, date_from, date_to, base_url=base_url())
    return provider
