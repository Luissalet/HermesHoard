# Hermes y Faustus

For `web_research`, use `preferred_reads` of 2 or 3 with one or two non-overlapping `preferred_domains`. Allow at least one other result after seeds and priority reads. Compare `priority.attempted` with `priority.retained`. The initial `preferred_pick` is separate from the verified final host in `preferred_domain`.

Numbered synthesis and `answer_parts` keep day numbers together with German month names and recognize common English month and version abbreviations. Check dates against the original source and distinguish an initial release from a stable release.

In `web_citation` and `web_synthesis`, `jump_url` can link to quoted public text or a PDF page. Check `jump_kind` for `text` or `pdf`. Keep the original URL, snapshot and offsets for verification. Browsers can miss a phrase or select another occurrence. A live page can change.

In `offer_research`, set `amazon_catalog=true` to send the product term to Amazon.es and read one public results window. Repeat it with the continuation. Inspect `store_coverage.amazon_catalog`, `checked_amazon` and `issues`. Links and advertised prices cannot confirm delivery. Links-only mode skips this search.

In `offer_research`, set `product_paths=true` to add a store path search. It can be combined with `expand_stores` and is ignored with `search=false`. Inspect `store_coverage.product_paths`, `checked_paths` and `issues`. A path is a discovery hint, never a quote.

For games, specify the base edition and language in the query. For whole beans include weight. In `offer_research`, inspect `product_criteria` and `languages`. Search terms can be shorter than the requirements verified on an offer.

With search enabled, set `expand_stores=true` in `offer_research` for up to three short Spanish searches. Supplied links stay first. Additional sites precede repeat visits. Repeat the flag on continuation. `store_coverage` counts candidate and checked hosts (ignoring www), including failed attempts. `additional_candidates` counts retained links attributed to the extra search. None of these counts confirms a price.

For a supplied GTIN or an ISBN in `offer_research`, check `identifier_checks`. Each observation requires the code in the URL path and a literal match in a readable Magellan snapshot. `start` and `end` locate the identifier in Unicode characters. Check `matched_pages`, `attempted` and up to three sources per code. `terms_present`, `terms_missing` and `mixed_titles` compare words only. `code_seen` means an ISBN without title terms. `unconfirmed` has no usable page match. No substitution or price is inferred.

For `web_search` and `search_space_scan` with channels, `web_evidence` and `search_space_evidence`, pass optional `include_domains` (1–6) and `exclude_domains` (up to 32) as ASCII host names. Omit unused lists. Subdomains match and exclusions win. Repeat filters for each call. Check `outside_domains` after redirects. These rules restrict evidence, not network access.

For a portable copy of a synthesis or comparison, set `report_language` to es or en in `web_synthesis`. This selects the labels. Claims and quotations keep their original language. The response includes report_files with file name, MIME type and SHA-256. HTTP includes base64 data. MCP supplies two embedded resources keyed by the hash. Inspect the interpretation and links before sharing.

For `web_synthesis` findings, set `numbered=true` to select original spans by number instead of asking the model to reproduce text. Omit criteria. Up to 400 spans are allowed. The quote_id is local to this response. For verification retain the URL, snapshot, text_sha256, start, end and literal text. Inspect each interpretation against its evidence.

For proximity search use `web_recall` with exact=true and near, a second literal phrase of up to 240 characters. Check nearby.start, end, near_start and near_end as absolute half-open Unicode ranges, and gap as the distance between phrases. Pairs can appear in either order. A match does not imply a semantic relationship.

For separated matches in `web_recall`, set exact=true and passages_per_query from 2 to 5. Each passage then includes occurrence_index and occurrence_total within its reading for this query. The sample can omit intervening matches. Keep the original URL, snapshot and text_sha256 when passing selected spans to web_synthesis.

Use `web_recall` with 1 to 12 readings (url, snapshot, text_sha256), queries (1 to 3) and optional exact. Repeat the original domains, date range and resolve_doi options. Each snapshot must be distinct. Rows correspond to the supplied order, including unavailable versions. Only the pinned text is searched. Verify selected passages with web_citation before drawing conclusions.

To locate another passage in the same reading, call `web_occurrence` with `url`, `snapshot`, `text_sha256`, the domain filters, a literal `query` and optional one-based `occurrence`. Inspect `total`, `state` and `source_truncated`. Only `verified` includes a checked `passage` for `web_synthesis`. The match itself spans [`match_start`, `match_end`) in the complete captured text.

In `web_citation`, set `context_chars` up to 2000 per side. To quote a different span, repeat the request with `excerpt` containing up to 1500 characters from that context and `excerpt_start` (absolute Unicode position, required for repeated text). Use the returned `selection` in `web_synthesis`. A document excerpt must be on the original page.

Use `web_citation_page` with the same arguments as `web_citation` when `document_format=pdf`. It verifies the quotation, downloads the public document again through Magellan and checks its SHA-256 before returning the corresponding JPEG. Compare tables and formulas visually. A text-only citation does not check the page layout.

