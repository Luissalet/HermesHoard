<img src="app-icon.png" width="96" alt="Icono de Hermes">

# Hermes's Hoard

Vigilancia de productos, avisos de compra, seguimiento de envíos y planificación de viajes en un único proceso local.

[English](README.md) · [Referencia de herramientas nativas](provenance/CAPABILITIES.md) · [Procedencia del código](provenance/sources.json)

## Qué es

Hermes's Hoard sigue lo que quieres comprar, lo que has comprado y adónde vas. Vigila tiendas en busca de reposiciones, bajadas de precio y reservas, lee tu correo para encontrar avisos de envío y de reservas, sigue los paquetes hasta tu puerta y guarda los viajes con sus reservas y gastos compartidos. Funciona en tu propio ordenador, guarda sus datos en archivos locales y te avisa por los canales que elijas.

Incorpora el vigilante de productos y el seguimiento de envíos, con todas sus herramientas, interfaces e historiales nativos, como dos módulos independientes.

## Módulos independientes

Ambos módulos están **apagados en el primer arranque**. Abrir el panel o descubrir su catálogo MCP deja los módulos desactivados como están. Hermes recupera tu elección al reiniciar. Al desactivar un módulo se detiene su planificador y se cierra su base de datos tras un breve margen para las llamadas en curso. El panel sigue disponible durante el apagado.

| Módulo | Qué cubre |
| --- | --- |
| Productos y ofertas | Stock, precios, reservas, lanzamientos, descubrimiento, búsqueda y puntuación de segunda mano, vigilancia de webs y noticias, ofertas del correo, radar de agregadores, vías de descarga con navegador, avisos, programaciones e historial |
| Envíos y viajes | Lectura e importación del correo, números de seguimiento, transportistas, seguimiento y estimaciones de entrega, panel de entregas, incidencias, avisos, viajes y tramos, recordatorios de facturación y salida, correo de viajes, presupuestos y ayudas de moneda y hora |

Las interfaces nativas están en `/products/` y `/shipments/`. Ambas ofrecen castellano e inglés en Ajustes y comparten el tema Hoard, el icono de Hermes y el copiloto de Faustus. La portada usa el idioma guardado en el navegador.

## En el móvil

La portada enseña lo que hace falta ahora: paquetes por recoger con su código, facturaciones abiertas, reposiciones y bajadas de precio, cada cosa con su acción al lado. Cuando un viaje está cerca o en marcha, su billete va primero, con horas, terminal, asiento y localizador, y detrás el resto de las reservas, los archivos, los preparativos y las notas.

Abajo quedan siempre cuatro destinos (Hoy, Envíos, Viajes y Productos) y el resto de las secciones está en el menú. Instala la página desde el navegador para abrirla como cualquier otra app.

Funciona sin red. La página se abre con los últimos datos guardados en el móvil y dice de cuándo son. El viaje en curso se guarda entero, con sus tarjetas de embarque. Lo que marques como recibido, hecho o preparado espera en el móvil y se envía cuando vuelve la red.

**Archivos del viaje.** Añade una tarjeta de embarque, un billete o una foto a una reserva o al viaje entero desde los archivos o la cámara del móvil, o envíalos desde otra app de la familia. Las páginas de un PDF se abren dentro de la propia página, con la pantalla encendida.

## Cuaderno de viaje

`/cuaderno/` es una página aparte, hecha para el móvil e instalable, con cuatro botones: Foto, Voz, Escribir y Galería. También recibe lo que compartes desde la galería o desde otra app.

Lo que dejas se guarda primero en el teléfono y sube solo cuando hay red. No se pierde aunque la app se cierre a mitad, la conexión se corte o el servidor pase días apagado. Las fotos suben por trozos y siguen donde se quedaron: delante va una copia ligera y detrás el original, que puede esperar al wifi. El teléfono conserva unos días lo que ya subió y lo repone si un día falta en el servidor.

