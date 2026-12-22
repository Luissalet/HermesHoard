"""What Hermes holds, shows and hands over to the rest of the family (``x-family.materials`` in the manifest).

Its things are a shipment, a trip, one booking of a trip, a watched product and the watcher that groups several. They
are read straight from each module's database; a module that is off simply has none to show."""
import hashlib
import json
from datetime import datetime

from phileas_hoard.errors import PhileasError
from phileas_hoard.hoard_link import fam_materials as fm
from phileas_hoard.model import DELIVERED
from phileas_hoard.model import label as status_label
from phileas_hoard.travel import notices
from phileas_hoard.travel.preparations import items_for
from tantalus_hoard.errors import TantalusError

STATES = {"es": {"IN_STOCK": "Disponible", "OUT_OF_STOCK": "Agotado", "PREORDER": "En preventa", "COMING_SOON": "Próximamente"},
          "en": {"IN_STOCK": "In stock", "OUT_OF_STOCK": "Out of stock", "PREORDER": "Pre-order", "COMING_SOON": "Coming soon"}}
MONTHS = {"es": "ene feb mar abr may jun jul ago sep oct nov dic".split(), "en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()}


def _mark(*parts):
    return "r-" + hashlib.sha1(json.dumps(parts, ensure_ascii=False, default=str, sort_keys=True).encode()).hexdigest()[:16]


def day(value, lang="es"):
    try:
        when = datetime.fromisoformat(str(value)[:16])
    except ValueError:
        return str(value or "")
    text = f"{when.day} {MONTHS[lang][when.month - 1]}"
    return text + (f", {when:%H:%M}" if "T" in str(value) else "")


def money(value, currency="EUR", lang="es"):
    if value is None:
        return ""
    text = f"{value:,.2f}"
    if lang == "es":
        text = text.replace(",", "·").replace(".", ",").replace("·", ".")
    return text + " " + {"EUR": "€", "USD": "$", "GBP": "£"}.get(currency or "EUR", currency)


class Reader:
    def __init__(self, modules):
        self.modules = modules

    def svc(self, key):
        app = getattr(self.modules.get(key), "app", None)
        return None if app is None else app.state.services

    def lang(self):
        svc = self.svc("shipments")
        return "en" if svc is not None and svc.setting("ui.language") == "en" else "es"

    # ------------------------------------------------------------------ things
    def shipment(self, s, lang):
        eta = s.get("eta_likely") if s["status"] != DELIVERED else ""
        said = [status_label(s["status"], lang), s.get("merchant") or "", ("llega el " if lang == "es" else "arrives ") + day(eta, lang) if eta else ""]
        return fm.thing("shipment", s["id"], s.get("label") or s.get("item") or s.get("tracking_number"), updated=s.get("last_change_ts") or s["created_ts"],
                        created=s["created_ts"], summary=", ".join(x for x in said if x),
                        revision=_mark([s.get(k) for k in ("label", "item", "merchant", "carrier", "tracking_number", "status", "eta_from", "eta_to",
                                                           "pickup_place", "pickup_deadline", "notes")]))

    def trip(self, t, segments, lang):
        dates = (" a " if lang == "es" else " to ").join(dict.fromkeys(day(d, lang) for d in (t.get("start_date"), t.get("end_date")) if d))
        count = len([s for s in segments if s["status"] != "cancelled"])
        names = ("reserva", "reservas") if lang == "es" else ("booking", "bookings")
        return fm.thing("trip", t["id"], t.get("title"), updated=max([t["updated_ts"], *[s["updated_ts"] for s in segments]]), created=t["created_ts"],
                        summary=", ".join(x for x in (dates, f"{count} {names[count != 1]}" if count else "") if x),
                        revision=_mark(t.get("title"), t.get("start_date"), t.get("end_date"), t.get("notes"), items_for(t),
                                       [[s.get(k) for k in ("id", "status", "number", "dep_local", "arr_local", "booking_ref", "seat", "address")] for s in segments]))

    def segment(self, s, trips, lang):
        trip = trips.get(s.get("trip_id"))
        said = [day(s.get("dep_local") or s.get("start_date"), lang), s.get("provider") or s.get("carrier") or "", s.get("booking_ref") or ""]
        return fm.thing("segment", s["id"], notices.label(s, lang), updated=s["updated_ts"], created=s["created_ts"], summary=", ".join(x for x in said if x),
                        project={"uri": "hoard://hermes/trip/" + trip["id"], "title": trip.get("title") or ""} if trip else None,
                        revision=_mark([s.get(k) for k in ("status", "number", "dep_local", "arr_local", "terminal", "gate", "seat", "booking_ref", "address")]))

    def target(self, t, lang):
        said = [money(t.get("last_price"), t.get("last_currency"), lang), STATES[lang].get(t.get("last_state") or "", ""), t.get("retailer") or t.get("host") or ""]
        return fm.thing("target", t["id"], t.get("label") or t.get("last_title") or t["url"], updated=t.get("last_check_ts") or t["created_ts"],
                        created=t["created_ts"], summary=", ".join(x for x in said if x),
                        revision=_mark(t["url"], t.get("label"), t.get("last_state"), t.get("last_price")))

    def watcher(self, w, targets, lang):
        n = len(targets)
        said = [f"{n} " + (("producto", "productos") if lang == "es" else ("product", "products"))[n != 1] if n else "",
                "" if w.get("enabled") else ("en pausa" if lang == "es" else "paused")]
        return fm.thing("watcher", w["id"], w["name"], updated=max([w["updated_ts"], *[t.get("last_check_ts") or 0 for t in targets]]), created=w["created_ts"],
                        summary=", ".join(x for x in said if x), revision=_mark(w["name"], w.get("enabled"), w.get("notes"),
                                                                                 [[t["url"], t.get("last_state"), t.get("last_price")] for t in targets]))

    def things(self, q):
        lang, out = self.lang(), []
        ships, shop = self.svc("shipments"), self.svc("products")
        if ships is not None:
            if q.wants("shipment"):
                rows = [ships.store.shipment(q.id)] if q.id and self.exists("shipment", q.id) else [] if q.id else \
                    ships.store.shipments(archived=None, history_only=None, limit=500 if q.text else q.limit)
                out += [self.shipment(s, lang) for s in rows]
            if q.wants("trip") or q.wants("segment"):
                trips = {t["id"]: t for t in ships.tstore.trips()}
                segments = ships.tstore.segments()
                if q.wants("trip"):
                    out += [self.trip(t, [s for s in segments if s.get("trip_id") == t["id"]], lang) for t in trips.values() if not q.id or t["id"] == q.id]
                if q.wants("segment"):
                    out += [self.segment(s, trips, lang) for s in segments if not q.id or s["id"] == q.id]
        if shop is not None and (q.wants("target") or q.wants("watcher")):
            targets = shop.store.targets()
            if q.wants("target"):
                out += [self.target(t, lang) for t in targets if not q.id or t["id"] == q.id]
            if q.wants("watcher"):
                out += [self.watcher(w, [t for t in targets if t["watcher_id"] == w["id"]], lang) for w in shop.store.watchers() if not q.id or w["id"] == q.id]
        return out

    def exists(self, kind, ident):
        try:
            return bool(self.record(kind, ident))
        except (PhileasError, TantalusError, KeyError):
            return False

    def record(self, kind, ident):
        svc = self.svc("products" if kind in ("target", "watcher") else "shipments")
        if svc is None:
            return None
        return {"shipment": lambda: svc.store.shipment(ident), "trip": lambda: svc.tstore.trip(ident), "segment": lambda: svc.tstore.segment(ident),
                "target": lambda: svc.store.target(ident), "watcher": lambda: svc.store.watcher(ident)}[kind]()

    def find(self, ref):
        try:
            return self.record(ref.kind, ref.id)
        except (PhileasError, TantalusError, KeyError):
            return None

    # ------------------------------------------------------------------ preview
    @staticmethod
    def facts(rows):
        return fm.facts([({"es": es, "en": en}, str(value)) for es, en, value in rows if value not in (None, "", [])])

    @staticmethod
    def segment_rows(s, lang):
        stay = s["kind"] in ("lodging", "car", "event")
        return [row for row in [
            ("Entrada" if s["kind"] == "lodging" else "Empieza" if stay else "Sale", "Check-in" if s["kind"] == "lodging" else "Starts" if stay else "Departs", day(s.get("dep_local") or s.get("start_date"), lang)),
            ("Salida" if s["kind"] == "lodging" else "Termina" if stay else "Llega", "Check-out" if s["kind"] == "lodging" else "Ends" if stay else "Arrives", day(s.get("arr_local"), lang)),
            ("Localizador", "Booking reference", s.get("booking_ref")), ("Terminal", "Terminal", s.get("terminal")), ("Puerta", "Gate", s.get("gate")),
            ("Coche", "Coach", s.get("coach")), ("Asiento", "Seat", s.get("seat")), ("Dirección", "Address", s.get("address")),
            ("Pasajeros", "Passengers", ", ".join(s.get("passengers") or [])), ("Notas", "Notes", s.get("notes"))] if row[2]]

    def segment_facts(self, s, lang):
        return self.facts(self.segment_rows(s, lang))

    def preview(self, ref):
        row, lang = self.find(ref), self.lang()
        if row is None:
            return None
        if ref.kind == "shipment":
            svc = self.svc("shipments")
            events = sorted(svc.store.events(ref.id), key=lambda e: e["ts"], reverse=True)
            return [self.facts([("Estado", "Status", row.get("status_text") or status_label(row["status"], lang)),
                                ("Llega", "Arrives", (" a " if lang == "es" else " to ").join(dict.fromkeys(day(d, lang) for d in (row.get("eta_from"), row.get("eta_to")) if d)) if row["status"] != DELIVERED else ""),
                                ("Recogida", "Pick up at", row.get("pickup_place")), ("Hasta el", "Until", day(row.get("pickup_deadline"), lang) if row.get("pickup_deadline") else ""),
                                ("Tienda", "Shop", row.get("merchant")), ("Transportista", "Carrier", svc.card(row)["carrier_name"]),
                                ("Número", "Number", row.get("tracking_number")), ("Importe", "Amount", money(row.get("price"), row.get("currency"), lang))]),
                    *([fm.table(["Fecha", "Paso", "Lugar"] if lang == "es" else ["Date", "Step", "Place"],
                                [[day(datetime.fromtimestamp(e["ts"]).isoformat()[:16], lang), e["description"], e["location"]] for e in events[:50]], total=len(events))] if events else []),
                    *([fm.link(row["tracking_url"], row.get("tracking_number") or "")] if row.get("tracking_url") else [])]
        if ref.kind == "trip":
            return [self.itinerary(row, lang), fm.text(self.trip_text(row, lang), format="markdown")]
        if ref.kind == "segment":
            files = [f for f in self.svc("shipments").trip_files.of_segment(ref.id)]
            shown = [self.file_block(f) for f in files]
            return [self.segment_facts(row, lang), *[b for b in shown if b]]
        if ref.kind == "target":
            history = self.svc("products").store.price_history(ref.id, limit=50)
            return [self.facts([("Precio", "Price", money(row.get("last_price"), row.get("last_currency"), lang)), ("Estado", "Status", STATES[lang].get(row.get("last_state") or "", "")),
                                ("Tienda", "Shop", row.get("retailer") or row.get("host")), ("Avisar por debajo de", "Alert below", money(row.get("price_threshold"), row.get("last_currency"), lang)),
                                ("Precio de referencia", "Reference price", money(row.get("msrp"), row.get("last_currency"), lang))]),
                    fm.link(row["url"], row.get("last_title") or row.get("label") or "", site=row.get("host") or ""),
                    *([fm.table(["Fecha", "Precio"] if lang == "es" else ["Date", "Price"],
                                [[day(datetime.fromtimestamp(h["checked_at"]).isoformat()[:16], lang), money(h.get("price"), h.get("currency"), lang)] for h in reversed(history)],
                                total=len(history))] if history else [])]
        return [self.products(row, lang), *([fm.text(row["notes"])] if row.get("notes") else [])]

    def file_block(self, f):
        path = self.svc("shipments").trip_files.get(f["id"])["path"]
        return fm.document(path) if f["mime"] == "application/pdf" else fm.image(path, alt=f["name"]) if f["mime"].startswith("image/") and f["opens"] else None

    def products(self, watcher, lang):
        rows = self.svc("products").store.targets(watcher_id=watcher["id"])
        return fm.table(["Producto", "Tienda", "Precio", "Estado"] if lang == "es" else ["Product", "Shop", "Price", "Status"],
                        [[t.get("label") or t.get("last_title") or t["url"], t.get("retailer") or t.get("host") or "", money(t.get("last_price"), t.get("last_currency"), lang),
                          STATES[lang].get(t.get("last_state") or "", "")] for t in rows[:50]], total=len(rows))

    def itinerary(self, trip, lang):
        segments = [s for s in self.svc("shipments").tstore.segments(trip_id=trip["id"]) if s["status"] != "cancelled"]
        segments.sort(key=lambda s: s.get("dep_local") or s.get("start_date") or "")
        return fm.table(["Cuándo", "Qué", "Localizador"] if lang == "es" else ["When", "What", "Reference"],
                        [[day(s.get("dep_local") or s.get("start_date"), lang), notices.label(s, lang), s.get("booking_ref") or ""] for s in segments], total=len(segments))

    def trip_text(self, trip, lang):
        svc = self.svc("shipments")
        lines = [f"# {trip.get('title') or ''}", "", (" a " if lang == "es" else " to ").join(dict.fromkeys(day(d, lang) for d in (trip.get("start_date"), trip.get("end_date")) if d)), ""]
        for s in sorted(svc.tstore.segments(trip_id=trip["id"]), key=lambda s: s.get("dep_local") or s.get("start_date") or ""):
            if s["status"] == "cancelled":
                continue
            lines.append(f"## {notices.label(s, lang)}")
            lines += [f"- {es if lang == 'es' else en}: {value}" for es, en, value in self.segment_rows(s, lang)] + [""]
        if trip.get("notes"):
            lines += ["## " + ("Notas" if lang == "es" else "Notes"), trip["notes"], ""]
        tasks = items_for(trip)
        if tasks:
            lines += ["## " + ("Preparativos" if lang == "es" else "Preparations"),
                      *[f"- [{'x' if t['done'] else ' '}] {t['title']}" + (f" ({day(t['due'], lang)})" if t.get("due") else "") for t in tasks]]
        return "\n".join(lines).strip() + "\n"

    # ------------------------------------------------------------------ material
    def material(self, ref, type_):
        row, lang = self.find(ref), self.lang()
        if row is None:
            return None
        if ref.kind == "shipment":
            if type_ == "link/url":
                return fm.url(row["tracking_url"]) if row.get("tracking_url") else None
            data = {k: row.get(k) for k in ("item", "merchant", "order_ref", "carrier", "tracking_number", "tracking_url", "status", "eta_from", "eta_to", "price", "currency", "notes")}
            return fm.data({"title": row.get("label") or row.get("item") or "", "url": row.get("merchant_url") or row.get("tracking_url") or "", **data})
        if ref.kind == "trip":
            if type_ == "text/markdown":
                return fm.content(self.trip_text(row, lang))
            if type_ == "deadline/ics":
                return fm.content(self.svc("shipments").travel.ics(ref.id)["ics"], "deadline/ics")
            stops = [{"title": notices.label(s, lang), "kind": s["kind"], "name": s.get("to_name") or s.get("to_city") or "", "address": s.get("address") or "",
                      "start": s.get("dep_local") or s.get("start_date"), "end": s.get("arr_local") or s.get("end_date")}
                     for s in self.svc("shipments").tstore.segments(trip_id=ref.id) if s["status"] != "cancelled"]
            return fm.data({"title": row.get("title"), "destination": row.get("destination"), "country": row.get("destination_country"),
                            "start": row.get("start_date"), "end": row.get("end_date"), "notes": row.get("notes"), "stops": stops})
        if ref.kind == "segment":
            if type_ == "deadline/ics":
                from phileas_hoard.travel import ics
                svc = self.svc("shipments")
                trip = svc.tstore.trip(row["trip_id"]) if row.get("trip_id") else {"title": ""}
                return fm.content(ics.build([(trip, [row])], now=svc.clock(), lang=lang, name=notices.label(row, lang)), "deadline/ics")
            return fm.data({"title": notices.label(row, lang), "start": row.get("dep_local") or row.get("start_date"), "end": row.get("arr_local") or row.get("end_date"),
                            "timezone": row.get("dep_tz"), "place": row.get("address") or row.get("from_name") or "", "reference": row.get("booking_ref"),
                            "notes": row.get("notes")})
        if ref.kind == "target":
            if type_ == "link/url":
                return fm.url(row["url"])
            return fm.data({"title": row.get("label") or row.get("last_title"), "url": row["url"], "shop": row.get("retailer") or row.get("host"), "price": row.get("last_price"),
                            "currency": row.get("last_currency") or "EUR", "status": row.get("last_state"), "ean": row.get("ean"), "sku": row.get("sku")})
        table = self.products(row, lang)
        if type_ == "table/csv":
            quote = lambda v: '"' + str(v).replace('"', '""') + '"'  # noqa: E731
            return fm.content("\r\n".join(",".join(quote(c) for c in r) for r in [table["columns"], *table["rows"]]) + "\r\n", "table/csv")
        return fm.data([dict(zip(table["columns"], r)) for r in table["rows"]])


def install(app, modules, notebook=None):
    """``notebook``: the travel notebook, whose things are its own (it works with every module off)."""
    from .journal.family import KINDS
    reader = Reader(modules)
    if notebook is None:
        fm.install_fastapi(app, "hermes", things=reader.things, preview=reader.preview, material=reader.material)
        return reader
    fm.install_fastapi(app, "hermes", things=lambda q: reader.things(q) + notebook.things(q),
                       preview=lambda ref: (notebook if ref.kind in KINDS else reader).preview(ref),
                       material=lambda ref, type_: (notebook if ref.kind in KINDS else reader).material(ref, type_))
    return reader