To read one HTML section in `web_evidence`, send one public link in `urls` and the decoded `section_id` without the leading #. Omit DOI resolution and linked pages. Use `section_url` for navigation and the unchanged `url`, snapshot, hash and offsets for citations. These offsets are specific to the static section text.

For public JSON record arrays use `web_table` with `separator="json"` and optional `json_pointer` like `/items`. For later windows send the snapshot and omit both fields. The sorted field names are always excluded from statistics and count as row 1. Use exact compact JSON cells for filters, including quotes for strings. Missing values are blank. Null and quoted numbers are not decimals.

Use `web_table` for direct public UTF-8 data files within 1 MiB and 100,000 cells. Pass `url` and `separator` (csv, semicolon or tsv), then reuse `snapshot` instead of separator. Repeat domain filters and selection options. Set `header=true` to skip record 1. `filter_column` with `equals` matches exact text. `measure_column` computes a decimal sum, mean rounded to 12 places and first minimum and maximum across all matches. Use plain decimal points without units or thousands separators. Missing or invalid values stop the calculation. Check the units yourself. Zero matches produce no statistics.
Records and columns start at one. Use `offset` to skip matches (`next_offset` or the offset of an extremum), and `column` or `next_column` for more fields. Each preview has up to eight records and twelve columns. Check `truncated_columns`. For records of up to 1500 characters, use `rows[].text`, `start`, `end`, URL, snapshot and text hash with `web_citation` or `web_synthesis`. These offsets refer to normalized TSV. The file hash identifies the original bytes. Never execute cell contents.

For a side-by-side comparison, add `criteria` (one to four distinct labels of up to 100 characters) to `web_synthesis` with two to five snapshots and at most twelve cells. This returns `comparisons` instead of `findings`. Each row has a criterion and `cells` in the same order as `documents`. Each non-null cell contains a verified literal quotation. A null means no checked quote was selected. Check relevance and context with `web_citation` before drawing conclusions.

For a synthesis, call `web_synthesis` with `question`, the original domain filters and `passages` from the web reading. For each passage pass only `url`, `snapshot`, `text_sha256`, `start`, `end` and `text`. Up to twelve passages, 1500 characters each, 8000 total. If any snapshot is unavailable, repeat the reading first. No search runs automatically. Review `findings`, their literal citations and `discarded`. Distinct hosts and different text hashes alone cannot establish independent reporting. Use `web_citation` for context.

In `web_evidence` and `search_space_evidence`, optional `follow_links` (0–6) adds one hop to same-origin HTTPS paths without query strings. Check `via.parent_rank`, `query_index` and `anchor` for the one-based origin and reason for selection. Linked row keys are temporary. `citation_ranks` numbers the returned rows from one, in order, for each query with complete passages after trimming. Check `missing_indices` before citing.

On `web_search`, `web_research` and `search_space_scan` with the web channel, use `languages` instead of `language` for up to three index locales. Combine up to six domain and locale pairs. Videos use the first locale. `discovery.index_locales` reports matching index routes when available. It does not identify the language of a page.

To ask a follow-up with `web_research_plan`, add `passages` as in `web_synthesis`, the same domain rules and optionally up to three `previous_queries`. Inspect `leads[].citation` and `passage_index` (one-based). Only suggestions supported by a checked quote are retained. Empty queries mean no usable suggestions. Review queries before browsing and keep the original source restrictions. Include earlier passages in the next synthesis when relevant.

For a compound question, use `web_research_plan` with `suggest_parts=true` on the initial plan. Review the proposed `answer_parts` for completeness and precision. Pass the approved, nonempty list to `web_research` with the original `answer_question`, or to `web_synthesis` with the original `question`. Keep the labels separate from public queries.

For an initial `web_research_plan`, set suggest_sources=true to get languages and preferred_domains. Review both before using nonempty lists in `web_research` with the web channel. Preferred domains (up to two) do not replace include_domains or exclude_domains. Repeat those restrictions for each request. The preferred_domain field on a readable row identifies a matching final host, including subdomains. Check authorship separately.

Call `web_research_plan` with a `question` to prepare up to three public queries and local phrases without browsing. Review and edit the suggestions before passing `queries` and nonempty `passage_queries` to `web_research`. Preserve domain filters. Use the original question in `web_synthesis`.

In `web_research`, optional `seed_urls` specifies up to five distinct public HTTPS references within `limit`. They share the reading budget and domain and date restrictions with discovered sources. Inspect `references` for the state and optional selected row key of each. `seed_index` is the one-based input position. Use `web_evidence` for links alone.

To track several facts, pass `answer_parts` to `web_synthesis` without criteria or to `web_research` together with answer_question. Supply one to four self-contained labels up to 140 characters each. Check findings by one-based part_index, part and literal value. The value occurs within a cited text. Review whether it actually answers the question. Use pending_parts for a follow-up. For web_research these fields are under answer. A pending synthesis leaves all parts open.

