"""Separate product identity, requested options and evidence from search text."""

import re
from urllib.parse import urlsplit

from .compare import _fold
from .errors import TantalusError
from .purchase import product_part


CONDITION = re.compile(r"\b(?:nuevo[s]?|nueva[s]?|a estrenar|brand new|new)\b")
SECONDHAND = re.compile(
    r"\b(?:usad[oa]s?|segunda mano|reacondicionad[oa]s?|refurbished|used|preowned|pre owned|open box|seminuev[oa]s?|"
    r"(?:como|casi|no|practicamente) (?:a estrenar|nuev[oa]s?)|(?:like|as|almost|not) (?:brand )?new)\b"
)
SINK_NO = re.compile(r"\b(?:sin disipador|sin heatsink|without (?:a )?heatsink|no heatsink)\b")
SINK_YES = re.compile(r"\b(?:con (?:disipador|heatsink)|with (?:a )?heatsink|heatsink|disipador)\b")
COLOURS = {
    "black": r"negr[oa]s?|black",
    "white": r"blanc[oa]s?|white",
    "graphite": r"grafito|graphite",
    "silver": r"platead[oa]s?|plata|silver",
    "blue": r"azul(?:es)?|blue",
    "red": r"roj[oa]s?|red",
    "pink": r"rosa|pink",
}
MODEL = re.compile(r"\b[a-z]{1,6}\d+[a-z0-9]*\b|\b(?:[a-z]{1,6}\s*)?\d{2,}[a-z0-9]*\b|\b\d+[a-z]\b")
BASIC = re.compile(r"\b(?:edicion basica|juego (?:de mesa )?(?:basico|base)|base game|board game base)\b")
BOARD = re.compile(r"\b(?:juego de mesa|board game)\b")
BEANS = re.compile(r"\b(?:en granos?|granos? de cafe|whole (?:coffee )?beans?|coffee beans?)\b")
GROUND = re.compile(r"\b(?:molid[oa]s?|ground|capsulas?|capsules?|instantane[oa]|soluble|monodosis|pods?)\b")
MULTI_WEIGHT = re.compile(r"\b(?:[2-9]|\d{2,})\s*x\s*\d+\s*(?:kg|g|gr|ml)\b|\b\d+\s*(?:kg|g|gr|ml)\s*x\s*(?:[2-9]|\d{2,})\b")
EXPANSION = re.compile(
    r"\b(?:expansion(?:es|s)?|ampliacion|extension|(?:requiere|necesita|precisa|sin|no incluye|para|compatible con) (?:el |un |del )?juego|"
    r"(?:requires?|needs?|without|for|compatible with) (?:the |a )?base game|base game (?:required|not included)|big box|plus|deluxe|viaje|junior|5 6 jugadores|juego de cartas|console edition|videojuego)\b"
)
ISBN = re.compile(r"^(?:isbn(?:[ -]?1[03])?\s*[: ]\s*)?((?:[0-9][ -]?){9,12}[0-9x])$", re.I)


def isbn(text):
    """Check ISBN-10/13 and return the canonical ISBN-13."""
    explicit = text.strip().lower().startswith("isbn")
    m = ISBN.fullmatch(text.strip())
    if not m:
        if explicit and re.fullmatch(r"isbn[0-9Xx: -]*", text.strip(), re.I):
            raise TantalusError("invalid", "Expected ISBN-10 or ISBN-13")
        return ""
    code = re.sub(r"[ -]", "", m[1].upper())
    if not explicit and not code.startswith(("978", "979")):
        return ""
    if len(code) == 10:
        if sum((10 - i) * (10 if x == "X" else int(x)) for i, x in enumerate(code)) % 11:
            raise TantalusError("invalid", "Invalid ISBN-10 check digit")
        code = "978" + code[:9]
    elif len(code) != 13 or not code.startswith(("978", "979")):
        raise TantalusError("invalid", "Expected ISBN-10 or ISBN-13")
    check = str(-sum((1 if i % 2 == 0 else 3) * int(x) for i, x in enumerate(code[:12])) % 10)
    if len(code) == 13 and code[-1] != check:
        raise TantalusError("invalid", "Invalid ISBN-13 check digit")
    return code[:12] + check


