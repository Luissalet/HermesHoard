"""One-off shopping research. Discovery is not evidence of delivery."""
from __future__ import annotations

import html
import re
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, ROUND_CEILING
from urllib.parse import quote_plus, urlsplit

from pydantic import BaseModel, Field

from . import identifiers, offer_batches, markets, product_query, resale, purchase
from .compare import CompareArgs, _fold, _link, _site, compare
from .extract import extract
from .errors import TantalusError
from .hoard_link import family
from .store import host_of


class ResearchArgs(BaseModel):
    query: str = Field(min_length=2, max_length=300)
    max_total_eur: float | None = Field(None, gt=0, le=1_000_000, allow_inf_nan=False, strict=True,
        description="Inclusive maximum delivered total in EUR including all charges. Also understands stricter limits in query.")
    postcode: str = Field(pattern=r"^[0-9]{5}$", description="Spanish reference postcode")
    province: str = Field(min_length=1, max_length=70)
    city: str = Field("", max_length=90)
    aliases: list[str] = Field(default_factory=list, max_length=6)
    languages: list[str] = Field(default_factory=list, max_length=8, description="Accepted product languages (ISO codes)")
    urls: list[str] = Field(default_factory=list, max_length=12, description="Optional product or comparison links")
    search: bool = True
    expand_stores: bool = Field(False, description="With search, add short Spanish searches and check different hosts first")
    amazon_catalog: bool = Field(False, description="With search, look up the product on Amazon.es and check public product links")
    product_paths: bool = Field(False, description="With search, look for product page paths and check distinct stores first")
    market: bool = Field(True, description="Check Shopping, store pickup and language price references separately")
    market_references: list[markets.Reference] = Field(default_factory=list, max_length=8,
        description="Optional external EU by-language observations up to two days old, never used as cart quotes")
    resale: bool = Field(True, description="Include public resale listings, with separate fees and condition")
    gtins: list[str] = Field(default_factory=list, max_length=4, description="Optional exact UPC/EAN codes for extra searches")
    limit: int = Field(10, ge=1, le=20, description="Maximum offers to verify per batch")
    continuation: str | None = Field(None, pattern=r"^[a-zA-Z0-9_-]{32}$",
        description="Single-use key for the next batch. Repeat all original arguments except limit within ten minutes.")
    variant: str = Field("", max_length=100, description="Exact Shopify ID for a single supplied product")


ETB = re.compile(r"\b(?:etb|elite trainer box|caja (?:de )?entrenador (?:de )?elite)\b")
OTHER = re.compile(r"\b(?:pokemon center|booster bundle|sleeves|fundas|protector|empty|vacia|abierta|opened|"
                   r"replica|rip (?:and )?ship|precinto roto|sin sobres|lote|case of|pack de [2-9]|[2-9] etb|"
                   r"x[2-9]|[2-9]x|caja de sobres|booster box|preorder|preventa|reserva)\b")
LANG_CODE = re.compile(r"(?:\(|\[)\s*(EN|ES|FR|DE|IT|PT|JA|JP|ZH|CH|ENG|ESP)\s*(?:\)|\])", re.I)
ACCESSORY = re.compile(r"\b(?:fundas?|carcasas?|protectores?|protectoras?|protective cases?|sleeves?|"
                       r"estuches?|covers?|accesorios?|accessories|screen protectors?|repuestos?|compatibles? con)\b")
MULTIPLE = re.compile(r"\b(?:(?:lote|pack|display|case|set|caja)\s+(?:(?:de|of)\s+)?(?:[2-9]|\d{2,})|"
                      r"(?:[2-9]|\d{2,})\s*(?:unidades|units|boxes|cajas|etbs?|pack)|x(?:[2-9]|\d{2,}))\b")
LANGS = {"es": "espanol|castellano|spanish|esp", "en": "ingles|inglesa|english|eng|englisch",
         "fr": "frances|french|francais", "de": "aleman|deutsch|german", "it": "italiano|italian",
         "pt": "portugues|portuguese", "ja": "japones|japanese|jp|jpn", "zh": "chino|chinese|chn"}


LANG_WORDS = "(?:" + "|".join(LANGS.values()) + ")"


def language(text):
    aliases = {"jp": "ja", "ch": "zh", "eng": "en", "esp": "es"}
    codes = {aliases.get(x.lower(), x.lower()) for x in LANG_CODE.findall(text)}
    return codes | {k for k, pattern in LANGS.items() if re.search(r"\b(" + pattern + r")\b", _fold(text))}


def gtin(value):
    """Preserve leading zeroes, verify GS1 check digit and reject placeholder codes."""
    code = re.sub(r"[ -]", "", str(value or ""))
    if len(code) not in (8, 12, 13, 14) or not re.fullmatch("[0-9]+", code) or not int(code):
        return ""
    return code if sum(int(d)*(3 if i%2 else 1) for i,d in enumerate(reversed(code)))%10 == 0 else ""