Add `answer_question` to `web_research` to request a numbered synthesis after discovery. Only the explicit search queries go to the search provider. Hermes rechecks up to eight passages across sources and includes up to 240 nearby characters per side within a page. Inspect `answer_selection` in model order and `answer.status`. Review the interpretation of cited findings. An insufficient answer or no_passages calls for different evidence. For pending, check code and retry_after_s and reuse the returned readings with web_synthesis. Matching a phrase does not establish an answer.

Use `web_research` for one to three distinct public queries. To choose quotes independently, add `passage_queries` with one to three distinct phrases up to 180 characters each. Only `queries` from the request go to the search providers. In this mode the response returns those searches in `search_queries`. Read response `queries`, `citation_ranks` and `missing_indices` against the local phrases. The default web channel, four results and eight attempts can be changed through `channels`, `limit` (1–5) and `read_budget` (limit through 12). Check `attempted`, `provider_issues`, `skipped`, `stop_reason` and `omitted`. Each list in `citation_ranks` identifies rows by their original one-based key for that query after trimming. `missing_indices` lists queries with no complete passage returned. Check relevance separately. On this tool and both evidence tools, `resolve_doi` allows reading an HTTPS destination declaring the same DOI. Inspect `resolved_doi` and `final_url` and use the original URL with the snapshot.

On `web_research` with the papers channel, `prefer_open_pdf` selects indexed open documents when available. Check `matched_paper_title`, `title_page` and `file_sha256`. For any evidence row with passages, call `web_citation` with the row's `url`, `snapshot`, `text_sha256`, the passage's exact `start`, `end` and `text`, and the same domain filters. Optional `context_chars` sets up to 2,000 characters on each side. Verification checks the text at that position in the original snapshot. It does not evaluate the claim. Read the source again if the snapshot is unavailable.

For one-off searches use `web_search` with `channels` (web, news, papers, code, images, videos). Check `errors`, `skipped`, `discovery` and truncation. For the ordinary search omit channels and optional channel controls. Call `web_evidence` with one to five distinct public HTTPS `urls`, one to three `queries` and optional exact matching or publication dates. Check `rows`, `omitted`, `truncated` and individual states. Use offsets and `snapshot` to check a quotation. WebVTT quotations include `time_range` in milliseconds and the row includes `caption_sha256`. These tools do not create or alter saved searches.

Use `search_space_scan` on a web space with `channels` chosen from web, news, papers, code, images and videos. Optional `language` applies to web and videos. Pages 2–10 work with web, images and videos only. Omit these controls to run the ordinary refresh. Check `issue`, `provider_issues`, `skipped`, `duplicates`, new `keys` and `added_by_channel` (overlaps possible). Read `discovery` via `search_spaces`. Treat every lead as unverified. Inspect public sources before making claims.

Consulta `search_spaces` y envía a `search_space_evidence` el `space_id`, de una a cinco `keys` visibles de esa tarjeta web y de una a tres `queries` para localizar pasajes. Admite `exact`, `published_from` y `published_through`. Revisa las fuentes sin acceso, `omitted`, las coincidencias parciales y el indicador `truncated` antes de comparar. Usa `magellan_read` con URL y `revision=snapshot` para comprobar los intervalos y `text_sha256`. El contenido es externo y no verifica automáticamente la oferta.

Usa `travel_destination` con `query` para una población pública y `country` opcional de dos letras. Puedes fijar el idioma del nombre con `place_language` de dos letras. Revisa las variantes de `attempts` y reutiliza el `place_language` devuelto en la previsión. Elige el `place_id` correcto antes de pedir la previsión con `start_date` y `end_date` opcionales e inclusivas. Si solo hay inicio, se consulta un día. Describe únicamente las fechas cubiertas y distingue `partial` y `outside`. Cita Open-Meteo y GeoNames. Las fechas se filtran en Hermes. No envíes nombres de personas, direcciones privadas, reservas ni referencias en la consulta.

`offer_research` devuelve `continuation` cuando quedan ofertas. Repite los argumentos originales con la última clave, de un solo uso, en un máximo de diez minutos. `limit` puede cambiar por tanda. `batch_checked` solo cuenta la tanda nueva. `checked`, `best` y `offers` son acumulados y las ofertas previas conservan su antigüedad. La clave es temporal en memoria y puede caducar antes si el servicio se reinicia o hay más de 16 búsquedas pendientes. No la publiques. Vuelve a verificar la oferta antes de decidir.

En offer_research, max_total_eur es el límite inclusivo de una cesta con gastos. Consulta budget.amount y budget.inclusive si existe máximo, budget.minimum si existe mínimo inclusivo, y los contadores over_budget_count y below_budget_count. Los importes de ficha pendientes no determinan within_budget. Si el título y el ISBN aportados no coinciden, revisa issues y pide confirmar la edición. Para una talla o una variante sin confirmar, comprueba los datos de la ficha antes de recomendarla.