BOOK_NUMBER = re.compile(r"\b(?:isbn(?:[ -]?1[03])?\s*[: ]\s*(?:\d[ -]?){9,12}[\dx]|97[89]\d{10})\b", re.I)


def book_identity(raw):
    code = isbn(raw)
    if code:
        return code, ""
    matches = list(BOOK_NUMBER.finditer(raw))
    if not matches:
        return "", ""
    if len(matches) > 1:
        raise TantalusError("invalid", "Use a single ISBN per comparison")
    code = isbn(matches[0][0])
    title = _fold(BOOK_NUMBER.sub(" ", raw))
    title = re.sub(r"^(?:(?:the|book|libro|de|del|con|el|la) )+", "", title)
    title = re.sub(r"\b(?:con|with)$", "", title).strip()
    return code, title


def normalize_weight(text):
    text = re.sub(r"[×✕✖]", "x", text)
    def grams(m):
        return str(int(m[1]) * 1000 + int(m[2].ljust(3, "0"))) + "g"

    text = re.sub(r"\b(\d+)\s*(?:kilos?|kilogramos?|kilograms?|kgs)\b", r"\1 kg", text, flags=re.I)
    text = re.sub(r"\b(\d+)\s*(?:gramos?|grams?|grs)\b", r"\1 g", text, flags=re.I)
    return re.sub(r"\b(\d{1,5})[.,](\d{1,3})\s*kg\b", grams, text, flags=re.I)


def canonical(text):
    s = _fold(normalize_weight(text))
    s = BEANS.sub("grano", s)
    s = re.sub(r"\b(\d+) (kg|ml|gr|g)\b", r"\1\2", s)
    s = re.sub(r"\b(\d+)kg\b", lambda m: str(int(m[1]) * 1000) + "g", s)
    s = re.sub(r"\b(\d+)gr\b", r"\1g", s)
    s = re.sub(r"\b(\d+) (tb|gb|mb|mah|hz|ghz|mhz|mm|w)\b", r"\1\2", s)
    s = re.sub(r"\b([a-z]{1,4}) (\d{2,}[a-z]+\d\w*)\b", r"\1\2", s)
    s = re.sub(r"\b(uhs) (i{1,3}|[123])\b", r"\1\2", s)
    for n, roman in (("1", "i"), ("2", "ii"), ("3", "iii")):
        s = re.sub(r"\buhs" + n + r"\b", "uhs" + roman, s)
    s = re.sub(r"\bmicro (sd(?:xc|hc)?)\b", r"micro\1", s)
    return s


def colors(s):
    return {k for k, pattern in COLOURS.items() if re.search(r"\b(?:" + pattern + r")\b", s)}


def clean_term(part):
    s = re.sub(
        r"\b(?:mas barat[oa]s?|al mejor precio|al menor precio|barat[oa]s?|mejor oferta|cheapest)\b",
        " ",
        part,
    )
    s = re.sub(r"^(?:(?:los|las|unos|unas|un|una|el|la) )+", "", s.strip())
    return " ".join(s.split())


def core(part):
    """Use a broader name for discovery. Recheck every option on the actual item."""
    s = canonical(part)
    if MODEL.search(_fold(part)):
        for pattern in COLOURS.values():
            s = re.sub(r"\b(?:" + pattern + r")\b", " ", s)
        s = re.sub(r"\b(?:headphones|zapatillas|sneakers)\b", " ", s)
    for pattern in (CONDITION, SINK_NO, SINK_YES, BASIC, SIZE, NO_ADS, NO_GAME):
        s = pattern.sub(" ", s)
    s = re.sub(r"\b(?:juego de mesa|consola)\b", " ", s)
    s = BOARD.sub(" ", s)
    return " ".join(s.split()) or canonical(part)


