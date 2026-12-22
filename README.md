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

The options for web research, price comparison and shops are in [Research, comparison and shop tools](docs/GUIDE.md).

**Today in Hermes** brings together parcels needing action or due today, upcoming trips and current product alerts. Each item opens its detail page.

**Search Hermes** finds shipments, trips, segments, watchers and products by text, reference or tracking number. Filter by type and see details such as the retailer, date or price in each row. **Back to search** restores the query and filter.
Save a search with its type filter to run it again from the home page.
Use **Ctrl+K** from either module to go to Search. Arrow keys move between results and Enter opens a record. You can also search by an exact Hermes address.

**Recently opened** keeps the last six records opened from Search in the current browser. Open them again from Search or clear the list there.

When a family app sends an order, **Order lines** in the shipment shows ordered, received and pending quantities. Record each delivery on the same shipment. Use **Link package** to associate a partial receipt with a separate carrier shipment. The package lists the receipts it delivered. **Plan a package** assigns expected quantities to a tracked package before it arrives. The order shows quantities still unallocated and can fill the next package with them. A family order can already include the tracking numbers and planned lines. Hermes opens or creates those packages automatically. Use **Record expected delivery** on a package to record its remaining quantities, or **Record different quantities** to enter what actually arrived. Both actions link the receipt to the order lines and the package.

Open a recorded delivery to send its quantities to a pantry or inventory location, or reconcile the amount paid against a Ledger movement. Open the confirmed destination from the receipt. Choose **Send receipts to inventory** to send several partial deliveries of the same order to the same location with one action. From a package, this action sends its own receipts and displays their confirmed inventory links. **Reconcile movement** on each receipt links what was paid to the ledger and opens the confirmed movement without leaving the package.

Add a shipment's collection date to Agenda from its pickup panel. Changes received from Agenda update the date and milestone state on the original shipment.

If a family transfer is still running or its reply was lost, reopen the shipment and select **Resume** in **Family transfers**. Hermes keeps the original request and opens the destination once confirmed.

Find an inventory location, ledger movement or Atlas project by name in the shipment form, or paste its family address.

Open **Line activity** below an order line to see the quantities expected in each package and every delivery recorded for that item. You can open a package or its recorded delivery directly. **Copy line link** shares a family address that opens the line activity. The original item opens with the locator received from the source app. On a package, each expected or received item links back to its line activity. Use **Change ordered quantity** in that activity to adjust the order, including setting the quantity to zero. Recorded deliveries and package plans are kept, and the change appears in the activity. When a revised order comes in from another family app, the changed quantity is recorded with its source link.

**Today** links directly to outstanding order lines and to lines that received more than was ordered. The line shows the surplus quantity. A delivery stays there until its received quantities are recorded, even if the carrier has marked the parcel delivered. A delivered package with quantities to record opens its expected deliveries directly from Today, with the rest of the order shown separately.

Use **Add line** in an existing shipment to record the items you ordered. Link its Atlas project to send deliveries to family apps.

When reconciling a delivery, find or paste a supporting document. The receipt links to the document sent to Ledger and to the confirmed movement.

Copy a delivery's link from its receipt to open that exact delivery in the shipment.

Open **See all pending receipts** from Today to see which lines and quantities are still outstanding, including orders outside the summary. **Receipt history** searches recorded deliveries by shipment, order, item or tracking number and opens each partial receipt, including completed orders. Filter receipts by family transfers that need attention or have a confirmation. A recorded delivery can open its linked package directly. **View package history** on a package filters the list to its receipts and preserves that filter when you return from a receipt. For imported orders, results open the original order in its own app. Results also open the confirmed inventory or ledger record and let you check a transfer again if it is still pending. **Back to receipt history** restores the search, filter and receipt when returning from the shipment.

Confirmed transfers show the quantities applied by inventory and the matched and remaining amounts from Ledger when those details are available.

Use **Fill outstanding quantities** to prepare a delivery. Amounts you already entered stay in place and the draft remains editable until you record it.

Use **Correct quantities** on a recorded delivery to recalculate what is still outstanding. The receipt keeps its link and shows the previous amounts alongside any confirmed family transfers.

Use **Link item** on a purchase line to select its inventory or pantry record. New transfers of that line use the linked item's family reference.

When opening a shipment from **Pending receipts**, use **Back to pending receipts** to return to its place in the list. Select an individual article to focus the quantity for that line and return to it while it is still pending.