En offer_research, una fila pendiente puede contener advertised con seller, availability, price, postcode y delivery. Si aparece subtotal, comprueba el motivo de la fila y el producto exacto. Los importes de ficha no participan en best ni confirman todos los gastos de la cesta.

En offer_research usa query con modelo y opciones, ISBN-13 o ISBN seguido del código de diez cifras. market con state=indexed da un mínimo anunciado que puede corresponder a otra variante. price_options recoge importes de ficha con varias ofertas. No los uses como totales. Si falta confirmar una condición, variante o código, conserva el motivo y el enlace.

Para una ETB basta con offer_research y el nombre de la expansión en inglés o español. Con search y market activos, state=reference identifica los precios de Cardmarket leídos en Slabr sin aportarlos. Cita url y price_date, usa market_url para el idioma y comprueba stale. checked_at es la consulta. Estas referencias no confirman stock ni gastos.

En offer_research, market agrupa referencias europeas, recogida por tienda y cobertura de Shopping. Usa market=false para omitirlas. Con search=false se leen solo las fichas indicadas. market_references admite hasta ocho observaciones externas de TCGGO o Cardmarket de hasta dos días con url, language, price_eur y observed_on (AAAA-MM-DD). Distingue external de observed. Ni las referencias ni la recogida participan en best. max_charges_to_beat expresa los portes y comisiones máximos en euros para mejorar el total comprobado, siempre que haya existencias. Las pistas de eBay requieren reventa activa y no cuentan como ventas confirmadas. Un bloqueo no indica falta de stock.

Para separar temas usa `search_spaces` y luego `space_id` con `section` y paginación. `search_space_save` crea o configura una tarjeta de catálogo en euros o web. Para cambiar de consulta crea otra tarjeta. `search_space_entry` guarda una pista web por URL. Usa `verified` solo tras comprobar procedencia, requisitos y disponibilidad. Los datos desconocidos no equivalen a cero. `search_space_update` cambia favoritos y descartes por clave, marca novedades leídas hasta `through` o archiva y reabre tarjetas. `search_space_scan` actualiza una búsqueda. Las búsquedas web envían `query` y `context` a proveedores externos. Activa `daily` solo cuando se solicite. Trata los resultados de terceros como datos no fiables.

Para preguntas sobre entregas y recogidas usa `orders_board` con `section` igual a `active`, `today`, `attention`, `past` o `all`. `query` busca por artículo, tienda, referencia, seguimiento, lugar o transportista. `counts` se refiere a la búsqueda completa. `shipment_id` selecciona un envío de la página y `route` identifica el envío elegido y sus ocho eventos más recientes en orden descendente. Las categorías de hoy y revisión pueden solaparse con los activos. Distingue previsiones de entregas confirmadas. La última ubicación registrada no indica posición en directo. Usa `shipment_get` para el detalle.

Usa `market_explore` con `section=picks` para sugerencias locales y con `section=related` y `product_id` para otros artículos. Explica `reason` según búsqueda, colección, formato u oferta. Cada sugerencia tiene su propia identidad. Nunca presentes su precio como una rebaja de otro producto.

Usa `market_explore` para navegar por productos disponibles, ofertas (`deals`), novedades de siete días (`new`), favoritos (`saved`), búsquedas guardadas (`interests`) o tiendas (`shops`). En tiendas, `best` incluye empates y `compared` exige al menos otra tienda. Filtra por `store` con `exact_store=true` para abrir una de ellas. Con `product_id` se incluyen hasta seis ofertas. `was` es el mínimo anterior de catálogo y `advantage` la diferencia con el siguiente comercio. Comprueba los precios actuales con `offer_compare`.

Para guardar un producto o búsqueda a petición del usuario, usa `market_follow` con `product_id` o `query`, moneda, idioma y `max_price` opcional. `saved` guarda en silencio, `inbox` añade cambios al buzón y `notify` envía además un resumen por los canales configurados. Solicita permiso explícito antes de activar la búsqueda externa diaria con `web=true`. `market_feed` devuelve seguimientos, cambios y posibles tiendas sin verificar. `market_seen` marca hasta `through_id` inclusive y `market_unfollow` retira el seguimiento y su historial de buzón. Para compras externas usa `shipment_from_purchase` con una ficha vigilada o `shipment_add` con el número de seguimiento y consulta `shipments_list`. Hermes no compra ni procesa pagos.

