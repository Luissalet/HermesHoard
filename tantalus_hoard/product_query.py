"""Separate product identity, requested options and evidence from search text."""

import re
from urllib.parse import urlsplit

from .compare import _fold
from .errors import TantalusError


CONDITION = re.compile(r"\b(?:nuevo[s]?|nueva[s]?|a estrenar|brand new)\b")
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
MODEL = re.compile(r"\b(?:[a-z]{1,6}\s*)?\d{2,}[a-z0-9]*\b|\b\d+[a-z]\b")
BASIC = re.compile(r"\b(?:edicion basica|juego (?:basico|base)|base game)\b")
EXPANSION = re.compile(
    r"\b(?:expansion|ampliacion|extension|big box|plus|deluxe|viaje|junior|5 6 jugadores|juego de cartas|console edition|videojuego)\b"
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


def canonical(text):
    s = _fold(text)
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
    for pattern in (CONDITION, SINK_NO, SINK_YES, BASIC):
        s = pattern.sub(" ", s)
    s = re.sub(r"\bjuego de mesa\b", " ", s)
    return " ".join(s.split()) or canonical(part)


def contains(text, name):
    key = core(name)
    if re.fullmatch(r"97[89]\d{10}", key):
        return bool(re.search(r"(?<!\d)" + r"[\s-]*".join(key) + r"(?!\d)", text))
    words = set(canonical(text).split())
    if "sdxc" in key.split() and any(x.startswith("microsd") for x in words):
        return False
    return set(key.split()) <= words


def requirements(query, text, *, strict):
    """A missing option can be investigated. Only explicit confirmation can rank."""
    request = re.split(r"\b(?:con envio|delivered to|shipping to|para enviar)\b", _fold(query))[0]
    evidence = _fold(text)
    if MODEL.search(request):

        def editions(s):
            return set(
                re.findall(
                    r"\b(?:pro|max|ultra|plus|lite|mini|slim|deluxe|premium|fe|se edition|edicion limitada|limited edition|edicion especial|special edition)\b",
                    s,
                )
            )

        want, actual = editions(request), editions(evidence)
        if actual - want or (re.search(r"\d\+", text) and not re.search(r"\d\+", query)):
            return "wrong_variant"
        if strict and (want - actual or (re.search(r"\d\+", query) and not re.search(r"\d\+", text))):
            return "variant_unconfirmed"
    if strict:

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
        if strict and not BASIC.search(evidence):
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