Use **Copy from another trip** in Preparations to reuse a checklist. Copied items start open, and due dates keep their offset from the new trip's start when both trips have a start date.

Use **Add to Agenda** on a dated preparation to link its reminder. Date and status changes sent by Agenda update that preparation in Hermes.

Open **Departure reminder** on a trip segment to choose when to set off. The time uses your device's time zone. You can complete or cancel the reminder from the same panel. Use **Add reminder to Agenda** to publish it. The panel links to the confirmed milestone, and time or status changes from Agenda appear on the reminder.

**Today** opens departure reminders directly within their segment. It shows pending reminders due within the next 24 hours or overdue by up to 24 hours.

A dated preparation alert in **Today** names and opens the first task still due in that trip.

Open **See all preparations** from Today to filter pending tasks across trips. You can open a task in its trip or complete it from the list. **Back to preparations** restores the filter and returns to the task if it is still pending.

Use **Send dated pending tasks to Agenda** to publish them together from a trip. The preparation panel shows how many are confirmed, still processing or failed.

**Products: watching shops**

Use **My searches** (`/products/#/spaces`) for separate topic cards, each with its own results, favorites, updates and dismissed items. Catalog cards check the local EUR index every 15 minutes while scheduling is active, with a quiet baseline and local updates for new matches and personal lows. Web cards store links, sources, budget and one-way travel limits. Review leads before marking them verified. Unknown costs and travel times stay pending when limited. Enter travel times manually or open the route in an external map.

**Search web** sends required keywords and extra public terms to search providers. In **Settings → Search engines**, enter a SearXNG URL with JSON output or a Brave key. Hermes queries configured providers first and tries DuckDuckGo and Bing if none are configured or they return no usable results. Daily searches are opt-in. Archiving pauses a card without losing its contents. Explore keeps its existing catalog and watchlist.

In **Explore → Orders** (`/products/#/explore?section=orders`), filter active shipments, deliveries expected today, parcels needing attention or past orders. Search by shop, item, order reference, tracking number, carrier or location. Select a parcel for its delivery estimate, last recorded location, pickup reminders and up to eight recent events. **Open tracking** opens the full Shipments record. Locations come from recorded events. Estimates can change.

**Keep exploring** suggests available products based on favorites and saved searches. Without preferences, it uses catalog deals. Each product page also suggests other items in the same language by collection or format. Each suggestion has a separate price comparison.

Open **Products → Explore** (`/products/#/explore`) to search products, collections and formats by shop, language, currency and budget. **Shops** counts available items and best prices including ties where another shop carries the same product. **This week** lists items first observed within seven days. **Deals** distinguishes a drop in the last 48 hours, a price below list and the gap to another shop. Prices exclude delivery. Open an item for up to six shops, the full comparison or page tracking. **Already purchased** records a shipment for an external purchase. **Orders** opens Shipments tracking. Hermes does not process orders or payments.

The heart saves silently. **Alert me** and **Follow search** offer an optional price ceiling, inbox updates and opt-in delivery to configured channels. **For you** applies saved searches. With the scheduler running, Hermes checks the catalog every 15 minutes. The first reading sets a silent baseline. Only new qualifying matches or lower personal lows trigger alerts. Matches from a single scan are grouped. Use **Inbox** to review changes, edit or remove follows. Optional web discovery sends search terms to external sources up to once a day per search, processing one due search per scan. Check suggestions before relying on them as offers.

Under **Products → Pages** (`/products/#/pages`), paste a product URL even before publication, or select **Track page** beside an offer in Compare. An existing target is reused without resuming paused checks. A new URL gets a stock and price watcher every 30 minutes with a quiet baseline. Page alerts are separate. Choose history only, publication and return, or also removals. Existing targets start with history only. If a purchase alert is confirmed or pending, the page change is recorded without a duplicate notification.

Removal requires two independent missing responses between one minute and one day apart. A block, network error or redirect to the homepage leaves the page unconfirmed. An intact sold-out product page with HTTP 410 remains published. **Changes only** filters for targets with transitions. Select a name to see the last 30 state records and the 30-day in-stock price range for that URL and currency. On upgrade, recognized product pages can recover up to 500 observations from the last 30 days without sending old alerts.

Open **Products → Compare** (`/products/#/compare`). Search by keywords, shop or language and group by product, shop, price, deviation from list, stock or site profile. Select a product to narrow the edition and save its list price per currency. Enter a price seen elsewhere to compare with the lowest in-stock price for a single product. Amount and percentage caps apply together. Zero means at or below list. Both caps exclude offers without a reference. Catalog prices exclude shipping.