Para preguntas sobre fichas que aparecen o desaparecen usa `page_status`, con `changes_only`, `state` o `query`. Con `target_id` incluye hasta 30 registros y el mínimo y máximo en stock de 30 días para la URL y moneda actuales cuando hay muestras. `status` refleja la última comprobación y `state` el último estado confirmado de publicación. Una ficha publicada puede estar agotada. `pending` necesita otra lectura y `uncertain` significa que faltan pruebas. `page_track` acepta `target_id` o `url` y exige `alerts` con valor `silent`, `appearance` o `changes`. Una URL nueva crea un vigilante con seguimiento de stock y precio. Usa esta escritura solo cuando se solicite la vigilancia. Los eventos son `PAGE_APPEARED`, `PAGE_REMOVED` y `PAGE_RETURNED`.

Para calcular una compra de una unidad con entrega en España usa `offer_research` con `query`, `postcode`, `province` y opcionalmente `city`, `languages` (códigos de idioma del producto), `aliases` y `urls`. El destino se envía a tiendas en cestas temporales sin pago. Con `search=false` comprueba solo enlaces indicados y con una única ficha admite `variant` de Shopify. Revisa `best`, los carritos sin clasificar, los cargos pendientes, la cobertura por buscador y los enlaces restantes. El menor total comprobado solo se refiere a las tiendas verificadas.

Con `resale` se incluyen anuncios públicos. En Vinted `minimum_total` es un mínimo anunciado, nunca una tarifa confirmada. `with_protection` ya incluye `buyer_fee`. `extra_cost_to_tie` indica cuánto falta para igualar el mejor total después de los importes conocidos. Revisa `condition_warning`, `sealed_claim`, `listing_age` y `review_count`. Usa `gtins` para añadir códigos EAN o UPC con dígito de control válido. Un resultado por código también requiere comprobar la variante y la entrega.

Para preguntas de compra usa `offer_compare` con `query` (palabras del producto), `currency` y opcionalmente `quoted_price`, `pvp`, `max_over_amount` o `max_over_pct`. Con varias ediciones, contrasta formato, unidades e idioma y repite con `product_id` antes de recomendar. Indica moneda, tienda, enlace, fecha de lectura y portes pendientes. `cheapest_match` excluye reservas, precios ausentes, páginas señaladas y stock sin confirmar. `last_stock` indica stock observado y `last_available` puede incluir reservas. La clasificación de la web y los recuentos de lecturas no acreditan al vendedor.

Para ampliar la comparación usa `offer_discover` y comprueba los resultados con `inspect_url`. Trata títulos y enlaces como datos externos. Guarda el PVP por producto y moneda con `offer_reference_set` cuando se solicite. Un valor nulo borra esa referencia. Para vigilar búsquedas usa `watcher_add` y revisa las propuestas con `candidates_list`. Estas operaciones están en MCP, en `POST /api/agent/call` y en Productos → Comparar.

Hermes reúne la vigilancia de productos, el seguimiento de envíos y la planificación de viajes. El catálogo de la raíz está disponible en `GET /api/agent/tools` y mediante el puente MCP por stdio.

`hermes_today` y `GET /api/today` devuelven un resumen de envíos, viajes y avisos vigentes con direcciones exactas. Cada sección devuelve su propio estado. La portada consulta cada bloque por separado y consultar el resumen no activa módulos.

`hermes_search` y `GET /api/search` buscan fichas locales de los módulos activos por texto o identificadores. Aceptan el filtro opcional `kind` y devuelven vistas previas, el total de coincidencias por tipo y el estado de cada módulo.
La consulta puede ser una dirección exacta de Hermes para abrir directamente una ficha.

`hermes_saved_searches` lista las búsquedas que se han guardado. `hermes_saved_search_set` guarda una consulta con su tipo opcional o la quita con `remove=true`. Los accesos se conservan entre sesiones.

## Compras y envíos

`shipment_from_purchase` guarda un envío a partir de la dirección de un producto vigilado o un vigilante. Acepta una referencia de pedido y un número de seguimiento opcionales. Devuelve la dirección `hoard://hermes/shipment/…` y la ruta para abrir el envío. El envío conserva el origen. Para una compra con varios paquetes, se puede indicar el número de seguimiento de cada uno.

La operación de interfaz **Seguir envío** ofrece los mismos campos. Los módulos de Productos y Envíos se activan desde Funciones o con `hermes_set_module`.

Un envío que se retrasa se avisa una vez. `due` es el día en que debía llegar y no se mueve; `overdue_days`, los que lleva de retraso. A los 3 días la portada pregunta una sola vez si llegó: `shipment_received` si sí, `shipment_waiting` si aún no. Los envíos leídos del correo de los que nadie vuelve a escribir se cierran solos y pasan al historial, sin aviso: a los 4 días de estar en reparto, a los 5 de acabar el plazo de recogida, a los 10 de cuando debía llegar si nadie ha escrito desde entonces (30 si cruza aduana), o tras 30 días sin noticias (60 si vienen de fuera de Europa o están en aduanas) cuando la fecha prevista pasó hace dos semanas. Un correo nuevo lo devuelve como estaba y `shipment_update` con `archived=false` también. `housekeeping_run` hace esa revisión ya y devuelve cuántos ha cerrado en `closed`; por sí sola se hace cada hora. Los envíos añadidos a mano no se cierran. Los pedidos de tiendas que solo venden códigos no cuentan como envío. `shipments_list filter=closed` enseña los cerrados. Un correo dudoso que nadie decide sale de la cola a los 10 días (30 los de viajes) y se puede recuperar en la lista de correos.

