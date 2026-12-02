# Phileas's Hoard

A local shipment and trip tracker. It reads the shipping mail in your inbox (shops, Amazon, carriers), turns it into shipments, follows each parcel with its carrier, and tells you when it should arrive and why — from the carrier's own date, the shop's date and promise, and how long your past parcels actually took. The same mail pass reads travel bookings (flights, trains, buses, ferries, car rental, stays), groups them into trips, reminds you about check-in and shares the trip's expenses.

Phileas is the **Shipments and travel** module in Hermes's Hoard. Enable it from the Hermes dashboard to open `/shipments/`. Tracking, bookings and settings are stored in the module's local data folder.

[Castellano](README.es.md) · [Hermes's Hoard](../../README.md)

## What it does

- **Active shipment dashboard.** One card per parcel, with its goods and arrival highlighted. All, today and attention filters avoid repeated cards. Tracking details expand within the card and remain in the detail view. Received stops tracking, marks that parcel's alerts seen and preserves its events and mail in History; Resume tracking in the detail view reverses a manual receipt. The same operations are available through `shipment_received` and `shipment_reopen`.
- **Delivery reconciliation.** Tracking notes and ISO arrival windows are parsed independently of the subject. Consolidated delivery notices close uniquely identified parcels. An existing import without the `delivery-3-focused` parser revision gets a focused review using the initial import window (120 days by default). The review can continue in later scans if the mail reader reports more messages. The first import follows the regular import flow. Use **Review past deliveries** or `mail_scan` with `reprocess: true` and `since_days: 120` to repeat it. Explicit searches remain available. Late mail preserves manual receipts. Repeated goods without unambiguous parcel evidence need review or manual closure.

- **Reads your mail.** Every 10 minutes it reads new mail through the account configured in Faustus (the password never leaves Faustus). Rules, not a model, decide what is shipping mail: tracking numbers with their check digits, carrier links (also inside click-tracking redirects), status phrases in ES/EN/DE/FR/IT/NL, order numbers, delivery dates and pickup notices. Food delivery, digital purchases, job applications, newsletters and your own replies are left out; doubtful mails wait in a review list.
- **One shipment per parcel.** Mails are linked by tracking number, Amazon package id, order number, the carrier's own notice about the parcel you are waiting for, or the shop's earlier mail. An order confirmation and the "shipped with UPS" mail days later end up as one shipment; two packages of one Amazon order stay apart.
- **Carrier lookup.** UPS (official API with credentials or public tracking page through the browser), Correos (public tracking), DHL (official API with a key) and 17TRACK (with a key). Amazon Logistics parcels are tracked through Amazon's shipping mail. **Look up a number** checks a number without saving it.
- **Estimates the arrival, with reasons.** The estimate combines the carrier's date (corrected by how that carrier's dates turned out on your past parcels), the shop's date ("Llega el domingo", "Se entrega: 21–24 ago"), your history with similar parcels (same carrier and origin, else same shop), the shop's promise ("al menos 48 horas… hasta 6 días laborables") and typical times. It counts delivery days, not calendar days: weekends, Spanish holidays and your region's holidays are skipped (Amazon delivers every day; Correos and InPost on Saturdays). Every estimate lists the sources it used, the confidence, and flags parcels that are running late.
- **History from day one.** The first mail read goes back 120 days and files past parcels quietly as history, so "similar parcels" and per-carrier statistics work immediately. The same rule holds for any later deep scan (`since_days` or a query): a mail older than `mail.history_days` (default 30) only ever feeds the history, never an active parcel, and never notifies. Parcels already stuck as active with nothing newer than that window are moved to the history once at start, or on demand with `shipments_history_repair` (dry run by default). Surplus-food and meal apps (Too Good To Go, meal boxes, food platforms) are left out like food delivery, and a line that states an amount is never used as the item label.
- **Notifications.** New shipment, on its way, arriving today, ready for pickup (place, code, deadline and a reminder two days before), delivered, incidents, a new expected date, and parcels with no news for four delivery days. Phileas records which shipment alerts it has processed and skips repeats. Channels include Windows toast, ntfy, Telegram, e-mail and the Hub. E-mail can use the Faustus account or configured SMTP.
- **Reads travel bookings.** In the same pass, booking mail becomes *segments*: flight, train, bus, ferry, car rental, stay, activity. Only mail with real booking evidence counts: reservation markup, or a booking reference (locator, PNR, confirmation number) together with something concrete to travel (a dated departure or check-in with a time, or a route between two places). Marketing from airlines and agencies, loyalty and preference mails, surveys and notices to every passenger are left out and never reach the review list; tickets for a show or a film are left out unless they carry a place away from home (or you add them to a trip by hand). Mails already waiting in the review list are checked again once on start (and with `travel_mail_recheck`) and the ones that were never bookings are dropped. Order of reading: schema.org reservation markup in the mail (JSON-LD and microdata), then rules for the common senders (Iberia, Iberia Express, Vueling, Air Europa, Ryanair, easyJet, Volotea, Binter, TAP, Lufthansa, British Airways, Air France and KLM, Renfe, Iryo, Ouigo, Alsa, FlixBus, Baleària, hotel and holiday-rental confirmations, car rental, online travel agencies), then — only for mail already known to be a booking that the rules cannot read — the configured text model through Hoard Link. Whatever the model reads is marked *leído por el modelo local*, keeps the lines of the mail it is based on, never files itself and waits in the review list (Mail → Trips). With no model available the mail stays in review and nothing is invented. A change or cancellation mail updates or cancels the segment it refers to; an older mail never overwrites a newer one. Airports come from a local IATA table (name, city, country, time zone), so departure and arrival times keep their own time zone, including across daylight-saving changes.
- **Groups them into trips.** Outbound, stays, car and return are grouped by the home city and airports in Settings and the gap in days between segments. A segment joins a trip only when it is connected to it (it starts where you are, is a stay or car in a place the trip visits, or shares the booking reference); otherwise it starts its own trip, so two people’s bookings or a separate business trip can overlap. Airports of the same area (MAD/TOJ, BCN/GRO) count as one place. A trip that never touches home is grouped by its own first place. You can rename a trip (or go back to the automatic title), merge two, split segments off, move one segment, delete a trip (its bookings go too and are remembered as deleted, so reading the same mail again does not bring them back; `keep_segments` keeps them without a trip), add segments by hand or paste a mail. Statuses: upcoming, ongoing, past, cancelled. Segments you edit or place by hand stay where you put them.
- **Check-in and trip reminders.** For flights it knows the online check-in window of Ryanair, easyJet, Vueling, Iberia and Air Europa (table in `phileas_hoard/travel/checkin.py`, also shown in Settings). Any other airline is “unknown”: a reminder 24 h before saying to check with the airline. Notifications, each sent once, with the night silence of the parcel checks: trip tomorrow, check-in opens (with the link), check-in closes in 3 hours and you have not marked it done, stay check-in day, departure in N hours (configurable), a segment changed or cancelled, a document problem.
- **Documents from Kafka.** Through the Hoard hub it lists the identity documents and their expiry deadlines and warns when an ID card or passport expires before the trip's last day (a passport is asked for when the trip leaves the Schengen area). Document numbers are never read or shown. With Kafka or the hub down the answer is “no se pudo comprobar”, not an error.
- **Shared expenses per trip.** People, expenses (who paid, split equally, by shares or exact amounts, date, category), balances and the fewest transfers that settle them (exact up to 16 people with a balance). Each trip has a base currency; an expense in another currency carries the rate you type (no rates are fetched). A booking's price becomes an expense with one click. “Pasar mi parte a Ledger” sends my share of each expense not yet sent to Ledger's Hoard through the hub, remembers what was sent and never sends it twice; with Ledger down it says why.
- **Calendar.** A `.ics` file per trip or for every upcoming trip: one event per segment with the right time zone, an all-day event for stays, and an alarm when check-in opens.
- **Family integrations.** With the default `notify.via=auto`, Phileas routes each notification through the Hub when available. The Hub decides the channels, quiet hours and sphere. If Hub delivery fails or the Hub is unavailable, Phileas uses its own channels. Use `hub` for notification delivery through the Hub only or `own` for local notification delivery. The family bus event is separate from notification delivery. With the default `mail.source=auto`, Phileas uses the Hub's mail gateway when available and falls back to the Faustus mail helper. `hub` and `faustus` select a specific source. The module registers mail interests and claims gateway messages linked to shipments or trips. Deep reads use the Faustus helper in `auto` mode when it is available. Booking rules use the text of gateway messages. The family agenda lists expected deliveries, pickup deadlines, trips and departures.
- **Paced checks.** Out for delivery every 30 minutes, in transit every two hours, nothing at night (23:00–07:00 by default); a source that fails is retried later.