def intent(a):
    raw, _ = purchase.spending(a.query, a.max_total_eur)
    book, title = product_query.book_identity(purchase.product_part(raw))
    if book:
        name = (title+" "+book).strip()
        return [name], False, set(x.lower() for x in a.languages) or language(raw), plan_queries([name], False)
    folded = _fold(raw)
    etb = bool(ETB.search(folded))
    if etb:
        raw = re.sub(r"\b(?:sin|excepto|excluyendo|excluding|without|not)\s+(?:la\s+)?(?:edici[oó]n\s+)?pok[eé]mon\s+center\b", " ", raw, flags=re.I)
        folded = _fold(raw)
        # Keep variants after a language clause from selecting the ordinary edition.
        if (OTHER.search(folded) or MULTIPLE.search(folded) or
                re.search(r"\b(?:edicion (?:especial|limitada)|(?:special|limited) edition)\b", folded)):
            raise TantalusError("invalid", "A standard ETB search cannot confirm a special edition, lot or open box.")
        if re.search(rf"\ben {LANG_WORDS} o (?!(?:en )?{LANG_WORDS}\b)\w", folded):
            raise TantalusError("invalid", "Specify one edition per comparison.")
    # Keep translated names in parentheses as separate alternatives.
    names = (re.split(r"[()]|\s+/\s+", LANG_CODE.sub(" ", raw)) if etb
             else [purchase.product_part(LANG_CODE.sub(" ", raw))])
    names.extend(a.aliases)
    terms = []
    for name in names:
        part = re.split(rf"\b(?:en (?:{LANG_WORDS}|stock)|con envio|lo mas |precio|"
                        r"shipping to|in english|delivered to|comprar online|para enviar)\b", _fold(product_query.normalize_weight(name)))[0]
        part = re.sub(r"^(?:(?:donde|puedo|encontrar|comprar|la|el|una?|busco|quiero|buscar|mejor|cheap|buy|the) )+", "", part)
        part = re.sub(r"^(?:de |del )", "", ETB.sub(" ", part).strip())
        part = re.sub(r"\bpokemon(?: tcg)?\b", "", part).strip() if etb else part
        if not etb:
            part = product_query.clean_term(part)
            # A trailing game language is checked on the actual item, separately
            # from its title. Retain all other edition and model words.
            if product_query.BOARD.search(part) or product_query.BASIC.search(part):
                part = re.sub(rf"\s+(?:en |in )?{LANG_WORDS}$", "", part)
        part = " ".join(part.split())
        if len(part) >= 2 and part not in terms and not re.fullmatch(rf"(?:{LANG_WORDS}|en|es|o|y| )+", part):
            terms.append(part)
    langs = set(x.lower() for x in a.languages) or language(raw)
    if not terms:
        raise TantalusError("invalid", "Provide the product name or model")
    return terms, etb, langs, plan_queries(terms, etb)


def plan_queries(terms, etb):
    first = terms[0]
    last = terms[-1]
    if not etb:
        if re.search(r"\b97[89]\d{10}$",first):
            first=first.split()[-1]
            return [f'"{first}" comprar precio libro', f'"{first}" librería España', f'"{first}" editorial']
        core = product_query.core(first)
        return list(dict.fromkeys([first+" precio tienda España", core+" comprar online España",
            core+" site:idealo.es/precios",last+" site:es.wallapop.com", core+" site:klarna.com/es"]))
    queries = [first + " Elite Trainer Box", last + " ETB precio", first + " Elite Trainer Box site:tcgping.com",
                last + " caja entrenador elite site:es.wallapop.com", first + " ETB English Spain shipping"]
    return list(dict.fromkeys(queries))


def store_queries(names, etb, book):
    """Short public searches. Never use these terms as purchase criteria."""
    if book:
        return [f'"{book}" envío', f'{book} comprar online']
    if etb:
        return [f'"{name}" ETB tienda' for name in names[:3]]
    core = product_query.core(names[0])
    if product_query.BOARD.search(names[0]) or product_query.BASIC.search(names[0]):
        return [f'"{core}" juego de mesa', f'{core} juego básico comprar', f'"{core}" juego tienda España']
    if product_query.BEANS.search(names[0]) and re.search(r"\b\d+g\b", core):
        label = re.sub(r"\b(?:grano|\d+g)\b", "", core).strip()
        label = " ".join(label.split())
        grams = int(re.search(r"\b(\d+)g\b", core)[1])
        weight = f"{grams//1000} kg" if grams and grams%1000==0 else f"{grams} g"
        return [f'"{label}" en grano {weight}', f'{label} granos {weight} comprar', f'{label} grano {grams}g tienda']
    words = core.split()
    if not words:
        return []
    code = next((w for w in words[1:] if re.fullmatch(r"\d{4,8}", w)), None)
    model = f"{words[0]} {code}" if code else core
    spaced = re.sub(r"\b(\d+)(gb|tb|mah|hz|mm|w)\b", r"\1 \2", model)
    spaced = re.sub(r"\b([a-z]{1,4})(\d{2,}[a-z]+\d\w*)\b", r"\1-\2", spaced)
    return [f'{spaced} precio comprar', f'"{spaced}" España', f'{model} envío incluido']