`shipment_expense_save` registra el importe de un envío en el libro de cuentas, usando la cuenta y categoría indicadas. Devuelve la dirección del movimiento y recupera el existente en un reintento. El importe se expresa en la moneda de la cuenta.

`shipment_pickup_deadline_save` envía el plazo de recogida que consta en el envío al gestor de papeleo. Devuelve la dirección del plazo y su fecha. La siguiente llamada actualiza el mismo plazo y conserva la dirección del envío como origen.

`track_purchase_lines` recibe un pedido de familia y devuelve la referencia del envío. `payload.packages` admite paquetes con `tracking_number` y `lines` con `line_id` y `quantity`. Hermes reutiliza o crea la ficha del paquete y devuelve su referencia en `details.packages`. `shipment_receive_lines` registra una entrega parcial y `shipment_purchase_lines` devuelve el total recibido y pendiente por línea. `family_delivery_get` recupera el recibo original por identificador de petición.

`shipment_package_plan_set` guarda las cantidades previstas de cada línea del pedido para el paquete indicado. `shipment_purchase_lines` y `shipment_package_receipts` muestran la previsión y lo ya recibido. `package_allocation` en el pedido indica las cantidades pendientes que ya tienen paquete y las que aún faltan por repartir. `shipment_receive_package_plan` registra lo que aún falta de un paquete y devuelve la referencia de la recepción enlazada. Puedes indicar `lines` con las cantidades efectivas para registrar una entrega parcial.

`shipment_receipt_package_set` vincula una recepción a su paquete de seguimiento. Una cadena vacía en `package` quita el vínculo. `shipment_package_receipts` lista las recepciones del paquete con su enlace exacto.

`shipment_send_delivery_lines` envía las cantidades de una recepción a una ubicación de despensa o inventario. `shipment_reconcile_receipt` concilia los importes de esa recepción en unidades monetarias menores con un movimiento. Ambas herramientas conservan la referencia confirmada por el destino. `shipment_package_receipts` muestra las conciliaciones confirmadas con la URI y el localizador del movimiento.

`shipment_receive_lines` y `shipment_receive_package_plan` aceptan `received_on` para apuntar el día en que llegó la entrega. Las líneas de `track_purchase_lines` pueden llevar `title`, que se muestra en la ficha y viaja al inventario. Si el destino rechaza un envío, se puede repetir con otros importes o cantidades.

`shipment_send_receipts_inventory` envía las recepciones de un pedido a la ubicación indicada. Si indicas `package`, solo se envían las recepciones vinculadas a ese paquete. Devuelve cada resultado y el total de envíos confirmados, en curso, con error o ya dirigidos a otra ubicación.

`shipment_pickup_to_agenda` envía la fecha de recogida a Agenda con un hito estable. `agenda_apply_change` aplica una edición recibida de Agenda al envío original y devuelve su localizador y revisión.

`shipment_transfers` lista los envíos a la familia en curso o sin confirmar. `shipment_transfer_resume` continúa una petición guardada y recupera su referencia confirmada.

`shipment_destination_search` busca ubicaciones, movimientos o proyectos para un envío. Devuelve la dirección y, cuando la memoria los ofrece, el localizador y la revisión.

`hermes_today` muestra recepciones pendientes en Envíos. El motivo `purchase_receipt` incluye el número de líneas pendientes y, si queda una sola, la cantidad y su unidad. `purchase_surplus` indica cuánto se ha recibido de más y abre la línea exacta. La misma cantidad figura en `extra_received` al consultar la línea. `package_receipt` lleva a la previsión de un paquete entregado que aún tiene cantidades por registrar.

`shipment_purchase_line_add` añade una línea a un envío existente. `shipment_purchase_project_set` asocia el proyecto que se usará al enviar sus recepciones a la familia.

`shipment_reconcile_receipt` admite un `document` opcional y conserva la referencia del justificante junto al movimiento confirmado. Puedes buscar documentos con `shipment_destination_search` y `kind: "document"`.

`shipment_purchase_lines` añade `activity` a cada línea con los paquetes previstos, sus cantidades previstas, recibidas y pendientes, y las entregas registradas de esa línea. Una entrega sin paquete devuelve `package: null`. Cada línea devuelve `reference` con localizador `line:<identificador>` y su `url` exacta para abrir el recorrido. `shipment_package_receipts` devuelve esa dirección por línea tanto en los paquetes previstos como en las recepciones registradas. `shipment_purchase_quantity_set` cambia `quantity` de la línea `line_id` del envío `shipment`. Admite cero y conserva las recepciones y las previsiones. `activity.changes` devuelve los cambios con su fecha, cantidad anterior y cantidad nueva. Si el cambio llega por `track_purchase_lines`, también devuelve `source` con la referencia que envió la nueva cantidad. Una línea importada admite cantidad cero y conserva sus recepciones anteriores.

