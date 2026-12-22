"""The host's page: its files go under the name of the build, so a phone keeps them for good and never mixes two builds."""

# Before anything is painted: the theme kept in this browser.
EARLY = ("<script>try{var d=document.documentElement,t=localStorage.getItem('hoard-theme');if(t==='light')d.dataset.theme='light';"
         "}catch(e){}</script>")

MANIFEST = {"name": "Hermes's Hoard", "short_name": "Hermes", "id": "/", "start_url": "/", "scope": "/", "display": "standalone", "lang": "es",
            "background_color": "#1c1814", "theme_color": "#24201b",
            "icons": [{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"}, {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"}],
            "shortcuts": [{"name": "Envíos", "url": "/shipments/"}, {"name": "Viajes", "url": "/shipments/#/viajes"}, {"name": "Cuaderno", "url": "/cuaderno/"}, {"name": "Productos", "url": "/products/"}]}


def page(html, mark):
    return html.replace('"/static/', f'"/static/v-{mark}/')
