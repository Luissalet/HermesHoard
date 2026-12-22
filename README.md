<img src="app-icon.png" width="96" alt="Hermes icon">

# Hermes's Hoard

Product watching, shopping alerts, shipment tracking and trip planning in one local process.

[Castellano](README.es.md) · [Native tool reference](provenance/CAPABILITIES.md) · [Source provenance](provenance/sources.json)

## What it is

Hermes's Hoard follows what you want to buy, what you have bought and where you are going. It watches shops for restocks, price drops and pre-orders, reads your mail for shipping and booking notices, tracks parcels to your door and keeps trips with their bookings and shared expenses. It runs on your own computer, keeps its data in local files and tells you through the channels you choose.

It incorporates the product watcher and the shipment tracker with their complete native tools, interfaces and stored histories, as two independent modules.

## Independent modules

Both modules are **off on first start**. Opening the dashboard or discovering its MCP catalogue leaves disabled modules off. Hermes restores your choice on restart. Disabling a module stops its scheduler and closes its database after a short grace period for in-flight calls. The dashboard remains available during shutdown.

| Module | What it covers |
| --- | --- |
| Products and deals | Stock, prices, pre-orders, releases, discovery, second-hand search and scoring, web and news watches, mail deals, aggregator radar, browser fetch lanes, notifications, schedules and history |
| Shipments and travel | Mail parsing and import, tracking numbers, carriers, tracking and delivery estimates, delivery dashboard, incidents, notifications, trips and segments, check-in and departure reminders, travel mail, budgets and currency and time helpers |

The native interfaces are under `/products/` and `/shipments/`. Both offer Spanish and English in Settings and share the Hoard theme, the Hermes icon and the Faustus copilot. The home page uses the language saved in the browser.

## On the phone

The home page is what you need now: parcels to collect with their code, check-ins, restocks and price drops, each with its action beside it. When a trip is near or under way, its ticket goes first with times, terminal, seat and booking reference, followed by the rest of the bookings, the files, the preparations and the notes.

Four destinations stay at the bottom of the screen (Today, Shipments, Trips, Products) and every other section is in the menu. Install the page from the browser to open it like any other app.

It works without a network. The page opens with the last data kept on the phone and says since when. The trip in hand is kept whole, with its boarding passes. What you mark as received, done or prepared waits on the phone and goes out when the network returns.

**Trip files.** Add a boarding pass, a ticket or a photo to a booking or to the whole trip from the phone's files or camera, or send it from another family app. PDF pages open inside the page, with the screen kept on.

## Travel notebook

`/cuaderno/` is a page of its own, made for a phone and installable, with four buttons: Photo, Voice, Write and Gallery. It also takes what you share from the gallery or from another app.

What you leave is kept on the phone first and goes up by itself when there is a network. It is not lost if the app closes halfway, the connection drops or the server spends days switched off. Photos go up in pieces and carry on where they stopped: a light copy goes ahead and the original follows, and it can wait for wifi. The phone keeps what it already sent for a few days and puts it back if the server ever lacks it.

- **Photos.** They carry the time and place in the file, or the phone's place if you allow it. The same photo goes in only once.
- **Voice.** It is kept second by second. Boltagon turns it into text when it is running, and you can correct it by hand. The recording stays.
- **The page of the day.** At night, or when you ask, Hermes picks photos that are sharp and unlike each other, puts them in order with your sentences and your bookings and draws the map of the day. The text is your own words. The family's model can put them in order, and anything it adds is refused. You keep it, correct it by touching it or discard it, also without a network.
- **The book.** The pages one after another, to read in the browser, as a PDF, as a PDF for a printer with its cover, or as a web copy with the photos and the recordings. From the Hub a trip makes its book too, every day of it, even if nobody kept a notebook: then its bookings and maps are the book.

Everything stays on the computer where Hermes runs, in `data/journal/`. How to put it on a phone and how each part works: [Travel notebook](docs/NOTEBOOK.md).