Use **Compare delivered prices in Spain** with a postcode and province. Include translated names in parentheses, product languages or individual links. Hermes combines catalog matches and web searches, follows comparison listings and sends the destination to compatible shops for temporary one-unit cart estimates. No orders are placed. Only verified totals including delivery and mandatory charges compete. Check pending candidates separately for missing costs, stock or language evidence. Use one Shopify link to select a variant by ID.

**Include resale** checks public listings. Vinted prices separate buyer protection and advertised shipping floors. Starting prices are pending estimates and never compete with confirmed destination totals. Condition warnings, listing age and review counts describe the listing without certifying the seller. Supply complete EAN or UPC codes for extra searches by identifier.

Site profiles come from the shop catalog. Successful and failed reads measure page access. Check the actual seller before purchasing. Stock is unknown after 24 hours without confirmation. Historical radar availability can include preorders. The radar recognizes equivalent Hipercor and El Corte Inglés category links. An interruption in observations or a missing Amazon search result does not rearm the alert.

**Search other shops** finds new pages to inspect individually. When results are scarce it also checks saved suggestions and up to two matching StockTCG product tables. **Watch search daily** creates or opens a watcher by name. Review suggested pages in Watchers before adding them.
- Watchers on product pages and shop searches for restock, price changes and thresholds, pre-orders and releases, new products; a confidence score, revalidation, and an anti-scalper policy decide what is worth an alert.
- A ladder of ways to fetch a page: plain request, structured data (JSON-LD), a headless browser, and **My open window** (Brave, Chrome or Edge on this computer, read through Windows UI Automation without bringing it to the front). Each product row of a list is followed on its own, and a page that needs a human check produces one high-priority notice instead of an answer to the check. A sold-out product page that its shop answers as gone is still read as sold out, so its return counts as a restock. A product on a shop's category page counts as what that page is about (and as the one game a single-game shop sells) even when its title does not say it. A shop that publishes its catalogue as a feed is read from it: one request follows every product of a collection, sold out or not, and each one coming back is its own alert. A shop whose category pages print each product's stock on its card is followed the same way from the page itself, including a category that is still empty: the first product the shop lists there is an alert. The maker a shop names on a product counts for matching when the title does not name the game. Two watchers on the same collection share one reading, and a shop's brief "too many requests" is asked again once its hold is over instead of hours later.
- Open-window readings can be cross-checked by the configured model. When the tab is open and the Faustus browser extension responds, Hermes asks Faustus to observe without buying. Faustus can reload the tab, scroll through the list and open product pages in background tabs for a closer look. It is asked when Hermes reads something different, when a row needs a second look, and once an hour otherwise. While the extension is not connected the looks wait longer each time, and the page says since when Faustus cannot see the browser.
- An aggregator radar for trading-card and retail stock by chain, read every few minutes, with release calendars and shop stock by chain. A watcher can cover every product of a game at the chains: a chain then alerts only near the shelf price (a marketplace seller inside its site at a resale price only logs), offers under a minimum price only log, and an offer two watchers see alerts once.
- **The chains' own listings, read directly** (radar source `direct`). The defaults are El Corte Inglés's brand page (items that can be added to the basket, refreshed every 3 minutes) and an Amazon search limited to products Amazon sells itself (every 10 minutes). A qualifying product can alert before aggregators list it. When a product disappears from a complete listing, it is treated as sold out and its return as a restock. An Amazon invitation sale is treated as a pre-order. Configure listings per watcher (`radar.direct_pages`). For Carrefour, use aggregators, My open window or tips from X.
- Stock notices read from shop mail in the connected mailbox (read-only), matched to your watched products.
- An offer's alert ends with the offer: when a shop sells out again the alert leaves News, History keeps it as sold out, and a short "sold out" follow-up goes out at most once.
- **Basket**: a browser extension (`browser/cart-runner`) keeps a product page open, adds one unit when the buy button comes alive and walks the checkout up to the pay button, where it stops; it never pays. Supported shops are El Corte Ingles (product pages) and Carrefour (your lists).
- **Buying alerts for someone else**: restocks, pre-orders, sales opening and basket stages can also be mailed to extra addresses (Settings → e-mail → "Also mail buying alerts to", `notify.email.buy_also`), from the same account and in a mail of their own; other alerts stay with the owner.
- Second-hand search (Wallapop, Facebook Marketplace and others) with listing scoring, saved and gone states, and a free-books radar.
- Information sentry: page diffs, feed watches and web searches that find new URLs.
- **Stock tips from X**: a news watcher can list X accounts (`@account`) and lists. Hermes reads them every two minutes by default (Settings → X, `x.interval_s`) with its own browser and the X session you log into once ("Connect X"; on a Spark the window opens on its remote desktop in Prometheus). With "tipster accounts" on, a post with a shop link plus stock words, a price or a shop name (quoted posts included) alerts at once with the shop link, the price and the post; chatter is only recorded. The first read of an account is quiet and posts older than two hours never alert. Tools: `x_status`, `x_login`, `x_read`.
- Mail deals: wishlist matching, game-store and book-retailer offers, and a noise report for the mailbox.
- Gift-idea watchers requested by the people app, purchase matching, and budget shown in alerts.
- Mark a watcher as bought (with an optional local reference) to stop checking it.
- **Central memory** looks up or saves a watcher or product with its title, state and family address.
- **From the family** finds records in central memory. Open the result in its app or create a watcher that links back to the original record.
- Watchers with multiple targets show the lowest recorded available price in each currency, with the time checked and a link to the target.