- **Delivery calendar.** Preview expected delivery dates and pickup deadlines and download an ICS snapshot. **Action required** puts customs, address, failed delivery and pickup issues at the top of the shipment list.

## Screens

- **Envíos** — what arrives today, what needs attention, every parcel on its way with its estimated day, confidence, progress, last scan and the reason for the date; news since your last visit.
- **Detalle** — the estimate and every source behind it, similar past parcels, pickup data, the carrier timeline, the mails that fed it, editing, mute, archive, merge.
- **Correo** — the inbox in use, read now or search back, doubtful mails to accept or ignore, paste a mail from another inbox, detect numbers in any text.
- **Historial** — past parcels and delivery days per carrier and per shop, and how accurate their dates were.
- **Settings**. Mail, trips, carrier keys, region and holidays, notification channels, language and recent activity. The interface is available in Spanish and English.
- **Viajes** — trips on now with the “today” view, check-ins to do, upcoming trips, past and cancelled ones; paste a booking, new trip, calendar download.
- **Viaje** — one trip: check-in state of each flight, documents check, day-by-day timeline, every booking with its links, mails and evidence, segment editor, merge/split/move, and the Gastos tab with people, expenses, balances, settle-up and the Ledger button. The Correo screen has a Viajes tab for the bookings that wait for review.