The maps are drawn here with data from [Natural Earth](https://www.naturalearthdata.com/) (public domain) and place names from [GeoNames](https://www.geonames.org/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).

## What it does

- **Today in Hermes** brings together parcels that need something from you, trips that are close and current product alerts. **Search** finds parcels, trips, watchers and products from any page (Ctrl+K).
- **Products: watching shops** for restocks, price drops, pre-orders and launches. It compares prices with delivery to Spain, looks in other shops and in second-hand listings, reads shop mail and X accounts you choose, and tells you when an offer ends. Each alert says how much it trusts the reading.
- **Cart.** A browser extension adds one unit when the buy button wakes up and goes as far as the pay button, where it stops. Hermes never pays.
- **Shipments.** Creates parcels from your mail or from a number, estimates delivery, puts first those waiting for you (customs, address, pick-up) asks once about the ones that were due some days ago, and closes the ones nobody writes about any more.
- **Orders.** What was ordered, received and pending line by line, with partial deliveries sent to the inventory or the pantry and matched with the payment in the accounts.
- **Trips.** Bookings read from the mail or added by hand, boarding passes, preparations with dates, check-in and departure reminders, budget and shared expenses.
- **Alerts** by Windows, ntfy, Telegram, mail or the Hub's own service.

Every function, with its limits and settings, is in [docs/FEATURES.md](docs/FEATURES.md). Web research, price comparison and shops have their own [guide](docs/GUIDE.md).

## Run it

Python 3.11+. Windows notifications and desktop-browser integrations require Windows.

Windows:

```powershell
git clone https://github.com/Luissalet/HermesHoard.git
cd HermesHoard
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m hermes_hoard   # http://127.0.0.1:5221
```

Linux and macOS:

```sh
git clone https://github.com/Luissalet/HermesHoard.git
cd HermesHoard
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m hermes_hoard   # http://127.0.0.1:5221
```

Open `http://127.0.0.1:5221`. `Start.cmd` creates the environment when absent. Hermes starts without opening a window. The Hoard Hub discovers `faustus-plugin.json` and launches Hermes explicitly. The browser-based fetch tier uses Playwright with a supported installed browser or its bundled Chromium (`.venv\Scripts\python.exe -m playwright install chromium`).

The manifest's `x-knowledge` block tells the family's central memory what this app knows: the kinds it writes (`watcher`, `target`); the events it emits (`phileas.shipment.delivered`, `phileas.shipment.new`, `phileas.status`, `phileas.trip.changed`, `phileas.trip.new`); and the tables its catalog may read (`segments`, `shipments`, `trips` without their hidden columns). See the Hub's docs/KNOWLEDGE.md.

| Variable | Purpose |
| --- | --- |
| `HERMES_DATA_DIR`, `HERMES_PORT` / `--port` | Central data folder (defaults to `data/`) and listening port (defaults to `5221`). |
| `HERMES_ALLOWED_HOSTS` | Additional accepted HTTP hostnames. |
| `HERMES_URL`, `HERMES_TOKEN_FILE` | Stdio bridge URL (defaults to `http://127.0.0.1:5221`) and bearer token file (defaults to `mcp-token` inside the central data folder). Set `HERMES_URL` when changing the port and launching the bridge manually. |
| `HOARD_MAIL_REAL_HUB_URLS`, `HERMES_REAL_HUB_URL` | Additional Hub origins for direct mail access, separated by commas. |
| `HOARD_MAIL_REAL_DATA_DIRS` | Additional absolute data roots for direct mail access, separated by `;` on Windows and `:` on POSIX. The helper also accepts the installation's `data/` and absolute module folders adopted through `modules.json`. |

Without existing data, module data goes to `products/` and `shipments/` inside the central data folder. With both modules off, run `.venv\Scripts\python.exe scripts/adopt_data.py --parent ..` from the repository root if the original apps are in the same parent folder. This updates `modules.json` and leaves the original databases, mail positions, caches, browser profiles and settings in place. To relocate module data, move the complete tree under `native/<module>/data` inside the central data folder and update its `data_paths` entry in `modules.json`.

The Hoard Hub's **Run on** control can move Hermes to a DGX Spark and back. Targets that need a Windows browser window pause off Windows. Hermes cannot start on the PC while the local placement marker shows it running on another machine.

## Connect to Faustus and the Hoard family

- **MCP**. `GET /api/agent/tools` lists the combined tools and their input schemas. `POST /api/agent/call` accepts `{"name": "…", "arguments": {}}` and uses the central bearer token. The `mcp_server.py` stdio bridge lists the same catalogue with the server stopped. Calls require Hermes to be running. Disabled modules return HTTP 409 with `module_disabled`. The [native tool reference](provenance/CAPABILITIES.md) maps native and combined names. The current catalogue also includes `cart_jobs`, `cart_job_add`, `cart_job_update`, `cart_job_remove`, `hermes_modules` and `hermes_set_module`.
- **Tool groups**: watchers and targets (`watcher_*`, `target_*`, `cart_*`), events and listings (`events_list`, `events_mark_seen`, `event_dismiss`, `event_notify`, `listings_list`, `listing_set`), radar, X tips (`x_*`) and mail deals, shipments (`shipment_*`, `track_number`, `shipments_ics`, `phileas_overview`) and trips (`trip_*`, `segment_*`). Names that existed in both original catalogues (`settings_set`, `secret_set`, `scheduler_status`, `notify_status`, `notify_test`, `telegram_find_chat_id`, `runs_list`) carry a `products_` or `shipments_` prefix.
- **Health and modules**. `GET /api/health`, `GET /api/modules`, `PUT /api/modules/{id}` with `{"enabled": true}` or `{"enabled": false}` and `POST /api/modules/stop-all`. The module IDs are `products` and `shipments`. MCP uses `hermes_modules` to list them and `hermes_set_module` with `module` and `enabled` to toggle one.
- **Hub**. Hermes uses the family notification service, mail gateway and agenda. Compatibility entries keep the original module identities available for family calls and mail interests. For direct mail access, each module uses its own family identity and the mail settings in Faustus. Its parcels, trips and releases are in the Hub's calendar, also while Hermes runs on another computer; a parcel that may still take weeks is on the last day it may come.
- **Copilot**. Both interfaces carry the floating Faustus panel and keep their own conversation spaces. Text-model requests use the family's configured global model service.
- **Skills**: `hoard-daily-digest`, `hoard-what-happened`, `web-to-clean-markdown` and `unattended-brief` are offered to connecting agents.

**Addresses, related records and family links.** Shipments, trips, segments, watchers and watched products have a family address: `hoard://hermes/shipment/<id>`, `hoard://hermes/trip/<id>`, `hoard://hermes/segment/<id>`, `hoard://hermes/watcher/<id>` and `hoard://hermes/target/<id>`. The manifest (`x-family.open`) tells the Hub which page shows each one, so a search result or a link in another app opens the exact shipment, trip, segment, watcher or product. Shipment, trip, watcher and product detail pages show **Related across the family**: what the other apps know about that record. Hermes builds the question itself from the stored record and uses the stored item label or title as the query, always in the personal sphere. Tracking numbers, order references, pickup codes, addresses, prices, notes and anything from the mails behind a shipment never travel, and whatever the page sends besides the address is ignored. An address that is not one of these records is refused without asking. A `hoard://` reference saved on a bought watcher is shown as a link that opens the record in the app that owns it. Each module serves its own routes (`/shipments/api/family/…`, `/products/api/family/…`). Code: `phileas_hoard/family_related.py`, `tantalus_hoard/family_related.py`; tests: `tests/test_family_related.py`.

## Project layout

| Path | Contents |
| --- | --- |
| `hermes_hoard/` | Combined server, module lifecycle, tool catalogue and web shell. The bundled Cinzel and Source Sans 3 fonts carry their SIL Open Font Licenses. |
| `tantalus_hoard/`, `phileas_hoard/` | Native product and shipment engines |
| `ui/` | The two native interface projects. Run `npm ci && npm run build` in each project with Node.js 22.13 or later to rebuild the included assets. |
| `browser/cart-runner/` | Basket extension |
| `compatibility/` | Manifests preserving the retired identities |
| `provenance/` | Native tool reference and source provenance |
| `scripts/` | Data adoption, catalogue builder, synthetic QA server and MCP verification |
| `tests/`, `legacy_tests/` | Test suites |

```powershell
python -m pytest tests -q        # needs pytest and pytest-asyncio
python scripts/qa_server.py       # isolated data, offline module settings, fixed port 5221
```

License: MIT (see `LICENSE`).

The read-only `hermes_link_health` tool takes no arguments. Its authenticated HTTP call returns the app ID and status without checking the module data or starting the engines.

## In the family

Hermes declares what it holds and accepts (`x-family.materials`): shipments, trips, bookings, watched products and watchers can be previewed and exported from any other app, and a mail, a booking, a link, a product, a task or a file can be sent to it. An agent's changes to a trip or a shipment can wait apart as a proposal: they show in place and you keep or discard them one by one.

What an agent wrote in trips and shipments can be taken back from **Changes** in the Hub: a parcel or a trip that came from a pasted mail goes away whole, a booking that fell into a trip leaves the rest of it as it was, and the same mail can be pasted again.