- **Fotos.** Llevan la hora y el lugar del archivo, o el lugar del teléfono si lo permites. La misma foto no entra dos veces.
- **Voz.** Se guarda segundo a segundo. Boltagon la pasa a texto cuando está en marcha, y puedes corregirla a mano. La grabación se queda.
- **La página del día.** Por la noche, o cuando la pides, Hermes elige las fotos nítidas y distintas entre sí, las ordena con tus frases y tus reservas y dibuja el mapa del día. El texto son tus palabras. El modelo de la familia puede ordenarlas, y lo que añada se rechaza. La conservas, la corriges tocándola o la descartas, también sin red.
- **El libro.** Las páginas una tras otra, para leer en el navegador, en PDF, en PDF para imprenta con su cubierta o como copia web con las fotos y las grabaciones. Desde el Hub, un viaje también saca su libro, con todos sus días, aunque nadie llevara cuaderno: entonces el libro son sus reservas y sus mapas.

Todo queda en el ordenador donde corre Hermes, en `data/journal/`. Cómo ponerlo en el móvil y cómo funciona cada parte, en [Cuaderno de viaje](docs/NOTEBOOK.es.md).

Los mapas se dibujan aquí, con datos de [Natural Earth](https://www.naturalearthdata.com/) (dominio público) y nombres de lugar de [GeoNames](https://www.geonames.org/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).

## Qué hace

- **Hoy en Hermes** reúne los envíos que esperan algo de ti, los viajes cercanos y los avisos vigentes de productos. **Buscar** encuentra envíos, viajes, vigilantes y productos desde cualquier página (Ctrl+K).
- **Productos.** Vigila tiendas en busca de reposiciones, bajadas de precio, reservas y lanzamientos. Compara precios con envío a España, busca en otras tiendas y en anuncios de segunda mano, lee el correo de las tiendas y las cuentas de X que elijas, y avisa cuando una oferta se acaba. Cada aviso dice cuánto se fía de la lectura.
- **Cesta.** Una extensión del navegador añade una unidad cuando se activa el botón de compra y llega hasta el botón de pagar, donde se detiene. Hermes nunca paga.
- **Envíos.** Crea los paquetes a partir del correo o de un número, estima la entrega, pone delante los que te esperan (aduanas, dirección, recogida) pregunta una vez por los que debían haber llegado hace días y cierra solos aquellos de los que ya nadie escribe.
- **Pedidos.** Lo pedido, lo recibido y lo pendiente línea por línea, con entregas parciales que van al inventario o a la despensa y se concilian con el pago en las cuentas.
- **Viajes.** Reservas leídas del correo o añadidas a mano, tarjetas de embarque, preparativos con fecha, recordatorios de facturación y salida, presupuesto y gastos compartidos.
- **Avisos** por Windows, ntfy, Telegram, correo o el servicio de avisos del Hub.

Cada función, con sus límites y sus ajustes, está en [docs/FEATURES.es.md](docs/FEATURES.es.md). La investigación web, la comparación de precios y las tiendas tienen su propia [guía](docs/GUIDE.es.md).

## Cómo se ejecuta

Python 3.11+. Los avisos de Windows y las integraciones con el navegador de escritorio requieren Windows.

Windows:

```powershell
git clone https://github.com/Luissalet/HermesHoard.git
cd HermesHoard
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m hermes_hoard   # http://127.0.0.1:5221
```

Linux y macOS:

```sh
git clone https://github.com/Luissalet/HermesHoard.git
cd HermesHoard
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m hermes_hoard   # http://127.0.0.1:5221
```

Abre `http://127.0.0.1:5221`. `Start.cmd` crea el entorno si no existe. Hermes arranca sin abrir una ventana. El Hoard Hub descubre `faustus-plugin.json` y lanza Hermes de forma explícita. La lectura con navegador usa Playwright con un navegador compatible instalado o con su Chromium (`.venv\Scripts\python.exe -m playwright install chromium`).

El bloque `x-knowledge` del manifiesto dice a la memoria central de la familia qué sabe esta app: los tipos que escribe (`watcher`, `target`); los eventos que emite (`phileas.shipment.delivered`, `phileas.shipment.new`, `phileas.status`, `phileas.trip.changed`, `phileas.trip.new`); y las tablas que su catálogo puede leer (`segments`, `shipments`, `trips` sin sus columnas ocultas). Ver docs/KNOWLEDGE.md del Hub.

| Variable | Para qué sirve |
| --- | --- |
| `HERMES_DATA_DIR`, `HERMES_PORT` / `--port` | Carpeta de datos central (`data/` por defecto) y puerto de escucha (`5221` por defecto). |
| `HERMES_ALLOWED_HOSTS` | Nombres de host HTTP adicionales admitidos. |
| `HERMES_URL`, `HERMES_TOKEN_FILE` | URL del puente por stdio (`http://127.0.0.1:5221` por defecto) y fichero del token (`mcp-token` dentro de la carpeta de datos central por defecto). Configura `HERMES_URL` si cambias el puerto y arrancas el puente a mano. |
| `HOARD_MAIL_REAL_HUB_URLS`, `HERMES_REAL_HUB_URL` | Orígenes adicionales del Hub para el acceso directo al correo, separados por comas. |
| `HOARD_MAIL_REAL_DATA_DIRS` | Rutas absolutas adicionales para el acceso directo al correo, separadas por `;` en Windows y por `:` en POSIX. El ayudante también admite `data/` de la instalación y las carpetas absolutas de módulos adoptadas mediante `modules.json`. |

Sin datos previos, cada módulo guarda los suyos en `products/` y `shipments/` dentro de la carpeta de datos central. Con ambos módulos apagados, ejecuta `.venv\Scripts\python.exe scripts/adopt_data.py --parent ..` desde la raíz del repositorio si las apps originales están en la misma carpeta superior. Esto actualiza `modules.json` y deja donde están las bases de datos originales, las marcas de correo, las cachés, los perfiles de navegador y los ajustes. Para reubicar los datos de un módulo, mueve el árbol completo a `native/<módulo>/data` dentro de la carpeta de datos central y actualiza su entrada en `data_paths` de `modules.json`.

El control **Ejecutar en** del Hoard Hub permite mover Hermes a una DGX Spark y traerlo de vuelta. Los objetivos que necesitan una ventana del navegador de Windows se pausan en otros sistemas. Hermes no arranca en el PC mientras el indicador local señale que se ejecuta en otro equipo.

## Conexión con Faustus y la familia Hoard

- **MCP**. `GET /api/agent/tools` lista el catálogo combinado y sus esquemas de entrada. `POST /api/agent/call` acepta `{"name": "…", "arguments": {}}` y usa el token central. El puente por stdio `mcp_server.py` lista el mismo catálogo con el servidor parado. Las llamadas requieren que Hermes esté en marcha. Los módulos apagados devuelven HTTP 409 con `module_disabled`. La [referencia de herramientas nativas](provenance/CAPABILITIES.md) relaciona los nombres nativos con los combinados. El catálogo actual también incluye `cart_jobs`, `cart_job_add`, `cart_job_update`, `cart_job_remove`, `hermes_modules` y `hermes_set_module`.
- **Grupos de herramientas**: vigilantes y objetivos (`watcher_*`, `target_*`, `cart_*`), eventos y anuncios (`events_list`, `events_mark_seen`, `event_dismiss`, `event_notify`, `listings_list`, `listing_set`), radar, chivatazos de X (`x_*`) y ofertas del correo, envíos (`shipment_*`, `track_number`, `shipments_ics`, `phileas_overview`) y viajes (`trip_*`, `segment_*`). Los nombres que existían en ambos catálogos originales (`settings_set`, `secret_set`, `scheduler_status`, `notify_status`, `notify_test`, `telegram_find_chat_id`, `runs_list`) llevan el prefijo `products_` o `shipments_`.
- **Salud y módulos**. `GET /api/health`, `GET /api/modules`, `PUT /api/modules/{id}` con `{"enabled": true}` o `{"enabled": false}` y `POST /api/modules/stop-all`. Los identificadores son `products` y `shipments`. En MCP, `hermes_modules` los lista y `hermes_set_module` recibe `module` y `enabled` para activar o desactivar uno.
- **Hub**. Hermes usa el servicio de avisos, la pasarela de correo y la agenda de la familia. Las entradas de compatibilidad conservan las identidades originales de los módulos para las llamadas entre apps y los intereses de correo. Para el acceso directo al correo, cada módulo usa su identidad de la familia y los ajustes de correo de Faustus.
- **Copiloto**. Ambas interfaces llevan el panel flotante de Faustus y conservan sus propios espacios de conversación. Las peticiones al modelo de texto usan el servicio global configurado en la familia.
- **Skills**: `hoard-daily-digest`, `hoard-what-happened`, `web-to-clean-markdown` y `unattended-brief` se ofrecen a los agentes que se conectan.

**Direcciones, elementos relacionados y enlaces de la familia.** Cada envío, viaje, tramo, vigilante y producto vigilado tiene una dirección en la familia: `hoard://hermes/shipment/<id>`, `hoard://hermes/trip/<id>`, `hoard://hermes/segment/<id>`, `hoard://hermes/watcher/<id>` y `hoard://hermes/target/<id>`. El manifiesto (`x-family.open`) le dice al Hub qué página enseña cada una, así que un resultado de búsqueda o un enlace en otra aplicación abre el envío, viaje, tramo, vigilante o producto exacto. Las fichas de envíos, viajes, vigilantes y productos enseñan **Relacionado en la familia**: lo que las demás aplicaciones saben de ese elemento. Hermes construye la consulta con lo que tiene guardado y usa la etiqueta o el título guardado como consulta, siempre en la esfera personal. Los números de seguimiento, las referencias de pedido, los códigos de recogida, las direcciones, los precios, las notas y todo lo que venga de los correos de un envío no salen nunca, y se ignora cualquier cosa que envíe la página además de la dirección. Una dirección que no es de uno de estos elementos se rechaza sin preguntar. La referencia `hoard://` guardada en un vigilante comprado se enseña como un enlace que abre el elemento en la aplicación que lo guarda. Cada módulo sirve sus propias rutas (`/shipments/api/family/…`, `/products/api/family/…`). Código: `phileas_hoard/family_related.py`, `tantalus_hoard/family_related.py`; pruebas: `tests/test_family_related.py`.

## Estructura del proyecto

| Ruta | Contenido |
| --- | --- |
| `hermes_hoard/` | Servidor combinado, ciclo de vida de los módulos, catálogo de herramientas y envoltorio web. Las fuentes Cinzel y Source Sans 3 incluidas llevan sus licencias SIL Open Font. |
| `tantalus_hoard/`, `phileas_hoard/` | Motores nativos de productos y envíos |
| `ui/` | Los dos proyectos de interfaz nativa. Ejecuta `npm ci && npm run build` en cada proyecto con Node.js 22.13 o posterior para recompilar los recursos incluidos. |
| `browser/cart-runner/` | Extensión de la cesta |
| `compatibility/` | Manifiestos que conservan las identidades retiradas |
| `provenance/` | Referencia de herramientas nativas y procedencia del código |
| `scripts/` | Adopción de datos, generador del catálogo, servidor de pruebas con datos sintéticos y verificación MCP |
| `tests/`, `legacy_tests/` | Suites de pruebas |

```powershell
python -m pytest tests -q        # necesita pytest y pytest-asyncio
python scripts/qa_server.py       # datos aislados, modo offline configurado, puerto fijo 5221
```

Licencia: MIT (véase `LICENSE`).

La herramienta de solo lectura `hermes_link_health` acepta una llamada HTTP autenticada sin argumentos. Devuelve el ID y el estado de la app sin consultar los datos de los módulos ni arrancar sus motores.

## En la familia

Hermes declara qué tiene y qué acepta (`x-family.materials`): los envíos, los viajes, las reservas, los productos vigilados y los vigilantes se ven y se exportan desde cualquier otra app, y se le puede enviar un correo, una reserva, un enlace, un producto, una tarea o un archivo. Los cambios de un agente en un viaje o un envío pueden esperar aparte como propuesta: se ven en su sitio y los conservas o descartas uno a uno.

Lo que un agente escribió en viajes y envíos se deshace desde **Cambios**, en el Hub: un paquete o un viaje que salió de un correo pegado se va entero, una reserva que cayó en un viaje deja el resto como estaba, y el mismo correo se puede volver a pegar.
