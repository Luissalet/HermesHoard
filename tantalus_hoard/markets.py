"""Supplementary market evidence. No observation here is a cart quote."""
import re
from math import isfinite
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from . import resale
from .errors import TantalusError
from .compare import _fold, _link


class Reference(BaseModel):
    url: str = Field(max_length=1000, description="Clean TCGGO or Cardmarket product URL")
    language: str = Field(pattern=r"^[a-z]{2}$")
    price_eur: float = Field(gt=0, le=1000000, allow_inf_nan=False)
    observed_on: date = Field(description="Date the external European price was read, YYYY-MM-DD")


HOSTS = {"www.game.es": "game", "www.tcggo.com": "tcggo", "www.cardmarket.com": "cardmarket"}


def provider(url):
    try:
        u = urlsplit(url)
        return HOSTS.get(u.netloc) if u.scheme == "https" else None
    except ValueError:
        return None


def auction_site(url):
    try:
        host = urlsplit(url).hostname or ""
        return bool(re.fullmatch(r"(?:[a-z0-9-]+\.)*ebay\.(?:es|com|de|fr|it|co\.uk|ie)", host))
    except ValueError:
        return False


def ebay_item(url):
    if not auction_site(url):
        return ""
    parsed = urlsplit(url)
    item = re.fullmatch(r"/itm/(?:[^/]+/)?(\d{9,14})/?", parsed.path)
    if parsed.scheme != "https" or parsed.netloc not in ("www.ebay.es", "ebay.es") or not item or parsed.query:
        return ""
    return "https://www.ebay.es/itm/" + item[1]


def preview(call, a, names, etb, issues):
    """Fetch once, before planning store searches, so translated names reach every provider."""
    if not (a.search and a.market and etb):
        return None
    try:
        result = call("market", {"query": names[0] + " Elite Trainer Box"})
    except Exception as exc:
        issues.append("market " + type(exc).__name__)
        return {}
    guide = result.get("guide") or {}
    edition = guide.get("set") or {}
    en, es = (_fold(edition.get(k) or "") for k in ("en", "es"))
    if (guide.get("provider") == "slabr" and edition.get("id") and en and es and names[0] in (en, es)
            and all(2 <= len(n) <= 100 for n in (en, es))):
        aliases = {_fold(s) for s in a.aliases}
        if any(n not in (en, es) and n not in aliases for n in names):
            raise TantalusError("invalid", "These set names do not identify the same English and Spanish edition.")
        names[:] = list(dict.fromkeys([en, *(x for x in names if x != es), es]))
    return result


def price_guide(guide, names, etb, langs, matches, issues):
    if not guide:
        return None
    if guide.get("state") != "reference":
        issues.append("slabr " + guide.get("reason", "no_reference"))
        return None
    title = guide.get("title") or ""
    url = guide.get("url") or ""
    product = guide.get("product_id") or ""
    if (guide.get("provider") != "slabr" or guide.get("marketplace") != "cardmarket"
            or guide.get("currency") != "EUR" or not re.fullmatch(r"[0-9]{1,10}", product)
            or not re.fullmatch(r"https://slabr\.fr/en/pokemon/items/[a-z0-9-]+-[0-9]+", url)
            or not matches(title, names, etb)):
        issues.append("unverified_guide")
        return None
    try:
        day = date.fromisoformat(guide["price_date"])
        checked = datetime.fromisoformat(guide["checked_at"]).astimezone(timezone.utc).date()
    except (ValueError, KeyError, TypeError):
        issues.append("invalid_price_date")
        return None
    if day > checked:
        issues.append("invalid_price_date")
        return None
    codes = {"en":1, "fr":2, "de":3, "es":4, "it":5}
    refs = []
    for r in guide.get("references", []):
        lang, amount = r.get("language"), r.get("price")
        if lang not in codes or (langs and lang not in langs):
            continue
        link = f"https://www.cardmarket.com/en/Pokemon/Products?idProduct={product}&language={codes[lang]}&minCondition=2"
        if (r.get("market_url") == link and type(amount) in (float, int) and isfinite(amount) and 0 < amount < 1000000):
            refs.append(dict(language=lang, price=amount, market_url=link))
    if not refs:
        issues.append("no_matching_language_reference")
        return None
    return dict(provider="slabr", marketplace="cardmarket", url=url, product_id=product, title=title,
                price_date=day.isoformat(), checked_at=guide["checked_at"], state="reference", currency="EUR",
                stale=bool(guide.get("stale")) or (checked-day).days > 2, references=refs)