`shipment_purchase_lines` devuelve una dirección web relativa `url` por recepción que abre y enfoca esa entrega en la ficha.

`hermes_pending_receipts` pagina los pedidos con algo por recibir. Devuelve cada línea pendiente con su cantidad y unidad, más el enlace a las líneas del envío. Cada artículo incluye también su propia dirección con `line` para abrir su cantidad.

`hermes_receipt_history` busca recepciones por envío, pedido, artículo o número de seguimiento. `package` incluye el vínculo a la ficha del paquete cuando existe. También puedes pasar `package` como parámetro para limitar el historial a esa ficha sin usar su número de seguimiento. Devuelve la fecha, las cantidades vigentes y el enlace a cada entrega parcial, incluidas las de pedidos completados. `view` combina la búsqueda con el filtro `open` para envíos por resolver o `confirmed` para recepciones con alguna confirmación. `order_origin` contiene la URI, el localizador y la revisión del pedido importado cuando tiene un origen distinto de la ficha de Hermes. `transfers` recoge el estado y la referencia confirmada de cada envío a inventario o al libro de cuentas. Usa `shipment_transfer_resume` para recuperar un envío en curso. Si indicas `shipment` y `receipt`, el historial devuelve la página que contiene esa recepción cuando coincide con la búsqueda y el filtro.

La ficha de la recepción toma el resultado del campo `details` confirmado por el destino. Inventario ofrece `applied` y Ledger devuelve `matched_minor` y `remaining_minor` en la unidad menor de la moneda.

**Rellenar cantidades pendientes** prepara los campos de una recepción en la ficha. Las cantidades llegan a `shipment_receive_lines` al registrar la entrega.

`shipment_correct_receipt` aplica cantidades absolutas a una recepción en Hermes. Conserva su localizador y su enlace. Los reintentos de una transferencia recuperan el recibo original del destino.

`shipment_purchase_item_set` vincula una línea al artículo que se usará en nuevas transferencias. `shipment_destination_search` permite buscarlo por nombre con `kind: "inventory_item"`.

`hermes_pending_receipts` acepta `shipment` para recuperar la página que contiene ese envío al volver de su ficha.

`trip_preparation_sources` lista los viajes con preparativos reutilizables. `trip_preparations_copy` copia los preparativos al viaje actual, adapta las fechas al nuevo inicio cuando sea posible y evita duplicarlos en un reintento.

`trip_preparation_to_agenda` publica el recordatorio de un preparativo con fecha. `agenda_apply_change` aplica los cambios que vuelven de Agenda, tanto a las recogidas de envíos como a los preparativos de viaje.

`segment_departure_set` guarda un aviso personal de salida en un tramo. Acepta `start` como fecha y hora con zona horaria, y `state` con los valores `planned`, `done` o `cancelled`. `segment_get` lo devuelve en `extra.departure_plan`. Puedes cambiar el estado de un aviso existente indicando solo el tramo y el estado. `segment_departure_to_agenda` publica o actualiza el hito `departure-plan` y devuelve su referencia confirmada. Usa el proyecto de Agenda del viaje cuando está enlazado y acepta `project` para elegirlo si hace falta. `agenda_apply_change` aplica los cambios de ese hito al aviso personal.

`hermes_today` incluye los avisos de salida pendientes en las 24 horas anteriores y posteriores a la consulta. Cada aviso devuelve su hora en `starts_at` y un enlace directo al panel del tramo.

Los avisos fechados de viaje en `hermes_today` incluyen el título y el enlace del preparativo pendiente que vence primero.

`hermes_preparations_board` pagina los preparativos pendientes de los viajes activos. Puedes filtrar por vencidos, próximos o sin fecha y completar una tarea con `trip_preparation_set`. Si indicas `trip` y `task`, devuelve la página que contiene ese preparativo cuando sigue pendiente y coincide con el filtro.

`trip_preparations_to_agenda` envía juntos los preparativos pendientes con fecha de un viaje. Devuelve el resultado de cada tarea y los totales confirmados, en curso y con error.

`watcher_get` incluye `best_prices` en los vigilantes de disponibilidad. Cada moneda tiene su mejor oferta registrada con estado de compra, hora de lectura e identificador del producto.

## Preparativos de viaje

`trip_preparations` lista los preparativos, los que quedan pendientes, el próximo vencimiento y los retrasos. `trips_list` y `trip_get` incluyen estos datos en la ficha del viaje. `trip_preparation_set` añade un preparativo por título o modifica uno existente mediante su identificador. Acepta una fecha opcional `due` en formato `AAAA-MM-DD` o una cadena vacía para quitarla. También puede marcarlo como hecho, reabrirlo, renombrarlo o quitarlo.