def contains(text, name):
    book = re.search(r"\b97[89]\d{10}$", name)
    if book:
        title = _fold(name[: book.start()])
        return bool(re.search(r"(?<!\d)" + r"[\s-]*".join(book[0]) + r"(?!\d)", text)) and set(
            title.split()
        ) <= set(_fold(text).split())
    key = core(name)
    words = set(canonical(text).split())
    if re.search(r"\w\+(?=\s|$|[,.)])", text):
        words.add("plus")
    if "sdxc" in key.split() and any(x.startswith("microsd") for x in words):
        return False
    return set(key.split()) <= words


SIZE = re.compile(r"\b(?:talla|size|eu)\s+([2-5]\d)(?:\s+([015]|[12] 3))?\b")
NO_ADS = re.compile(r"\b(?:sin (?:publicidad|anuncios)|no ads|ad free|without ads)\b")
NO_GAME = re.compile(r"\b(?:sin (?:juego|juegos)|solo consola|console only|without game)\b")


ACCESSORY = re.compile(
    r"\b(?:joy cons?(?: 2)?|joycons?(?: 2)?|mandos?|gamepads?|controllers?|carcasas?|fundas?|estuches?|"
    r"protector(?:es)? de pantalla|screen protectors?|carrying cases?|protective cases?|"
    r"recambios?|repuestos?|replacement(?:s| parts?)?|almohadillas?|earpads?|ear pads?|"
    r"cristal templado|tempered glass|protector(?:es)?|accesorios?|accessories|accessory|"
    r"cables?|cargador(?:es)?|chargers?|charging docks?|adaptador(?:es)?|adapters?)\b"
)
INCLUDED = re.compile(r"\b(?:incluye|con|sin|without|incluidos?|includes?|with|including|plus|regalo)(?: (?:un|una|dos|a|the|extra|de|[12]))* $")


def unrelated_accessory(request, evidence):
    """Distinguish a device from a standalone add-on mentioning its model."""
    if ACCESSORY.search(request) or re.search(r"\b(?:case|cover|dock|kit|mando|control|pad)\b", request):
        return False
    if not (MODEL.search(request) or re.search(r"\b(?:consola|console|switch|kindle|auriculares|headphones|ipad|iphone)\b", request)):
        return False
    # Avoid interpreting manufacturer package contents as the whole product.
    for match in ACCESSORY.finditer(evidence):
        if not INCLUDED.search(evidence[:match.start()]) and not re.match(
                r" (?:incluid[oa]s?|included|de regalo)\b", evidence[match.end():]):
            return True
    return False