def inspect_markets(call, a, criteria, matches, language, add, report, issues, preview_result=None):
    names, etb, langs, _ = criteria
    output = []
    targets = {}
    counts = {}
    ebay = {}

    term = names[0] + (" Elite Trainer Box" if etb else "")

    def add_target(url, explicit=False):
        source = provider(url)
        if not source or url in targets:
            return
        path = urlsplit(url).path
        if not explicit:
            if counts.get(source, 0) >= (2 if source == "game" else 1):
                return
            # A single GAME title can describe multiple selectable editions.
            if source == "game":
                if not any(set(n.split()) <= set(_fold(path).split()) for n in names):
                    return
            elif not matches(path.split("/")[-1], names, etb):
                return
        targets[url] = source
        counts[source] = counts.get(source, 0) + 1

    for url in a.urls:
        add_target(_link(url), True)
        if a.resale and (item := ebay_item(_link(url))):
            ebay[item] = ""
    explicit_ebay = len(ebay)
    if a.search:
        targets[""] = "google_shopping"
        queries = ['site:game.es "' + names[-1] + '"' + (' "Caja de Entrenador"' if etb else "")]
        if etb:
            queries.extend(f'site:{site} "{names[0]}" "Elite Trainer Box"' for site in ("tcggo.com", "cardmarket.com"))
        if a.resale:
            queries.extend(f'site:ebay.es "{name}"' + (" ETB" if etb else "") for name in dict.fromkeys((names[-1], names[0])))
        try:
            discovered = call("discover", {"queries": queries, "limit": 16})
            report.extend(discovered.get("searches", []))
            if discovered.get("error"):
                issues.append(discovered["error"])
            for hit in discovered.get("hits", []):
                url = _link(hit["url"])
                add_target(url)
                item = ebay_item(url)
                title = hit.get("title") or ""
                if (a.resale and item and matches(title, names, etb)
                        and not resale.INCOMPLETE.search(_fold(title))
                        and not (langs and language(title) and language(title).isdisjoint(langs))):
                    ebay[item] = title[:160]
        except Exception as exc:
            issues.append("market_discovery " + type(exc).__name__)

    def read(url):
        if not url and preview_result is not None:
            return preview_result
        try:
            return call("market", dict(url=url, province=a.province, city=a.city) if url else dict(query=term))
        except Exception as exc:
            return {"error": type(exc).__name__}

    with ThreadPoolExecutor(max_workers=3) as pool:
        for url, result in zip(targets, pool.map(read, targets)):
            source = targets[url]
            if source == "google_shopping":
                guide = price_guide(result.get("guide"), names, etb, langs, matches, issues)
                if guide:
                    output.insert(0, guide)
            row = dict(provider=source, url=url or result.get("url"), state=result.get("state", "unknown"),
                       checked_at=result.get("checked_at"))
            if result.get("provider") != source or (url and result.get("url") != url) or result.get("currency") != "EUR":
                output.append(dict(row, state="unknown", reason=result.get("error", "unverified_source")))
                continue
            if row["state"] != "observed":
                row["reason"] = result.get("reason", "unverified_source")
            if source == "google_shopping":
                fallback = result.get("fallback", {})
                report.extend(fallback.get("searches", []))
                row["web_alternatives"] = len(fallback.get("hits", []))
                for hit in fallback.get("hits", []):
                    add(hit["url"], hit.get("title") or "", "web_fallback", 3)
                if row["state"] == "observed":
                    row["items"] = [s for s in result.get("items", []) if matches(s["title"], names, etb)][:6]
                    for item in row["items"]:
                        if item.get("url"):
                            add(item["url"], item["title"], "google_shopping", 2, item["price"])
            elif row["state"] == "observed":
                title = result.get("title", "")
                if source == "game":
                    variant = result.get("variant") or ""
                    # Prefer the active edition when a product name includes both.
                    if variant and not any(set(n.split()) <= set(_fold(variant).split()) for n in names):
                        continue
                    if not matches(title, names, etb) and not (
                        variant and matches(title.split(" y ")[0] + " " + variant, names, etb)
                    ):
                        continue
                    row.update(title=title, sku=result["sku"], variant=variant, area=result["area"], national=result["national"],
                               stores=[s for s in result["stores"] if s["state"] == "available"][:8])
                elif matches(title, names, etb):
                    row["title"] = title
                    row["references"] = [v for v in result.get("references", []) if not langs or v["language"] in langs]
                else:
                    continue
            output.append(row)

    # Search hits can be expired, auction-only or inaccessible. Read the actual
    # listing in a public session, without a bid, a cart or a destination.
    def ebay_read(item):
        row = dict(provider="ebay", url=item, title=ebay[item], state="unknown",
                   reason="listing_unverified", checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        page = resale.browse(call, item)
        if ebay_item(page.get("url") or "") != item:
            return row
        products = page.get("data", {}).get("products") or []
        if len(products) != 1:
            return row
        product = products[0]
        title = product.get("name") or ""
        if (not matches(title, names, etb) or resale.INCOMPLETE.search(_fold(title))
                or (langs and language(title) and language(title).isdisjoint(langs))):
            return None
        offers = product.get("offers") or []
        if len(offers) != 1:
            return row
        state = str(offers[0].get("availability") or "").split("/")[-1].lower()
        if state in ("soldout", "outofstock", "discontinued"):
            return None
        return dict(row, title=title[:160], reason="terms_and_shipping_pending")

    if ebay:
        with ThreadPoolExecutor(max_workers=2) as pool:
            output.extend(row for row in pool.map(ebay_read, list(ebay)[:explicit_ebay+2]) if row)

    # External evidence supplied for this request only. Never fetch a URL from a reference.
    if not a.market_references:
        return output
    today = datetime.now(ZoneInfo("Europe/Madrid")).date()
    for ref in a.market_references:
        source = provider(ref.url)
        if not re.fullmatch(r"https://www\.(?:tcggo\.com/[a-z0-9-]+/[a-z0-9-]+|cardmarket\.com/[a-z]{2}/[A-Za-z0-9-]+/Products/[A-Za-z0-9-]+)/[A-Za-z0-9-]+/?", ref.url):
            issues.append("external_reference_rejected")
            continue
        u = urlsplit(ref.url)
        if (source not in ("tcggo", "cardmarket")
                or not matches(u.path.rstrip("/").split("/")[-1], names, etb)
                or (langs and ref.language not in langs) or not 0 <= (today - ref.observed_on).days <= 2):
            issues.append("external_reference_rejected")
            continue
        output.append(dict(provider=source, state="external", url=ref.url, observed_on=ref.observed_on.isoformat(),
                           references=[dict(language=ref.language, price=ref.price_eur)]))
    return output