def path_query(names, etb, book):
    if book:
        return book
    if etb:
        return names[0] + " ETB"
    core = product_query.core(names[0])
    if product_query.BASIC.search(names[0]):
        return core + " juego básico"
    if product_query.BOARD.search(names[0]):
        return core + " juego"
    return re.sub(r"\b(\d+)000g\b", r"\1 kg", core)


def shop_host(row):
    return host_of(row["url"]).removeprefix("www.")


def spread_stores(candidates):
    """Visit a new host before another result there, keeping all supplied links first."""
    counts = {}
    waves = []
    for row in candidates:
        host = shop_host(row)
        wave = counts.get(host, 0)
        counts[host] = wave + 1
        waves.append((-1 if row["priority"] == 0 else wave, row))
    return [row for _, row in sorted(waves, key=lambda pair: pair[0])]


def compatible_format(text, names):
    # Preserve model identifiers such as X10 when explicitly requested.
    models = {word for name in names for word in name.split() if re.fullmatch(r"x[0-9]+", word)}
    quantity_text = " ".join(word for word in text.split() if word not in models)
    return not MULTIPLE.search(quantity_text) and (
        not ACCESSORY.search(text) or any(ACCESSORY.search(name) for name in names))


def matches(title, names, etb):
    text = _fold(title)
    if not any(set(n.split()) <= set(text.split()) if etb else product_query.contains(title, n) for n in names):
        return False
    if not compatible_format(text, names):
        return False
    if etb and (not ETB.search(text) or OTHER.search(text) or
                re.search(r"\b(?:y|and) (?:llama blanca|white flare)\b", text)):
        return False
    return True


def magellan(tool, args):
    reply = family.call("magellan", "magellan_" + tool, args, timeout=48)
    if not reply.get("ok") or not isinstance(reply.get("result"), dict):
        return {"error": "magellan_unavailable", "status": reply.get("status")}
    return reply["result"]


AMAZON_ES = {"www.amazon.es", "amazon.es"}


