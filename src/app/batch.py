# -*- coding: utf-8 -*-
"""Anonimizzazione di piu' testi e file come UN SOLO documento logico.

Chi sta in mezzo fra un client e un LLM (un gateway) manda una conversazione, non un testo:
prompt di sistema, messaggi, risultati degli strumenti, allegati. Analizzandoli uno per volta
ogni testo riparte da [FULLNAME_1] e due persone diverse finiscono sotto lo stesso segnaposto.
Qui la numerazione e' una per tutta la richiesta.

Le regole:
- stesso valore -> stesso segnaposto, in qualunque elemento;
- lo stesso valore scritto diversamente ("VERONA", "Verona") e' lo stesso soggetto ma va
  ripristinato com'era: [CITY_1] e [CITY_1#2];
- un valore trovato in un elemento viene coperto anche dove il modello non l'ha visto;
- un testo che contiene gia' qualcosa a forma di segnaposto non puo' confondersi con i nostri:
  quei numeri si saltano.
"""
import re
from collections import OrderedDict
from hashlib import sha256
from threading import Lock

PLACEHOLDER_RE = re.compile(r"\[[A-Z][A-Z_]*_\d+(?:#\d+)?\]")
TERM_LABEL = "TERM"
# I tag il cui valore identifica qualcuno anche fuori contesto. Un'eta', un'ora o un numero
# civico ("12") no: cercarli ovunque coprirebbe mezzo documento.
SPREAD_LABELS = frozenset({
    "FULLNAME", "ORG", "EMAIL", "TELEPHONENUM", "CF", "PIVA", "IBAN", "ID_DOC", "CREDITCARDNUMBER",
    "STREET", "DOCID", "CATASTO", "TARGA", "URL", TERM_LABEL,
})
MIN_SPREAD_CHARS = 4


def _norm(value):
    return re.sub(r"\s+", " ", value.strip()).casefold()


def _pattern(values):
    """Un'espressione sola per tutti i valori, il piu' lungo per primo, a confini di parola."""
    parts = [r"\s+".join(re.escape(w) for w in v.split()) for v in sorted(values, key=len, reverse=True)]
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + r")(?!\w)", re.IGNORECASE)


class SpanCache:
    """Le posizioni trovate in un testo, per impronta: una chat rimanda ogni volta tutta la storia,
    allegati compresi. Tiene solo posizioni ed etichette, mai il testo o i valori."""

    def __init__(self, max_entries=4096):
        self._data, self._max, self._lock = OrderedDict(), max_entries, Lock()

    def get_or(self, text, compute):
        key = sha256(text.encode("utf-8", "surrogatepass")).digest()
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
                return self._data[key]
        spans = tuple(compute(text))
        with self._lock:
            self._data[key] = spans
            while len(self._data) > self._max:
                self._data.popitem(last=False)
        return spans


class _Numbering:
    def __init__(self, reserved):
        self._reserved, self._counters, self._subjects, self._variants, self.mapping = reserved, {}, {}, {}, {}

    def placeholder(self, label, value):
        subject = (label, _norm(value))
        if subject not in self._subjects:
            n = self._counters.get(label, 0) + 1
            while f"[{label}_{n}]" in self._reserved:
                n += 1
            self._counters[label] = n
            self._subjects[subject] = f"{label}_{n}"
            self._variants[subject] = {}
        name, variants = self._subjects[subject], self._variants[subject]
        if value not in variants:
            variants[value] = f"[{name}]" if not variants else f"[{name}#{len(variants) + 1}]"
            self.mapping[variants[value]] = value
        return variants[value]


def _free(spans, start, end):
    return all(end <= s or start >= e for s, e, _ in spans)


def anonymize_batch(texts, detect, terms=(), allowed=()):
    """(testi anonimizzati, {segnaposto: valore}). detect(testo) -> [(inizio, fine, etichetta)].

    terms: parole da coprire sempre; allowed: valori che non sono dati di nessuno (il nome del
    modello, dell'applicazione) e restano in chiaro."""
    keep = {_norm(a) for a in allowed if a.strip()}
    found = []
    for text in texts:
        inside = [m.span() for m in PLACEHOLDER_RE.finditer(text)]
        found.append([(s, e, lab) for s, e, lab in detect(text)
                      if _norm(text[s:e]) not in keep and not any(s < b and e > a for a, b in inside)])

    wanted = {_norm(t): (TERM_LABEL, t.strip()) for t in terms if t.strip()}
    for text, spans in zip(texts, found):
        for s, e, lab in spans:
            if lab in SPREAD_LABELS and len(_norm(text[s:e])) >= MIN_SPREAD_CHARS:
                wanted.setdefault(_norm(text[s:e]), (lab, text[s:e]))
    if wanted:
        pattern = _pattern([v for _, v in wanted.values()])
        for text, spans in zip(texts, found):
            for m in pattern.finditer(text):
                if _free(spans, *m.span()):
                    spans.append((*m.span(), wanted[_norm(m.group())][0]))

    reserved = {m.group() for text in texts for m in PLACEHOLDER_RE.finditer(text)}
    numbering, out = _Numbering(reserved), []
    for text, spans in zip(texts, found):
        parts, pos = [], 0
        for s, e, lab in sorted(spans):
            value = text[s:e]
            known = wanted.get(_norm(value))
            parts += [text[pos:s], numbering.placeholder(known[0] if known else lab, value)]
            pos = e
        out.append("".join(parts) + text[pos:])
    return out, numbering.mapping


def restore(text, mapping):
    return PLACEHOLDER_RE.sub(lambda m: mapping.get(m.group(), m.group()), text)