## Run it

Run [Hermes](../../README.md#run-it), enable **Envíos y viajes** (Shipments and travel) and open `/shipments/`. The module is off on first use. Hermes uses port `5221` by default and stores new module data in `shipments/` inside its central data folder.

The UI is prebuilt in `phileas_hoard/static/`. To rebuild it, run `npm ci && npm run build` in `ui/phileas_hoard/` with Node.js 22.13 or later. Playwright and a supported browser are needed only for the browser-based carrier lookup.

In Settings → Mail, choose the source (`mail.source`) and the Faustus folder (`PHILEAS_FAUSTUS_DIR` is also supported). Settings → Notifications has `notify.via` and a button to test Hub delivery. Pasting mail and adding tracking numbers are available without a connected mailbox.

For the module inside Hermes, `PHILEAS_SCHEDULER=0` disables background scheduling, `PHILEAS_BROWSER=0` disables the browser lookup, and `PHILEAS_OFFLINE=1` enables offline mode. The shared process takes its data folder and port from Hermes. Carrier keys can be supplied in Settings, or set in the environment or in `.env` as `PHILEAS_UPS_CLIENT_ID`, `PHILEAS_UPS_CLIENT_SECRET`, `PHILEAS_DHL_API_KEY` and `PHILEAS_TRACK17_KEY`. Hermes reads the repository's `.env` and overlays values from the `.env` in the parent directory of the module's data folder. Nonempty environment variables take precedence over file values.

### Travel settings

In Settings → Trips, configure `travel.enabled`, home city, home airports and time zone, days between segments of one trip, which kinds are read (`travel.kinds`), departure reminder hours, the 'trip tomorrow' reminder time, your name in expenses, model fallback, document checks and lead days, and the default Ledger account. Trips are read in the same mail window as parcels. The first read files past bookings quietly as history.

## Faustus assistant

The floating Faustus panel opens from the module. The module supplies the active view and keeps its own assistant identity and conversation space. See [native assistant identities](../../docs/FUSION.md) for the routing.

- **Context per view.** An open parcel (`#/envio/<id>`) is sent as kind `shipment` with its real id, status, carrier, tracking number, shop, item, order reference, origin country, notes and flags. The pickup code is never sent. An open trip (`#/viaje/<id>`) is sent as kind `trip` with dates, currency, notes and up to 40 segments (id, kind, label, status). Lists, settings and creation views (`new`) give no object.
- **Unsaved fields.** The panel asks for them with the `phileas:context-request` window event. The open forms answer with what is typed so far: parcel edit and rename, trip rename and notes, segment and expense (`mode: new` or `edit`).
- **Refresh.** When the assistant finishes a turn the open view reloads in place (`hoard:copilot-turn-end` / `window.hoardCopilot.onTurnEnd`). Fields you are typing keep your value; untouched ones follow the new data.
- **Saving.** Forms send only changed fields to `shipment_update`, `trip_update`, `segment_update` and `trip_expense_update`. The handlers merge those fields. An empty string clears editable text.

## Assistants (MCP)

Use Hermes's [stdio bridge or combined HTTP API](../../README.md#connect-to-faustus-and-the-hoard-family). Tool discovery works with Hermes stopped. Calls require Hermes running and the `shipments` module enabled. See the [tool reference](../CAPABILITIES.md) for native names and `GET /api/agent/tools` for the combined tool schemas.

Shipment tools. `phileas_overview`, `phileas_status`, `shipments_list`, `shipments_ics`, `shipment_get`, `shipment_add`, `shipment_update`, `shipment_delete`, `shipment_received`, `shipment_reopen`, `shipment_merge`, `shipment_refresh`, `eta_explain`, `mail_scan`, `shipments_history_repair`, `mail_list`, `mail_accept`, `mail_ignore`, `mail_paste`, `mail_status`, `detect_numbers`, `track_number`, `delivery_stats`, `carriers_list`, `notifications_list`, `shipments_notify_status`, `shipments_notify_test`, `shipments_telegram_find_chat_id`, `shipments_settings_set`, `shipments_secret_set`, `shipments_scheduler_status`, `shipments_runs_list`, `housekeeping_run`. `shipments_notify_status` returns the channels and the configured mode, the route in use and whether the Hub is available; `shipments_notify_test` with `{"via":"hub"}` sends a sample alert through the Hub's notification service whatever `notify.via` says, and with `via: own` it tests the given channel.

Travel tools. `travel_overview`, `trips_list`, `trip_get`, `trip_create`, `trip_update`, `segment_add`, `segment_update`, `segment_delete`, `checkin_status`, `checkin_done`, `trip_documents_check`, `trip_people`, `trip_expenses`, `trip_expense_add`, `trip_expense_update`, `trip_expense_delete`, `trip_settle`, `trip_to_ledger`, `trip_ics`, `trip_paste`, `travel_mail_list`, `travel_mail_read_again`, `travel_mail_recheck`.

HTTP routes. `GET /shipments/api/family/agenda` for the family agenda, `GET /shipments/api/shipments/ics` for deliveries and pickup deadlines, `GET /shipments/api/trips/ics` for upcoming trips and `GET /shipments/api/trips/{id}/ics` for one trip.

### Family bus events

- `phileas.update` and `phileas.trip.update` are shipment and trip notification events.
- `phileas.status` reports an actual change from a known previous status on a shipment outside history. It carries `shipment_id`, `from`, `to`, `label` and `source`.
- `phileas.shipment.new` comes from mail that creates a shipment outside history after the initial import. `phileas.shipment.delivered` can follow a recorded delivery from mail or a carrier update. Marking a parcel **Received** also emits it if the parcel was still undelivered. Both events carry `shipment_id`, `merchant`, `order_ref`, `items`, `carrier`, `tracking_number` and `message_id`. The mail ID comes from the triggering message or a linked message when available. The delivery event also carries `delivered_at`.
- Other travel events include `phileas.trip.new`, `phileas.trip.changed` and `phileas.checkin.open`.

## Airport data

The included `phileas_hoard/travel/tables/airports.json` comes from `airportsdata` (MIT licence, based on the public airport list by mwgg, MIT). It contains IATA codes, names, cities, countries and time zones. The package is unnecessary at runtime.

## How it is built

FastAPI and SQLite (WAL), with separate scheduling lanes for checks, mail and travel. The React and Vite interface is under `ui/phileas_hoard/`. Carrier adapters live in `phileas_hoard/carriers/`, mail rules in `phileas_hoard/mail/`, and travel features in `phileas_hoard/travel/`. The shipment and travel tool definitions are in `phileas_hoard/agent_tools.py` and `phileas_hoard/travel_tools.py`.

## Shared code

`phileas_hoard/hoard_link/` provides the shared app shell, scheduling lanes, delivery-day calendars, tracking-number validation, expense settlement, iCalendar generation, browser lookup, notification and mail helpers. New records use prefixed ULIDs. Existing short IDs remain valid. Calendar files use the exclusive end day for lodging.

## Limits

- Mail is read from the accounts configured in Faustus, directly or through the hub's mail gateway; other inboxes need pasting. The hub only holds the mail it was set to read (its window and retention), so a deep read of older mail needs the Faustus reader.
- DHL uses the official API with a key or falls back to 17TRACK when configured.
- The UPS page read can stop working if UPS changes its page; the official API is the stable path.
- Rules cover the common Spanish and European shops and carriers; an unusual mail may land in the review list.
- Travel status, including delays, gates and cancellations, comes from booking mail. Airline and rail accounts are unnecessary. Unexpected mail layouts can go to review, where the model can help if enabled and available. Prices are read when the mail states a total.
- Check-in windows use the rule table shown in Settings and can change. Vueling has no closing reminder for flights outside Schengen. Iberia Express uses the unknown-airline rule. Air Europa uses a 60-minute closing threshold.
- Expenses use the rate you type; the Ledger transfer needs the hub, Ledger running, and an account in the trip's currency. Trip titles are written in the language that was active when the trip was created.

## License

MIT