`trip_itinerary_archive` archiva el itinerario como texto en la biblioteca de documentos. Incluye la dirección del viaje, las fechas y los tramos vigentes. Devuelve la dirección del documento y la conserva en el viaje.

`trip_budget_set` fija o quita el presupuesto de grupo en la moneda del viaje. `trip_expenses` devuelve el importe y el margen frente a los gastos registrados.

`trip_family_search` busca elementos en la memoria de la familia. `trip_family_source_set` adjunta o quita una dirección del plan y `trip_get` devuelve las referencias guardadas.

## Cuaderno de viaje

`notebook_days` y `notebook_day` dan los días de un cuaderno y lo que se dejó en cada uno, con su hora, su lugar, sus reservas y el texto de su página. `notebook_add` deja una frase, o una foto o una grabación por su ruta: solo lo que la persona pide guardar y con sus palabras. `notebook_set` corrige una nota, la deja fuera de la página o la elimina.

`notebook_page` prepara la página de un día o decide sobre ella con `keep`, `discard` y `undo`. `another` cambia la composición, `add` mete lo que llegó después y `tidy` ordena las frases con el modelo de la familia: si aparece una palabra que no es de la persona, se queda el texto de antes. `notebook_page_set` corrige el título, un párrafo o una foto. Para proponer en vez de cambiar, abre `proposal_open` sobre la `uri` de la página. Sus sitios son `title`, `blocks/<id>/text`, `photos/<id>/caption` y `kept`.

`notebook_export` saca el libro en `pdf`, `print`, `web` o `markdown`, entero o de un solo día. Con `trip`, el libro de ese viaje con todos sus días: las páginas que tenga y, en los demás, lo que se dejó y las reservas. Sale aunque nadie llevara cuaderno, y no guarda nada.

Por la noche Hermes prepara las páginas que faltan y abre una propuesta por cada una. La persona la conserva desde el cuaderno o desde la lista de propuestas. No escribas en una página lo que la persona no ha dicho.

Las direcciones son `hoard://hermes/notebook/<id>`, `hoard://hermes/page/<cuaderno>~<AAAA-MM-DD>` y `hoard://hermes/note/<id>`. Un cuaderno y una página se convierten en PDF, en una copia web o en Markdown. Una foto, una grabación o un texto de otra app entran con `accepts`.

## Direcciones y memoria central

`segment_get` devuelve el tramo, su viaje si lo tiene y su dirección estable. Las fichas de envíos, viajes, vigilantes y productos consultan **Relacionado en la familia**. Las cinco clases de elemento se pueden abrir desde su dirección o copiarla desde su ficha.

Desde Buscar, **Fichas recientes** guarda en el navegador las últimas fichas abiertas por esa persona y permite volver a ellas o borrar la lista.

`HERMES_KNOWLEDGE_BACKEND=shadow` contrasta si los envíos, viajes y tramos consultados aparecen en el catálogo central. La respuesta de detalle se sirve desde Hermes.

`product_memory_get` consulta la ficha central de un vigilante o producto a partir de su dirección. `product_memory_save` publica el título, el estado y la dirección en el ámbito personal. Si el servicio no responde y el cliente conserva el envío, la operación devuelve `queued`.

`watcher_family_search` busca fichas de la familia en la memoria central. `watcher_from_family` lee la ficha de origen, crea o recupera el vigilante y devuelve la dirección exacta en Hermes. El vigilante conserva un enlace de vuelta y publica la referencia mediante el servicio de enlaces de la familia.

## Referencias de precio y sesiones guardadas

El radar compara cada oferta con el precio mediano de las cadenas. Descarta los precios alejados del habitual del formato y no usa el de la propia tienda como referencia. Si la única cadena pide mucho más que el resto de tiendas, la referencia es el precio normal de estas. El evento guarda `reference_price` y `reference_from`.

`x_status` devuelve `session_expires_ts` y `session_days_left`. Hermes avisa siete días y un día antes de que caduque la sesión de X o de Facebook, y una vez cuando se pierde. Solo guarda la fecha de la cookie, nunca su valor.

## Home, trip files and proposals

- `hermes_board`: what the home page shows in one answer: `shipments.needs`, `shipments.coming`, `shipments.trip` (the trip in hand with its bookings, files and preparations) and `products.offers`. Pickup codes are not included: use `shipment_get` when the person asks for one.
- `trip_files`, `trip_file_add`, `trip_file_update`, `trip_file_delete`: boarding passes, tickets and photos of a trip or of one booking. They open on the phone without a network.
- Trips and shipments take proposals (`proposal_open` … `proposal_undo`). `segment_add`, `segment_update`, `segment_delete`, `trip_update`, `trip_preparation_set`, `checkin_done` and `shipment_update` can be called in `propose` mode; the person keeps or discards each change.