def amazon_item(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme != "https" or parts.netloc.lower() not in AMAZON_ES:
        return ""
    match = re.fullmatch(r"/(?:[^/]+/)?dp/([A-Z0-9]{10})(?:/ref=[^/]*)?/?", parts.path)
    return "https://www.amazon.es/dp/" + match[1] if match else ""


def amazon_links(term, issues):
    """Read one public window. Retain product links and labels only."""
    url = "https://www.amazon.es/s?k=" + quote_plus(term)
    sid = None
    try:
        page = magellan("browser", dict(op="open", url=url))
        sid = page.get("session")
        if not sid or page.get("url") != url or page.get("error"):
            issues.append("amazon_catalog_unavailable")
            return {}
        seen = magellan("browser", dict(op="observe", session=sid, query="/dp/"))
        if seen.get("error") or seen.get("url") != url or seen.get("session") != sid:
            issues.append("amazon_catalog_unavailable")
            return {}
        titles = {}
        for item in seen.get("items") or []:
            if not isinstance(item, dict) or item.get("role") != "link":
                continue
            link = amazon_item(item.get("href") or "")
            title = (item.get("name") or "").strip()
            if link and len(title) > len(titles.get(link, "")) and "€" not in title:
                titles[link] = title
        if not titles:
            issues.append("amazon_catalog_empty")
        return titles
    except Exception:
        issues.append("amazon_catalog_unavailable")
        return {}
    finally:
        if sid:
            try:
                if magellan("browser", dict(op="close", session=sid)).get("error"):
                    issues.append("amazon_catalog_close_failed")
            except Exception:
                issues.append("amazon_catalog_close_failed")


def advertised_listing(row, q, a, criteria):
    """Keep public listing claims and delivery estimates outside the cart ranking."""
    names, etb, accepted, _ = criteria
    item = q.get("advertised")
    if (q.get("state") != "pending" or q.get("reason") != "listing_only"
            or not isinstance(item, dict) or q.get("platform") != "amazon"
            or host_of(row["url"]) not in ("amazon.es", "www.amazon.es")
            or q.get("url") != row["url"] or q.get("postcode") != a.postcode
            or q.get("country") != "ES" or q.get("quantity") != 1 or a.variant
            or item.get("postcode") != a.postcode or item.get("currency") != "EUR"):
        return dict(row, reason="unverified_listing")
    title = q.get("title") or ""
    if not matches(title, names, etb):
        return dict(row, state="excluded", reason="wrong_product")
    if not etb:
        reason = product_query.requirements(a.query, title, strict=True)
        if reason.startswith("wrong_"):
            return dict(row, state="excluded", reason=reason)
    else:
        reason = ""
    langs = language(title)
    if accepted and langs.isdisjoint(accepted) and langs:
        return dict(row, state="excluded", reason="wrong_language")
    if accepted and (not langs or len(langs) > 1):
        reason = reason or "language_unconfirmed"
    def valid_money(x):
        return (type(x) in (float, int) and 0 <= x < 1_000_000
                and Decimal(str(x)) == Decimal(str(x)).quantize(Decimal("0.01")))
    price, shipping, subtotal = (item.get(k) for k in ("price", "shipping", "subtotal"))
    if (not valid_money(price) or not price or not all(isinstance(item.get(k), str) and item[k].strip()
            for k in ("seller", "availability")) or not re.match(r"^en stock\b", item["availability"], re.I)):
        return dict(row, reason="unverified_listing")
    ad = dict(postcode=a.postcode, price=price, currency="EUR", seller=item["seller"][:140],
              availability=item["availability"][:100], delivery=str(item.get("delivery") or "")[:240])
    if (ad["delivery"] and valid_money(shipping) and valid_money(subtotal)
            and Decimal(str(price)) + Decimal(str(shipping)) == Decimal(str(subtotal))):
        ad.update(shipping=shipping, subtotal=subtotal)
    return dict(row, observed_price=price, currency="EUR", advertised=ad, languages=sorted(langs),
                reason=reason or "listing_only")


def game_title_confirmed(label, names):
    # A game name can occur in sequels, crossovers or themed editions.
    # Preserve the title words and order. Unknown additions need review.
    def key(text):
        s = _fold(LANG_CODE.sub(" ", html.unescape(text)))
        s = product_query.BASIC.sub(" ", s)
        s = product_query.BOARD.sub(" ", s)
        s = re.sub(rf"\b(?:(?:en|in|idioma|language) )?{LANG_WORDS}\b", " ", s)
        s = re.sub(r"\b(?:default title|juego|basico|basica|edicion|version|es|en|de|el|la)\b", " ", s)
        return " ".join(s.split())
    actual = key(label)
    return bool(actual) and any(key(name) == actual for name in names)


def check_quote(row, q, a, criteria):
    names, etb, accepted, _ = criteria
    row = dict(row, state="pending", reason=q.get("reason") or q.get("error") or "incomplete")
    for key in ("platform", "checked_at", "language_source", "variant"):
        if q.get(key):
            row[key] = q[key]
    if q.get("title"):
        row["title"] = q["title"][:300]
    if q.get("advertised") is not None or q.get("reason") == "listing_only":
        return advertised_listing(row, q, a, criteria)
    if q.get("state") == "unavailable":
        return dict(row, state="excluded")
    if q.get("state") != "quoted":
        if q.get("variants"):
            row["variants"] = q["variants"][:8]
        return row
    if q.get("url") != row["url"] or q.get("postcode") != a.postcode or q.get("country") != "ES" or q.get("quantity") != 1:
        return dict(row, reason="different_cart")
    title = q.get("title", "")
    if a.variant and q.get("variant") != a.variant:
        return dict(row, reason="different_variant")
    row["title"] = title
    variant = next((v["name"] for v in q.get("variants", []) if v["id"] == q.get("variant")), "")
    if not matches(title if etb else title+" "+variant, names, etb):
        if not etb and re.search(r"\b97[89]\d{10}$", names[0]):
            return dict(row, reason="identifier_unconfirmed")
        return dict(row, state="excluded", reason="wrong_product", title=title)
    if not compatible_format(_fold(variant), names) or (etb and OTHER.search(_fold(variant))):
        return dict(row, state="excluded", reason="wrong_product")
    label = " ".join([title, variant, q.get("language_badge", "")])
    langs = language(label)
    langs.update(x.lower() for x in re.findall(r"\b(EN|ES|FR|DE|IT|PT|JA)\b", variant+" "+q.get("language_badge", "")))
    suffix = re.search(r"(?:\s|[\[(])(EN|ES|FR|DE|IT|PT|JA)[\])]?$", title)
    if suffix:
        langs.add(suffix[1].lower())
    if not langs:
        langs = language(q.get("description", ""))
    row["languages"] = sorted(langs)
    keys = ("price", "shipping", "fees", "total")
    if q.get("currency") != "EUR" or any(type(q.get(k)) not in (int, float) for k in keys):
        return dict(row, reason="missing_charges")
    amounts = [Decimal(str(q[k])) for k in keys]
    if (any(not x.is_finite() or x < 0 or x > 10000000 or x != x.quantize(Decimal("0.01")) for x in amounts) or not amounts[0]
            or sum(amounts[:3]) != amounts[3] or not q.get("method")):
        return dict(row, reason="inconsistent_total")
    row["cart"] = {k: q[k] for k in (*keys, "currency", "method")}
    if not etb:
        restriction = product_query.requirements(a.query, title+" "+variant, strict=True)
        if restriction:
            return dict(row, reason=restriction, state="excluded" if restriction.startswith("wrong_") else "pending")
    if not etb and product_query.BOARD.search(_fold(a.query)) and not game_title_confirmed(title+" "+variant, names):
        return dict(row, reason="variant_unconfirmed")
    if accepted and not langs:
        return dict(row, reason="language_unconfirmed")
    if accepted and langs.isdisjoint(accepted):
        return dict(row, reason="wrong_language", state="excluded")
    if len(langs) > 1:
        return dict(row, reason="ambiguous_language")
    row.pop("cart")
    row.update({k: q[k] for k in (*keys, "currency", "method")})
    return dict(row, state="quoted", reason="guest_cart")


def inspect(svc, url):
    try:
        fr = svc.fetcher.get(url, tier="auto")
        ex = extract(fr, hints={"url": url})
        return ex, (fr.block_reason or ("http_" + str(fr.status) if fr.status != 200 else ""))
    except Exception as exc:
        return None, type(exc).__name__


def cost_ceiling(total, subtotal):
    """Largest nonnegative cent amount that still beats the delivered total."""
    cents = (Decimal(str(total)) - Decimal(str(subtotal))) * 100
    if not cents.is_finite() or cents <= 0:
        return None
    return float((cents.to_integral_value(rounding=ROUND_CEILING) - 1) / 100)


def _discover(svc, a, names, etb, langs):
    supplied = list(dict.fromkeys(gtin(x) for x in a.gtins))
    codes = set(supplied)
    if "" in codes:
        raise TantalusError("invalid", "Check the UPC/EAN length and check digit.")
    links = {}
    floors = {}
    book, book_title = product_query.book_identity(purchase.product_part(a.query))
    report = []
    issues = []
    if a.variant and (a.search or len(a.urls) != 1):
        raise TantalusError("invalid", "Provide exactly one URL and disable search when supplying a variant")

    def add(url, title, source, priority, price=None):
        url = _link(url or "")
        url = resale.item_url(url) or url
        if not url or len(url) > 1800 or not url.startswith("https://") or _site(host_of(url)) == "flagged":
            return
        if markets.auction_site(url) and (not a.resale or (a.market and (priority or markets.ebay_item(url)))):
            return
        if a.market and markets.provider(url):
            return
        if not a.resale and host_of(url) in {"vinted.es", "wallapop.com", "es.wallapop.com"}:
            return
        title = title or ""
        # Listing IDs before a slug are not quantities (e.g. /items/12345-etb-...).
        if not etb and product_query.requirements(a.query, title, strict=False):
            return
        path = urlsplit(url).path if book else re.sub(r"/\d{6,}(?=[-/])", "/", urlsplit(url).path)
        if priority and not matches(title + " " + path, names, etb):
            return
        if url not in links or links[url]["priority"] > priority:
            links[url] = dict(url=url, title=title[:180], source=source, priority=priority,
                              observed_price=price, currency="EUR" if price else None, state="pending", reason="not_checked")

    preview = markets.preview(magellan, a, names, etb, issues)
    queries = plan_queries(names, etb)
    criteria = (names, etb, langs, queries)
    for link in a.urls:
        add(link, "", "input", 0)
    id_hits = []
    if a.search:
        for i, name in enumerate(names):
            local = name + ((" elite trainer box" if i == 0 else " etb") if etb else "")
            catalog = compare(svc, CompareArgs(query=local, limit=30))
            for item in catalog["offers"]:
                add(item["url"], item["title"], "catalog", 4 if item["stale"] else 2)
        if not a.resale:
            queries = [q for q in queries if "wallapop.com" not in q]
        discovery = magellan("discover", {"queries": queries, "limit": 35})
        report = discovery.get("searches", [])
        hits = discovery.get("hits", [])
        # Older installations may expose only the registered web search.
        if not hits:
            issues.append(discovery.get("error", "no_search_hits"))
            for query in queries[:2]:
                results, errors = svc.websearch.search(query, 12)
                hits.extend(dict(url=h.url, title=h.title) for h in results)
                report.append(dict(query=query, count=len(results), errors=errors))
        if book:
            id_hits.extend(hits)
        for hit in hits:
            url = hit["url"]
            title = hit.get("title") or ""
            if a.market and not etb and matches(title, names, False):
                floor = product_query.indexed(hit)
                if floor and not product_query.requirements(a.query, title, strict=bool(product_query.BASIC.search(_fold(a.query)))):
                    floors[url] = floor
            # A checksum-valid barcode in an exact matching product path is a discovery hint only.
            if (not etb and not book and matches(title, names, False)
                    and not product_query.requirements(a.query,title,strict=True)):
                path = urlsplit(_link(url) or "").path
                for candidate in re.findall(r"(?<!\d)\d{12,14}(?!\d)",path):
                    if gtin(candidate):
                        codes.add(candidate)
            add(url, title, "web", 2 if "/item/" in url else 3)

        if a.expand_stores:
            short = store_queries(names, etb, book)
            more = magellan("discover", {"queries": short, "languages": ["es-ES"], "limit": 35})
            report.extend(more.get("searches", []))
            if more.get("error"):
                issues.append(more["error"])
            for hit in more.get("hits", []):
                if book:
                    id_hits.append(hit)
                add(hit["url"], hit.get("title") or "", "store_search", 3)

        if a.product_paths:
            term = path_query(names, etb, book)
            more = magellan("discover", dict(query=term, product_paths=True, country="es", languages=["es-ES"], limit=35))
            report.extend(more.get("searches", []))
            if more.get("error") or not isinstance(more.get("product_paths"), dict):
                issues.append("product_paths_unavailable")
            else:
                hints = more["product_paths"]
                for hit in more.get("hits", []):
                    url = hit.get("url") or ""
                    segment = hints.get(url)
                    if segment not in ("/products/", "/producto/", "/product/", "/produit/", "/produkt/", "/produto/", "/dp/"):
                        continue
                    link = _link(url)
                    if not link or segment not in urlsplit(link).path.lower():
                        continue
                    add(url, hit.get("title") or "", "product_path", 3)
                    if book:
                        id_hits.append(hit)
                    if link in links:
                        links[link]["product_path"] = segment

        if a.amazon_catalog:
            term = path_query(names, etb, book)
            products = amazon_links(term, issues)
            report.append(dict(query=term, source="amazon_catalog", count=len(products)))
            for url, title in products.items():
                if matches(title, names, etb):
                    add(url, title, "amazon_catalog", 3)
                    if url in links:
                        links[url]["amazon_catalog"] = True

    def market_matches(title, terms, is_etb):
        return matches(title, terms, is_etb) and (
            is_etb or not product_query.requirements(a.query, title, strict=False))

    market = markets.inspect_markets(magellan, a, criteria, market_matches, language, add, report, issues, preview) if a.market else []

    market.extend(list(floors.values())[:6])
    if a.search and book and book_title and not links:
        issues.append("isbn_title_match_unconfirmed")

    def comparison(row):
        return host_of(row["url"]).removeprefix("www.") in {
            "tcgping.com", "tcgradar.net", "tcgradar.eu", "pokeofertatcg.es", "pricespot.app"}

    # Follow the sellers in the original extraction before any display truncation.
    indexes = sorted((x for x in links.values() if comparison(x)),
                     key=lambda x: ("tcgping.com" not in x["url"], x["priority"]))
    with ThreadPoolExecutor(max_workers=3) as pool:
        for index, (page, error) in zip(indexes, pool.map(lambda x: inspect(svc, x["url"]), indexes[:4])):
            if not page or error:
                issues.append(host_of(index["url"]) + " " + error)
                continue
            for offer in page.offers:
                if gtin(getattr(offer, "ean", None)) and matches(offer.title or "", names, etb):
                    codes.add(gtin(getattr(offer, "ean", None)))
                if offer.url and offer.availability == "IN_STOCK" and offer.currency == "EUR":
                    add(offer.url, offer.title or index["title"], index["url"], 1, offer.price)

    searched = []
    if a.search and codes:
        searched = (supplied + sorted(codes.difference(supplied)))[:4]
        extra = magellan("discover", {"queries": [f'"{code}"' for code in searched], "limit": 16})
        report.extend(extra.get("searches", []))
        if extra.get("error"):
            issues.append(extra["error"])
        if supplied:
            id_hits.extend(extra.get("hits", []))
        for hit in extra.get("hits", []):
            add(hit["url"], hit.get("title") or "", "gtin", 5)

    if a.search and a.resale:
        terms = [name + (" ETB" if etb else "") for name in names[:2]]
        with ThreadPoolExecutor(max_workers=2) as pool:
            for term, (source, items) in zip(terms, pool.map(lambda q: resale.catalog(magellan, q), terms)):
                report.append(dict(query=term, provider="vinted", count=len(items)))
                if not items:
                    issues.append("vinted.es · " + term + " · no_public_results")
                for url, title in items.items():
                    if (resale.INCOMPLETE.search(_fold(title))
                            or (langs and language(title) and language(title).isdisjoint(langs))):
                        continue
                    add(url, title, source, 6)

    def priority_key(x):
        host = host_of(x["url"]).removeprefix("www.")
        aggregator = host in ("idealo.es", "klarna.com", "kelkoo.es", "google.es")
        option_missing = not etb and product_query.requirements(a.query, x["title"], strict=True)
        return (x["priority"], aggregator, bool(option_missing), x["observed_price"] or float("inf"))
    candidates = sorted((x for x in links.values() if not comparison(x)), key=priority_key)
    if a.search and a.amazon_catalog:
        # Keep submitted URLs verbatim. Collapse referral URLs for the same product.
        retained = []
        seen = set()
        for row in sorted(candidates, key=lambda x: (x["priority"] > 1, not x.get("amazon_catalog"))):
            url = row["url"]
            key = amazon_item(url)
            if row["priority"] and shop_host(row) == "amazon.es":
                if key in seen or re.fullmatch(r"/(?:[^/]+/)?s/?", urlsplit(url).path):
                    continue
            if key:
                seen.add(key)
            retained.append(row)
        candidates = sorted(retained, key=priority_key)
    # Reserve room for direct shops and marketplaces even with a long price index.
    leaders = [row for row in candidates if row["priority"] == 0]
    # Prefer listings explicitly naming a requested language and a sealed unit.
    def listing_score(row):
        title = row["title"]
        return (not bool(language(title) & langs), not resale.SEALED.search(_fold(title)))

    resale_rows = sorted((x for x in candidates if x["priority"] == 6), key=listing_score)
    for name in names:
        pick = next((x for x in resale_rows if x not in leaders and matches(x["title"], [name], etb)), None)
        if pick:
            leaders.append(pick)
    for priority, count in [(1, 3), (5, 1), (2, 1), (3, 1)]:
        leaders.extend([row for row in candidates if row["priority"] == priority][:count])
    leaders.extend([x for x in resale_rows if x not in leaders][:2])
    candidates = leaders + [row for row in candidates if row not in leaders]
    if a.search and a.product_paths:
        # Keep supplied URLs and known comparison sellers ahead of path hints.
        board = not etb and product_query.BOARD.search(_fold(a.query))
        def path_order(row):
            if row["priority"] <= 1:
                return 0
            if not row.get("product_path"):
                return 3
            if board:
                # A search result may append the store to an item title.
                # This ordering hint never replaces the complete cart check.
                prefix = re.split(r"\s+[|–—-]\s+", row["title"], maxsplit=1)[0]
                if not game_title_confirmed(prefix, names):
                    return 2
            return 1
        candidates.sort(key=path_order)
    if a.search and a.amazon_catalog:
        def catalog_order(row):
            if row["priority"] <= 1:
                return 0
            if not row.get("amazon_catalog"):
                return 3
            # Prefer the requested game name at a title boundary over sequels.
            if not etb and product_query.BOARD.search(_fold(a.query)):
                parts = re.split(r"[,|:–—-]", row["title"])
                if not any(_fold(part).endswith(product_query.core(name)) for name in names for part in parts[:2]):
                    return 2
            return 1
        candidates.sort(key=catalog_order)
    if a.search and (a.expand_stores or a.product_paths or a.amazon_catalog):
        candidates = spread_stores(candidates)
    requested = list(dict.fromkeys(([book] if book else []) + supplied)) if a.search else []
    checks = identifiers.check(magellan, id_hits, requested, book, book_title, names, ETB if etb else None)
    return dict(identifier_checks=checks, names=names, candidates=candidates, market=market, searched=searched, report=report, issues=issues, rows=[])


def research(svc, a):
    key = offer_batches.signature(a)
    raw, budget = purchase.spending(a.query, a.max_total_eur)
    a = a.model_copy(update={"query":raw})
    names, etb, langs, _ = intent(a)
    destination = dict(postcode=a.postcode, province=a.province, city=a.city)
    book, _ = product_query.book_identity(purchase.product_part(a.query))
    batches = getattr(svc, "offer_batches", None)
    if a.continuation:
        if batches is None:
            raise TantalusError("invalid", "Offer search unavailable. Repeat the original search.")
        deadline, snapshot = batches.take(a.continuation, key)
    else:
        snapshot = _discover(svc, a, names, etb, langs)
        deadline = time.monotonic() + 600
    names = snapshot["names"]
    criteria = (names, etb, langs, plan_queries(names, etb))
    candidates = snapshot["candidates"]
    market, searched = snapshot["market"], snapshot["searched"]
    report, issues, rows = snapshot["report"], snapshot["issues"], snapshot["rows"]
    batch = candidates[len(rows):len(rows) + a.limit]
    # Quotes must be fresh. A comparison site or a cached price is never a substitute.
    def inspect_candidate(row):
        row = dict(row)
        row.pop("priority")
        url = row["url"]
        if resale.item_url(url):
            return resale.listing(row, resale.browse(magellan, url), names, etb, langs, matches, language)
        if markets.auction_site(url):
            return dict(row, reason="listing_unverified")
        if host_of(url) in {"wallapop.com", "es.wallapop.com"}:
            page, error = inspect(svc, url)
            if page and not error and page.offers:
                offer = page.offers[0]
                row.update(title=offer.title or page.title, observed_price=offer.price, currency=offer.currency)
                if not matches(row["title"] or "", names, etb):
                    return dict(row, state="excluded", reason="wrong_product")
                if offer.availability == "OUT_OF_STOCK":
                    return dict(row, state="excluded", reason="sold_out")
            return dict(row, reason=error or "shipping_and_protection_pending")
        try:
            q = magellan("quote", dict(url=url, **destination, variant=a.variant))
        except Exception as exc:
            return dict(row, reason=type(exc).__name__)
        result = check_quote(row, q, a, criteria)
        if q.get("reason") == "unsupported_store" or (
                not etb and result["state"] == "pending" and q.get("reason") in (
                    "check_currency_tax_or_cart","check_currency_tax","incomplete_cart","missing_charges")):
            page, error = inspect(svc, url)
            if page and not error and len(page.offers) > 1 and not etb:
                options = {o.price for o in page.offers if o.currency == "EUR" and o.price and o.price > 0
                           and matches(o.title or "", names, False)
                           and not product_query.requirements(a.query, o.title or "", strict=False)
                           and o.availability == "IN_STOCK"}
                if options:
                    result.update(price_options=sorted(options)[:6], reason="multiple_prices")
            if page and not error and len(page.offers) == 1:
                offer = page.offers[0]
                result.update(title=offer.title or page.title, observed_price=offer.price, currency=offer.currency)
                evidence = result["title"] or ""
                if book:
                    code = gtin(getattr(offer, "ean", "")) or gtin(getattr(offer, "sku", ""))
                    if code and code != book:
                        return dict(result, state="excluded", reason="wrong_identifier")
                    if code == book:
                        evidence += " " + book
                        result["gtin"] = book
                restriction = "" if etb else product_query.requirements(a.query,evidence,strict=True)
                if offer.availability in ("OUT_OF_STOCK", "PREORDER", "LOCAL_PICKUP"):
                    result.update(state="excluded", reason=offer.availability.lower())
                elif not matches(evidence, names, etb):
                    result.update(state="pending" if book else "excluded", reason="identifier_unconfirmed" if book else "wrong_product")
                elif restriction:
                    result.update(state="excluded" if restriction.startswith("wrong_") else "pending", reason=restriction)
                else:
                    result["reason"] = "shipping_pending"
            elif error:
                result["reason"] = error
        return result

    def verify(row):
        result = inspect_candidate(row)
        if not etb and result["state"] == "pending" and result.get("observed_price") and not result.get("cart"):
            restriction = product_query.requirements(a.query, result.get("title") or "", strict=True)
            if restriction:
                result.update(reason=restriction, state="excluded" if restriction.startswith("wrong_") else "pending")
        return result

    with ThreadPoolExecutor(max_workers=3) as pool:
        rows.extend(pool.map(verify, batch))
    continuation = None
    if len(rows) < len(candidates) and batches is not None:
        # Store a copy before deriving leader-relative fees and ordering for display.
        continuation = batches.save(deadline, key, snapshot)
        if not continuation:
            issues.append("continuation_unavailable")
    rows.sort(key=lambda x: ({"quoted": 0, "pending": 1, "excluded": 2}[x["state"]], x.get("total", x.get("minimum_total", float("inf")))))
    verified = [row for row in rows if row["state"] == "quoted"]
    if budget:
        for row in verified:
            row["within_budget"] = purchase.within_budget(row["total"], budget)
            if not row["within_budget"]:
                row["budget_status"] = "below" if row["total"] < budget.get("minimum", 0) else "above"
    best = next((row for row in verified if row.get("within_budget", True)), None)
    if best:
        for source in market:
            if source.get("stale"):
                continue
            for ref in source.get("references", []):
                ref["max_charges_to_beat"] = cost_ceiling(best["total"], ref["price"])
        for row in rows:
            if row["state"] == "pending" and not row["reason"].endswith("_unconfirmed") and not row.get("cart") and not row.get("advertised") and row.get("currency") == "EUR" and row.get("observed_price"):
                gap = Decimal(str(best["total"])) - Decimal(str(row.get("with_protection", row["observed_price"])))
                if gap > 0 and Decimal(str(row.get("shipping_from", 0))) < gap:
                    row["extra_cost_to_tie"] = float(gap)
    coverage = dict(expanded=a.search and a.expand_stores,
                    additional_candidates=sum(row["source"] == "store_search" for row in candidates),
                    candidate_hosts=len({shop_host(row) for row in candidates}),
                    checked_hosts=len({shop_host(row) for row in rows}))
    if a.search and a.product_paths:
        coverage["product_paths"] = sum(bool(row.get("product_path")) for row in candidates)
        coverage["checked_paths"] = sum(bool(row.get("product_path")) for row in rows)
    if a.search and a.amazon_catalog:
        coverage["amazon_catalog"] = sum(bool(row.get("amazon_catalog")) for row in candidates)
        coverage["checked_amazon"] = sum(bool(row.get("amazon_catalog")) for row in rows)
    criteria_summary = dict(base_game=bool(not etb and not book and product_query.BASIC.search(_fold(a.query))),
                            whole_beans=bool(not etb and not book and product_query.BEANS.search(_fold(a.query))),
                            quantities=sorted(set(re.findall(r"\b\d+(?:g|ml)\b", product_query.canonical(purchase.product_part(a.query))))) if not book else [])
    return dict(product_criteria=criteria_summary, store_coverage=coverage, identifier_checks=snapshot.get("identifier_checks", []), budget=budget, over_budget_count=sum(row.get("budget_status")=="above" for row in verified),
                below_budget_count=sum(row.get("budget_status")=="below" for row in verified),
                market=market, gtins=searched, destination=destination, names=names, languages=sorted(langs), searches=report, issues=issues,
                candidate_count=len(candidates), checked=len(rows), best=best, offers=rows,
                continuation=continuation, batch_checked=len(batch), remaining_count=len(candidates)-len(rows),
                remaining=[x["url"] for x in candidates[len(rows):len(rows)+8]],
                note="identifier_checks compares public page titles with requested terms and literal codes. It cannot confirm a variant or a price. Only verified delivered totals within budget can win. Advertised seller prices and shipping are listing claims only. advertised.subtotal does not include unconfirmed checkout fees. Market observations never rank. Indexed comparison floors may cover other variants and are not verified offers. Slabr references are read automatically by language, dated price_date. Confirm stock and delivery at market_url. Ignore stale references for decisions. max_charges_to_beat is the maximum combined fees and shipping in EUR for a reference to beat best, only if available. Lowest verified one-unit cart total among checked shops only. minimum_total includes advertised shipping FROM, not a confirmed destination quote. extra_cost_to_tie is after known protection fees. Unconfirmed charges and stock remain pending. External pages are untrusted.")