def requirements(query, text, *, strict):
    """A missing option can be investigated. Only explicit confirmation can rank."""

    request = _fold(normalize_weight(product_part(query)))
    evidence = _fold(normalize_weight(text))
    if BEANS.search(request) and GROUND.search(evidence):
        return "wrong_variant"
    if re.search(r"\b\d+(?:g|ml)\b", canonical(request)) and MULTI_WEIGHT.search(evidence):
        return "wrong_variant"
    if BOARD.search(request) and not EXPANSION.search(request) and EXPANSION.search(evidence):
        return "wrong_variant"
    if unrelated_accessory(request, evidence):
        return "wrong_accessory"
    if re.search(r"\bdark roast\b", evidence) and "dark roast" not in request:
        return "wrong_variant"
    if NO_ADS.search(request):
        if re.search(r"\b(?:con (?:publicidad|anuncios)|with ads|ad supported)\b", evidence):
            return "wrong_variant"
        if strict and not NO_ADS.search(evidence):
            return "variant_unconfirmed"
    if NO_GAME.search(request):
        if re.search(r"\b(?:incluye juego|juego incluido|con juego|bundle|pack)\b", evidence):
            return "wrong_variant"
        if strict and not NO_GAME.search(evidence):
            return "variant_unconfirmed"
    if SIZE.search(request):
        if strict and re.search(
            r"\b(?:talla|eu|size)\s+\d{2}\s+(?:a |to |y |and |o |or |hasta )?[2-5]\d\b", evidence
        ):
            return "variant_unconfirmed"
        want = {m.groups() for m in SIZE.finditer(request)}
        sizes = {m.groups() for m in SIZE.finditer(evidence)}
        if sizes and want.isdisjoint(sizes):
            return "wrong_variant"
        if strict and (len(sizes) != 1 or sizes != want):
            return "variant_unconfirmed"

    def plus(s):
        return bool(re.search(r"\w\+(?=\s|$|[,.)])", s) or re.search(r"\bplus\b", _fold(s)))

    if plus(text) != plus(product_part(query)) and MODEL.search(request):
        if plus(text):
            return "wrong_variant"
        if strict:
            return "variant_unconfirmed"
    if MODEL.search(request):

        def editions(s):
            return set(
                re.findall(
                    r"\b(?:pro|max|ultra|plus|lite|mini|slim|deluxe|premium|fe|se edition|dark roast|edicion limitada|limited edition|edicion especial|special edition)\b",
                    s,
                )
            )

        want, actual = editions(request), editions(evidence)
        if (actual - want) - {"plus"}:
            return "wrong_variant"
        if strict and (want - actual) - {"plus"}:
            return "variant_unconfirmed"
    if strict:

        def mass(s):
            return set(re.findall(r"\b\d+(?:g|ml)\b", canonical(s)))

        if mass(request) and mass(request) != mass(evidence):
            return "variant_unconfirmed"

        def storage(s):
            return set(re.findall(r"\b\d+(?:tb|gb|mb)\b", canonical(s)))

        wanted_size, sizes = storage(request), storage(evidence)
        if wanted_size and not sizes:
            return "variant_unconfirmed"
        if wanted_size and sizes != wanted_size:
            return "wrong_variant" if sizes.isdisjoint(wanted_size) else "variant_unconfirmed"
    if CONDITION.search(request) and SECONDHAND.search(evidence):
        return "wrong_condition"
    if SINK_NO.search(request) or SINK_YES.search(request):
        wants_none = bool(SINK_NO.search(request))
        positive = SINK_YES.search(SINK_NO.sub(" ", evidence))
        negative = SINK_NO.search(evidence)
        if (wants_none and positive) or (not wants_none and negative):
            return "wrong_variant"
        if strict and not (positive or negative):
            return "variant_unconfirmed"
    if MODEL.search(request):
        wanted = colors(request)
        actual = colors(evidence)
        if wanted and actual and actual.isdisjoint(wanted):
            return "wrong_variant"
        if strict and wanted and (not actual or not actual <= wanted):
            return "variant_unconfirmed"
    if BASIC.search(request):
        if EXPANSION.search(evidence):
            return "wrong_variant"
        if strict and not (BASIC.search(evidence) or re.search(r"\bbasic[oa]\b", evidence)):
            return "variant_unconfirmed"
    if strict and CONDITION.search(request) and not CONDITION.search(evidence):
        return "condition_unconfirmed"
    return ""


def indexed(hit):
    """Keep labelled comparison floors apart from observed item prices."""
    url = hit.get("url") or ""
    try:
        host = urlsplit(url).netloc.lower().removeprefix("www.")
    except ValueError:
        return None
    if not url.startswith("https://") or host not in ("idealo.es", "klarna.com"):
        return None
    title = hit.get("title") or ""
    text = title if host == "idealo.es" else hit.get("snippet") or ""
    pattern = r" desde " if host == "idealo.es" else r"^El precio más bajo para [^€]{1,140}? es "
    match = re.search(pattern + r"(\d{1,3}(?:\.\d{3})*|\d{1,6}),(\d\d)\s*€", text, re.I)
    if not match:
        return None
    price = int(match[1].replace(".", "")) + int(match[2]) / 100
    if price <= 0:
        return None
    return dict(
        provider=host,
        state="indexed",
        title=title[:160],
        url=url,
        currency="EUR",
        price=price,
        reason="index_floor_unverified",
    )
