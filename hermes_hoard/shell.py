"""The frame every page of Hermes shares: bar, sections and, on a phone, the four destinations at the bottom.

The host's page and the two native interfaces are separate documents; they all carry this same markup, so moving between
them feels like one app. ``shell.js`` marks the current section, translates and keeps the counters.
"""
import re
from html import escape

ICONS = {
    "today": "M4 5.5h16v14H4zM4 9.5h16M8 3.5v4M16 3.5v4M8 13h3M8 16h6",
    "box": "M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8",
    "trip": "M4 19.5h16M5 13l2.2.6 3-2.4-4.4-4.6 1.9-.5 6 3 3.6-2.8c1-.7 2.4-.3 2.6.4.2.8-.4 1.5-1.4 2L7.300 16z",
    "tag": "M4 4h7.500l8.500 8.500-7.500 7.500L4 11.500zM8 8h.01",
    "menu": "M4 7h16M4 12h16M4 17h16", "search": "M10.500 4.500a6 6 0 1 0 0 12 6 6 0 0 0 0-12zM15 15l5 5",
    "theme": "M12 4a8 8 0 1 0 0 16zM12 4a8 8 0 0 1 0 16",
}
# (heading es, heading en), then (path, es, en, counter)
GROUPS = (
    (None, (("/", "Hoy", "Today", "needs"),)),
    (("Envíos", "Shipments"), (("/shipments/#/", "En camino", "On the way", "coming"), ("/#pending-receipts", "Por recibir", "To receive", ""),
                               ("/#receipt-history", "Recepciones", "Receipts", ""), ("/shipments/#/historial", "Entregados", "Delivered", ""),
                               ("/shipments/#/correo", "Correo de envíos", "Shipping mail", "review"))),
    (("Viajes", "Trips"), (("/shipments/#/viajes", "Viajes", "Trips", "trips"), ("/#trip-preparations-board", "Preparativos", "Preparations", ""),
                           ("/cuaderno/", "Cuaderno", "Notebook", ""))),
    (("Productos", "Products"), (("/products/#/", "Novedades", "News", "offers"), ("/products/#/watchers", "Vigilantes", "Watchers", ""),
                                 ("/products/#/explore", "Tiendas", "Shops", ""), ("/products/#/spaces", "Mis búsquedas", "My searches", ""),
                                 ("/products/#/compare", "Comparar", "Compare", ""), ("/products/#/search", "Buscar en la web", "Search the web", ""),
                                 ("/products/#/pages", "Páginas", "Pages", ""), ("/products/#/cart", "Cesta", "Basket", ""),
                                 ("/products/#/events", "Registro", "Log", ""), ("/products/#/mail", "Correo de tiendas", "Shop mail", ""))),
    (("Ajustes", "Settings"), (("/shipments/#/ajustes", "Envíos y viajes", "Shipments and trips", ""), ("/products/#/settings", "Productos", "Products", ""),
                               ("/#funciones", "Funciones", "Functions", ""))),
)
TABS = (("/", "Hoy", "Today", "today", "needs"), ("/shipments/#/", "Envíos", "Shipments", "box", ""),
        ("/shipments/#/viajes", "Viajes", "Trips", "trip", ""), ("/products/#/", "Productos", "Products", "tag", "offers"))


def icon(name):
    return f'<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"><path d="{ICONS[name]}"/></svg>'


def _said(es, en):
    return f'<span data-en="{escape(en, quote=True)}">{escape(es)}</span>'


def _count(name):
    return f'<small data-count="{name}" hidden></small>' if name else ""


def markup():
    groups = []
    for heading, links in GROUPS:
        rows = "".join(f'<a class="h-fila" href="{path}"><span class="h-crece" data-en="{escape(en, quote=True)}">{escape(es)}</span>{_count(count)}</a>' for path, es, en, count in links)
        groups.append((f'<h2 data-en="{escape(heading[1], quote=True)}">{escape(heading[0])}</h2>' if heading else "") + rows)
    tabs = "".join(f'<a href="{path}">{icon(glyph)}{_said(es, en)}{_count(count)}</a>' for path, es, en, glyph, count in TABS)
    return (
        '<header class="hs-top h-barra h-arriba">'
        f'<button type="button" class="h-btn h-btn-0 h-btn-i hs-menu" aria-label="Secciones" data-en-label="Sections" aria-expanded="false" aria-controls="hs-lado">{icon("menu")}</button>'
        '<a class="hs-marca" href="/"><i class="h-canal"></i><b>Hermes</b></a><b class="hs-donde"></b>'
        f'<a class="hs-buscar h-campo" href="/#search" aria-label="Buscar en Hermes" data-en-label="Search Hermes">{icon("search")}<span class="h-crece" data-en="Search Hermes">Buscar en Hermes</span><kbd class="h-tecl">Ctrl K</kbd></a>'
        '<span class="hs-red" role="status" hidden></span>'
        f'<button type="button" class="h-btn h-btn-0 h-btn-i hs-tema" aria-label="Claro u oscuro" data-en-label="Light or dark">{icon("theme")}</button></header>'
        f'<nav class="hs-lado h-panel" id="hs-lado" aria-label="Secciones" data-en-label="Sections">{"".join(groups)}<a class="h-fila hs-hub" href="http://127.0.0.1:8810" hidden><span class="h-crece">Hoard Hub</span></a></nav>'
        f'<nav class="hs-pie h-barra h-abajo" aria-label="Destinos" data-en-label="Destinations">{tabs}</nav>'
    )


# Before anything is painted: the theme and the language kept in this browser.
EARLY = ("<script>try{var d=document.documentElement,t=localStorage.getItem('hoard-theme');if(t==='light')d.dataset.theme='light';"
         "}catch(e){}</script>")

MANIFEST = {"name": "Hermes's Hoard", "short_name": "Hermes", "id": "/", "start_url": "/", "scope": "/", "display": "standalone", "lang": "es",
            "background_color": "#212120", "theme_color": "#2a2a29",
            "icons": [{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"}, {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"}],
            "shortcuts": [{"name": "Envíos", "url": "/shipments/"}, {"name": "Viajes", "url": "/shipments/#/viajes"}, {"name": "Cuaderno", "url": "/cuaderno/"}, {"name": "Productos", "url": "/products/"}]}


def _built(html, mark):
    return html.replace('"/static/', f'"/static/v-{mark}/')


def page(html, mark):
    """The host's page, framed. Files that change with the build go under its name; icons keep their plain address."""
    return _built(html.replace("<!--early-->", EARLY).replace("<!--shell-->", markup()), mark)


def dress(html, mark, key):
    """A native page in the same frame: the theme, the bar and the host's panels for that module."""
    scripts = ["shell.js", "gestos.js", "search.js"] + (["purchases.js", "preparations.js"] if key == "shipments" else ["purchases.js"])
    if key == "shipments":
        html = html.replace("</head>", '<script type="module" src="/api/family/proposals.js"></script></head>', 1)
    head = (EARLY + '<link rel="stylesheet" href="/static/hoard-theme.css"><link rel="stylesheet" href="/static/hermes.css">'
            + "".join(f'<script type="module" src="/static/{name}"></script>' for name in scripts))
    html = html.replace("</head>", _built(head, mark) + "</head>", 1)
    # .fusion-bar is where the host's own scripts hang what they add to a record (origin, preparations); empty, it takes no room
    html = html.replace("</body>", "</div></body>", 1)
    return re.sub(r"<body[^>]*>", lambda m: '<body class="h hs">' + _built(markup(), mark) + '<div class="hs-columna"><div class="fusion-bar"></div>', html, count=1)