**Shipments**
- From a watcher or watched product, **Track shipment** fills in the item and retailer and opens the saved shipment. You can add the tracking number later. The shipment links back to its source. The same operation is available as `shipment_from_purchase` over MCP.
- **Purchase expense** records the amount in the ledger and links to the transaction from the shipment.
- **Send deadline to paperwork** saves the parcel's pickup deadline and links to it. When the date changes, update the same record from the shipment.
- Parcels from shipping mail, tracking numbers detected in text, or added by hand; carriers include UPS, Correos, DHL and Amazon orders, with 17track as a source.
- **Look up a number** runs a one-off carrier query without saving a shipment.
- **Action required** lists, above everything else, the parcels that will not move until you act: customs to pay, customs documents, an address to fix, a failed delivery, and parcels waiting at a pickup point. Nothing is paid or answered for you.
- Delivery estimates that know about customs, explanations of each estimate, delivery history and statistics, and incidents.
- Delivery calendar preview and ICS download of estimated delivery dates and pickup deadlines (a snapshot, not a live subscription).
- A late parcel is announced once. A parcel read from mail that nobody writes about any more closes by itself and moves to History: 4 days after going out for delivery, 5 days after its last pickup day, or 30 days without news (60 from outside Europe or at customs) once its expected date is 2 weeks past. A new mail about it brings it back.
- Mark a parcel as received to stop tracking it and keep it in History. Use **Resume tracking** to undo a manual receipt. Merge duplicate records from the shipment details. Delivered purchases can create warranty deadlines in the paperwork app. See [Shipments and travel](provenance/phileas_hoard/README.md) for the module's settings, tools and routes.

**Trips**
- The trip list shows how many preparations are pending. Open **Preparations** to add, date, edit or complete tasks. Today shows the next deadline and opens the trip's preparation panel. Tasks follow the trip when trips are merged.
- **Archive itinerary in Documents** files the current itinerary and links to the document from the trip.
- Set a group budget in the trip's **Expenses** tab to see recorded spending and the amount remaining or over budget.
- **Family references** in the trip plan lets you search family memory or paste a family address, then attach and reopen it from the trip.
- **Copy address** is available for trips and their segments, as well as shipments, watchers and watched products. Opening a family address focuses the item. A segment address takes you to the exact segment.
- Trips with segments (flights, trains, hotels, transport) imported from booking mail or added by hand, with gate, coach, seat and class notes.
- Check-in and departure reminders, document-expiry checks, calendar export, and a budget with currency helpers.
- Expenses with people, payers and splits, rename a person, merge two trips, or split selected bookings into a new trip. Expenses can be handed to the money ledger.

**Notifications**
- Windows toast, ntfy, Telegram and e-mail, or the family hub's notification service. Hermes notification mail carries the `[Hermes]` subject prefix and the `X-Hermes` and `X-Hermes-Kind` headers. The Faustus mail helper also tries to label the sent copy **Hermes** in Gmail (search `label:hermes`).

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
- **Hub**. Hermes uses the family notification service, mail gateway and agenda. Compatibility entries keep the original module identities available for family calls and mail interests. For direct mail access, each module uses its own family identity and the mail settings in Faustus.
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
