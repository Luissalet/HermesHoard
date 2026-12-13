"""Public resale listings. Buyer fees and 'from' shipping never constitute a destination quote."""
from datetime import datetime, timezone
from decimal import Decimal
import re
from urllib.parse import quote, urlsplit, unquote

from .compare import _fold

AMOUNT = r"(\d{1,6}(?:[. ]\d{3})*,\d{2})\s*€"
PRICES = re.compile(AMOUNT + r"\s+" + AMOUNT + r"\s*incl\.\s*(?:tasa de Vinted|protección)", re.I)
# Only the final shipping widget counts. User descriptions can mention other rates.
SHIPPING = re.compile(r"^Envío\n(?:desde\s+)" + AMOUNT + r"(?=\nComprar$)", re.I | re.M)
DEFECT = re.compile(r"\b(?:fallos?|defectos?|danad[oa]s?|rot[oa]s?|rasgad[oa]s?|desperfectos?|"
                    r"agujeros?|abollad\w*|dented|tear|torn|damaged|ripped|avaria|rasgo)\b")
INCOMPLETE = re.compile(r"\b(?:vaci[ao]s?|vac[íi]o|empty|leeg|vide|vuot[ao]|refilled|resealed|"
                        r"sin (?:cartas ni )?sobres|solo (?:la )?caja|solo accesorios|"
                        r"abiert[ao]|opened|unsealed|sin precinto|packs removed|"
                        r"(?:no|not|nao|non) (?:(?:esta|se|vende|viene|es|factory|viene de fabrica) ){0,3}"
                        r"(?:sellad[ao]|precintad[ao]|selad[ao]|sealed|sigillat[ao]))\b")
SEALED = re.compile(r"\b(?:precintad[ao]|sellad[ao]|sealed|selad[ao]|scelle|sigillat[ao]|versiegelt|sin abrir)\b")


def item_url(url):
    try:
        p = urlsplit(url)
        if p.hostname in ("www.vinted.es", "vinted.es") and p.scheme == "https" and re.fullmatch(
                r"/items/[0-9]+(?:-[^/?#]+)?/?", p.path):
            return "https://www.vinted.es" + p.path.rstrip("/")
    except ValueError:
        pass
    return ""


def browse(call, url, *, catalog=False):
    """Use a dedicated public session. Even failed extraction releases its slot."""
    session = None
    try:
        first = call("browser", {"op": "open", "url": url})
        session = first.get("session")
        if not session:
            return {}
        args = {"op": "extract", "session": session}
        if catalog:
            args["query"] = "/items/"
        return call("browser", args)
    except Exception:
        return {}
    finally:
        if session:
            try:
                call("browser", {"op": "close", "session": session})
            except Exception:
                pass  # The worker also has its own expiry.


def catalog(call, query):
    url = "https://www.vinted.es/catalog?search_text=" + quote(query, safe="")
    page = browse(call, url, catalog=True)
    links = {}
    for item in page.get("items", []):
        u = item_url(item.get("href") or "")
        if u:
            links[u] = unquote(u.split("/")[-1].partition("-")[2]).replace("-", " ")
    return url, links


def euros(s):
    return Decimal(s.replace(".", "").replace(" ", "").replace(",", "."))


def listing(row, page, names, etb, accepted, matches, language):
    result = dict(row, state="pending", platform="vinted", reason="listing_unverified",
                  checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    current = item_url(page.get("url") or "")
    if not current or current.split("-")[0] != row["url"].split("-")[0]:
        return result
    products = page.get("data", {}).get("products") or []
    if len(products) != 1:
        return result
    title = products[0].get("name") or ""
    result["title"] = title[:200]
    if not matches(title, names, etb):
        return dict(result, state="excluded", reason="wrong_product")
    offers = products[0].get("offers") or []
    if len(offers) != 1 or offers[0].get("currency") != "EUR":
        return result
    offer = offers[0]
    state = str(offer.get("availability") or "").split("/")[-1].lower()
    if state in ("soldout", "outofstock", "discontinued"):
        return dict(result, state="excluded", reason="sold_out")
    text = (page.get("text") or "").replace("\xa0", " ").replace("\u202f", " ")
    main = text.split("Compra y vende con seguridad")[0]
    prices = PRICES.search(main)
    if not prices or state != "instock" or not re.search(r"(?m)^Comprar$", main):
        return result
    price, protected = map(euros, prices.groups())
    if not re.fullmatch(r"\d+(?:\.\d+)?", str(offer.get("price"))) or not (
            Decimal(str(offer["price"])) == price and 0 < price <= protected):
        return dict(result, reason="price_conflict")
    result.update(currency="EUR", observed_price=float(price), buyer_fee=float(protected-price),
                  with_protection=float(protected), negotiable="Hacer una oferta" in main)
    age = re.search(r"Subido\s+(hace [^\n]{1,32})", main)
    if age:
        result["listing_age"] = age[1]
    count = re.search(r"Tu protección\s*\n[^\n]{1,90}\n(\d{1,7})(?:\n|$)", text)
    if count:
        result["review_count"] = int(count[1])
    rates = list(SHIPPING.finditer(main))
    rate = rates[-1] if rates else None
    if rate:
        shipping = euros(rate[1])
        result.update(shipping_from=float(shipping), minimum_total=float(protected+shipping))
    details = main[age.end() if age else prices.end():rate.start() if rate else len(main)]
    description = title + "\n" + details.split("\nComprar")[0]
    normalized = _fold(description)
    incomplete = INCOMPLETE.search(normalized)
    if etb and incomplete:
        return dict(result, state="excluded", reason="incomplete_item")
    langs = language(description.split("#")[0])
    result.update(languages=sorted(langs), sealed_claim=bool(not incomplete and SEALED.search(normalized)))
    defect = next((line for line in description.splitlines()
                   if DEFECT.search(re.sub(r"\b(?:sin|no|sem|ningun)\s+(?:ningun\s+)?\w+", "", _fold(line)))), "")
    if defect:
        result["condition_warning"] = " ".join(defect.split())[:180]
    if accepted and langs and langs.isdisjoint(accepted):
        return dict(result, state="excluded", reason="wrong_language")
    if accepted and (not langs or len(langs)>1):
        return dict(result, reason="language_unconfirmed")
    if etb and not result["sealed_claim"]:
        return dict(result, reason="seal_unconfirmed")
    return dict(result, reason="shipping_from" if rate else "shipping_pending")
