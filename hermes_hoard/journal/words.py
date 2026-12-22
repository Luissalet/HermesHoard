"""The text of a page: what the person said, in the order it happened, with as little touched as possible.

Without a model the page carries their sentences, clean of stammers. With one, the model may only put them in order and join
them: :func:`faithful` compares word by word, number by number and name by name, and a paragraph that says anything they did
not say goes back to their own words.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

LEAD = re.compile(r"^(?:(?:e+h+|e+m+|m+h*m+|a+h+|uf+|bueno|pues nada|pues|vale|a ver|nada|well|so|um+|uh+|er+|okay|ok)\b[\s,.…:;-]*)+", re.I)
STAMMER = re.compile(r"(?:(?<=\s)|^)(?:e+h+|e+m+|m+h*m+|u+m+|u+h+)\b[,.…]*\s*", re.I)
AGAIN = re.compile(r"\b(el|la|los|las|un|una|de|del|en|que|y|a|me|se|le|lo|con|por|para|es|no|the|of|in|and|to|it|is|we|i)(?:,?\s+\1\b)+", re.I)
STOP = set("""a al algo alguna alguno ante antes aqui asi aun aunque bien cada casi como con contra cual cuando cuanto de del desde donde dos durante e el ella ellas ellos en entre era eran es esa ese eso esta
estaba estaban este esto estos fue fueron ha habia habian han hasta hay he hemos hizo la las le les lo los luego mas me mi mientras mis mucha mucho muy nada ni no nos nosotros o otra otro para pero poco por
porque primero pues que quien se segun ser si sido sin sobre solo son su sus tambien tan te tenia tenian tiene toda todas todo todos tras tu un una unas uno unos y ya yo
about after again all also an and any are as at be because been before but by could did do for from had has have he her here him his how i if in into is it its just like me more most my no not now of off on one only
or other our out over she so some such than that the their them then there these they this those through to too up us very was we were what when where which while who will with would you your""".split())
NUMBERS = {w: str(i) for i, w in enumerate("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho diecinueve veinte".split())}
NUMBERS.update({w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())})
NUMBERS.update({"una": "1", "un": "1", "treinta": "30", "cuarenta": "40", "cincuenta": "50", "sesenta": "60", "cien": "100", "media": ".5"})


def plain(word):
    return "".join(c for c in unicodedata.normalize("NFD", word.casefold()) if not unicodedata.combining(c))


def clean(text, spoken=False):
    """Their sentence, tidy. What was typed only loses stray spaces; what was spoken also loses its hesitations."""
    text = re.sub(r"[ \t\u00a0]+", " ", str(text or "")).strip()
    text = re.sub(r"\s*\n\s*", "\n", text)
    if spoken and text:
        out = []
        for sentence in re.split(r"(?<=[.!?…])\s+", text.replace("\n", " ")):
            sentence = STAMMER.sub("", LEAD.sub("", sentence))
            sentence = AGAIN.sub(lambda m: m.group(1), sentence)
            sentence = re.sub(r"\s+([,.;:!?])", r"\1", sentence).strip(" ,")
            if re.search(r"\w", sentence):
                out.append(sentence)
        text = " ".join(out)
    if text:
        at = next((i for i, c in enumerate(text) if c.isalpha()), 0)
        text = text[:at] + text[at].upper() + text[at + 1:]
        if text[-1].isalnum() or text[-1] in "»)\"":
            text += "."
    return text


def minutes(a, b):
    return abs((datetime.fromisoformat(a[:19]) - datetime.fromisoformat(b[:19])).total_seconds()) / 60


def said(entries):
    """``[{id, at, text, spoken}]``: what there is to say, cleaned, in its order."""
    out = []
    for e in entries:
        if e["kind"] not in ("text", "voice") or e["aside"]:
            continue
        text = clean(e["text"], spoken=e["kind"] == "voice" and "text" not in e["edited"])
        if text:
            out.append({"id": e["id"], "at": e["local"], "text": text, "spoken": e["kind"] == "voice", "place": e["place"]})
    return out


def paragraphs(rows):
    """Their sentences in paragraphs: short ones left close together share one, a long recording is cut where it breathes."""
    out = []
    for r in rows:
        parts = [p for p in r["text"].split("\n") if p.strip()]
        if r["spoken"] and len(r["text"]) > 760:
            parts, piece = [], ""
            for sentence in re.split(r"(?<=[.!?…])\s+", r["text"]):
                if piece and len(piece) + len(sentence) > 520:
                    parts.append(piece)
                    piece = sentence
                else:
                    piece = (piece + " " + sentence).strip()
            parts.append(piece)
        for i, part in enumerate(parts):
            last = out[-1] if out else None
            if not i and len(parts) == 1 and last and len(last["text"]) + len(part) < 420 and minutes(last["at"], r["at"]) < 50 and last["place"] == r["place"] and "\n" not in last["text"]:
                last["text"] += " " + part
                last["from"].append(r["id"])
            else:
                out.append({"text": part, "from": [r["id"]], "at": r["at"], "place": r["place"]})
    return out


# ---- what a model may do
def tokens(text):
    return re.findall(r"\d+(?:[.,:]\d+)*|[^\W\d_]+(?:['’][^\W\d_]+)?", text)


def _known(word, words, stems):
    return word in words or (len(word) > 4 and word[:max(4, len(word) - 3)] in stems)


def faithful(text, sources, allowed=()):
    """``""`` when ``text`` says only what ``sources`` say; otherwise, what it added or left out."""
    whole = " ".join(sources)
    given = [plain(t) for t in tokens(whole + " " + " ".join(allowed))]
    words = set(given)
    stems = {w[:n] for w in words if len(w) > 4 for n in range(4, len(w) + 1)}
    numbers = {t for t in given if t[0].isdigit()} | {NUMBERS[w] for w in words if w in NUMBERS} | {p for t in given if t[0].isdigit() for p in re.split(r"[.,:]", t)}
    mine = tokens(text)
    strange = []
    for i, t in enumerate(mine):
        p = plain(t)
        if t[0].isdigit():
            if p not in numbers and not all(x in numbers for x in re.split(r"[.,:]", p)):
                return f"number {t}"
            continue
        first = i == 0 or re.search(r"[.!?…:«\"¿¡(—-]\s*$", text[:text.find(t)] if text.count(t) == 1 else "")
        if t[0].isupper() and not first and not _known(p, words, stems):
            return f"name {t}"
        if p in STOP or len(p) < 4 or p in NUMBERS and NUMBERS[p] in numbers:
            continue
        if not _known(p, words, stems):
            strange.append(t)
    heavy = [t for t in mine if len(t) > 3 and plain(t) not in STOP and not t[0].isdigit()]
    if len(strange) > max(1, len(heavy) * .05):
        return "added " + ", ".join(strange[:6])
    if len(text) > 1.12 * len(whole) + 20:
        return "longer than what was said"
    own = {plain(t) for t in mine}
    kept_stems = {w[:n] for w in own if len(w) > 4 for n in range(4, len(w) + 1)}
    weight = [plain(t) for t in tokens(" ".join(sources)) if len(t) > 3 and plain(t) not in STOP]
    lost = [w for w in weight if not _known(w, own, kept_stems)]
    if weight and len(lost) > max(2, len(weight) * .22):
        return "left out " + ", ".join(dict.fromkeys(lost[:6]))
    return ""


RULES = {
    "es": ("Eres quien pasa a limpio un diario de viaje. Te doy lo que la persona dejó dicho o escrito durante un día, en trozos con su identificador. "
           "Devuelve el texto de la página con SUS palabras: ordena, une frases sueltas, quita repeticiones y muletillas, corrige concordancias y puntuación. "
           "No añadas nada: ni datos, ni adjetivos, ni sentimientos, ni explicaciones, ni frases de enlace que no haya dicho. No cambies sus palabras por otras más bonitas. No resumas: lo que contó, se queda. "
           "No nombres un sitio, una hora o una persona que no esté en los trozos. Primera persona y el tiempo verbal que usó. Frases cortas y concretas, párrafos de dos a seis frases, uno por momento del día. Sin títulos."),
    "en": ("You tidy up a travel diary. I give you what the person said or wrote during one day, in pieces with their identifier. "
           "Return the text of the page in THEIR words: put it in order, join loose sentences, drop repetitions and fillers, fix agreement and punctuation. "
           "Add nothing: no facts, no adjectives, no feelings, no explanations, no linking sentences they did not say. Do not swap their words for nicer ones. Do not summarise: what they told stays. "
           "Do not name a place, a time or a person that is not in the pieces. First person and the tense they used. Short, concrete sentences, paragraphs of two to six sentences, one per moment of the day. No headings."),
}
SCHEMA = {"type": "object", "properties": {"paragraphs": {"type": "array", "items": {"type": "object", "properties": {"from": {"type": "array", "items": {"type": "string"}}, "text": {"type": "string"}},
          "required": ["from", "text"], "additionalProperties": False}}}, "required": ["paragraphs"], "additionalProperties": False}


def tidy(rows, ask, lang="es", allowed=()):
    """The model's version, checked. ``ask(messages, schema)`` answers a dict or ``None``.

    Returns ``(paragraphs, report)``; ``None`` instead of paragraphs when nothing of it can be used."""
    if not rows:
        return None, {"used": False, "why": "nothing_said"}
    names = {f"n{i + 1}": r for i, r in enumerate(rows)}
    given = "\n\n".join(f"[{k}] ({r['at'][11:16]}{', ' + r['place'] if r['place'] else ''}) {r['text']}" for k, r in names.items())
    answer = ask([{"role": "system", "content": RULES["en" if lang == "en" else "es"]}, {"role": "user", "content": given}], SCHEMA)
    if not isinstance(answer, dict) or not isinstance(answer.get("paragraphs"), list):
        return None, {"used": False, "why": "no_answer"}
    out, used, refused = [], set(), []
    for p in answer["paragraphs"]:
        ids = [k.strip("[] ") for k in p.get("from") or [] if k.strip("[] ") in names]
        text = re.sub(r"\s+", " ", str(p.get("text") or "")).strip()
        if not ids or not text:
            continue
        own = [names[k] for k in ids]
        why = faithful(text, [r["text"] for r in own], allowed)
        if why or set(ids) & used:
            refused.append(why or "used twice")
            fresh = [names[k] for k in ids if k not in used]
            out += paragraphs(fresh)
        else:
            out.append({"text": text, "from": [r["id"] for r in own], "at": min(r["at"] for r in own), "place": own[0]["place"]})
        used |= set(ids)
    missing = [r for k, r in names.items() if k not in used]
    out += paragraphs(missing)                                           # nothing that was said disappears in silence
    out.sort(key=lambda p: p["at"])
    good = len([p for p in out if p["from"]]) and len(refused) < len(answer["paragraphs"])
    return (out if good else None), {"used": bool(good), "refused": refused, "added_back": len(missing)}
