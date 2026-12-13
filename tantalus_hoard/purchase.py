"""Parse explicit spending limits independently from product numbers."""

import re
from decimal import Decimal
from .errors import TantalusError

MINIMUM = (
    r"(?:no (?:menos de|inferior a)|al menos|como m[ií]nimo|not under|not below|no less than|at least|>=|≥)"
)
PRICE_LIMIT = re.compile(
    rf"(?<!\w)(?P<op>{MINIMUM}|no m[aá]s de|no superior a|por menos de|menos de|inferior a|por debajo de|(?:for )?under|(?:for )?less than|below|"
    r"hasta|como m[aá]ximo|m[aá]ximo(?: de)?|presupuesto(?: de)?|up to|no more than|at most|budget(?: of)?|<=|≤|<)"
    r"\s*(?P<before>€|eur(?:os?)?)?\s*(?P<amount>(?:[1-9]\d{0,2}(?:,\d{3})+(?:\.\d{1,2})?|[1-9]\d{0,2}(?:\.\d{3})+(?:,\d{1,2})?|\d{1,7}(?:[.,]\d{1,2})?))"
    r"\s*(?P<after>€|eur(?:os?)?)?(?![\d.,]\d|\w)",
    re.I,
)
STRICT = re.compile(r"menos de|inferior|debajo|under|less than|below|^<$", re.I)


def spending(query, explicit=None):
    limits = []
    minimum = Decimal(0)
    if explicit is not None:
        if isinstance(explicit, bool):
            raise TantalusError("invalid", "Use a positive EUR budget")
        limits.append((Decimal(str(explicit)), False))

    def remove(m):
        nonlocal minimum
        if not (m["before"] or m["after"]):
            return m[0]
        number = m["amount"]
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?", number):
            number = number.replace(".", "")
        elif re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d{1,2})?", number):
            number = number.replace(",", "")
        amount = Decimal(number.replace(",", "."))
        if re.fullmatch(MINIMUM, m["op"], re.I):
            minimum = max(minimum, amount)
        else:
            limits.append((amount, bool(STRICT.search(m["op"]))))
        return " "

    query = PRICE_LIMIT.sub(remove, query)
    if not limits and not minimum:
        return query, None
    for value, _ in limits:
        if not value.is_finite() or not 0 < value <= 1_000_000 or value != value.quantize(Decimal("0.01")):
            raise TantalusError("invalid", "Use a positive EUR budget with at most two decimal places")
    budget = {"currency": "EUR"}
    if minimum:
        budget["minimum"] = float(minimum)
        query = re.sub(r"\s+(?:y|and)\s*$", " ", query, flags=re.I)
    if limits:
        amount, strict = min(limits, key=lambda item: (item[0], not item[1]))
        if minimum > amount or (minimum == amount and strict):
            raise TantalusError("invalid", "Conflicting EUR limits")
        budget.update(amount=float(amount), inclusive=not strict)
    return query, budget


def within_budget(total, budget):
    value = Decimal(str(total))
    if value < Decimal(str(budget.get("minimum", 0))):
        return False
    if "amount" not in budget:
        return True
    upper = Decimal(str(budget["amount"]))
    return value <= upper if budget["inclusive"] else value < upper


def product_part(raw):
    # A parenthetical specification is part of the product. Keep translated
    # names separate only where the domain parser knows the syntax.
    text = re.split(
        r"\b(?:with (?:free )?shipping|shipping to|delivered to|deliver to|shipped to|"
        r"con env[ií]o|env[ií]o (?:a|incluido)|para enviar|con entrega en)\b",
        raw,
        1,
        flags=re.I,
    )[0]
    text = re.sub(
        r"^\s*[¿?]?\s*(?:(?:where (?:can|could) i (?:buy|get|find)|how much (?:is|does)|"
        r"find me|please find|what is the (?:best |lowest )?price (?:for|of)|looking for|"
        r"cu[aá]nto (?:vale|cuesta)|precio de|d[oó]nde comprar|busca(?:me)?|the|a|an|el libro|libro)\s+)+",
        "",
        text,
        flags=re.I,
    )
    return re.sub(r"\s+(?:cost|online)\s*[?]?\s*$", "", text, flags=re.I).strip(" ¿?.,")
