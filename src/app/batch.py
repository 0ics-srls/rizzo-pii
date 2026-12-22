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
  quei numeri si saltano;
- la cartella di lavoro e quella dell'utente dicono chi e' il cliente e chi scrive ("Causa Rossi"):
  si coprono intere, comunque sia scritto il percorso. Il resto del percorso segue le altre regole.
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
    "STREET", "CITY", "DOCID", "CATASTO", "TARGA", "URL", TERM_LABEL,
})
MIN_SPREAD_CHARS = 4

DIR_LABEL = "DIR"
_ABSOLUTE = r"(?:[A-Za-z]:[\\/]|\\\\|/)"
# "Primary working directory: C:\Clienti\Causa Rossi": il percorso finisce a fine riga, spazi compresi, o a un
# trattino lungo che apre un commento. Una frase intera non e' un percorso: niente ":" e "`", lunghezza di Windows.
_DECLARED_DIR = re.compile(
    r"^[^\n:]{0,60}\b(?:directory|folder|cwd|cartella)\b[^\n:]{0,30}:[ \t]*(" + _ABSOLUTE
    + r"[^\n\"<>|*?:`]{1,240}?)[ \t.\\/]*(?: — .*)?$", re.IGNORECASE | re.MULTILINE)
_HOME_ROOT = r"(?:(?:[A-Za-z]:|/mnt/[a-z]|/[a-z])[\\/]+|/)(?:Users|home)[\\/]+"
_HOME_DIR = re.compile(r"(?<!\w)" + _HOME_ROOT + r"(?!Public\b)[^\\/\s\"'`<>|:*?,;()\[\]{}]+")
_HOME_OF_DECLARED = re.compile(_HOME_ROOT + r"[^\\/]+")


def _norm(value):
    return re.sub(r"\s+", " ", value.strip()).casefold()


def _pattern(values):
    """Un'espressione sola per tutti i valori, il piu' lungo per primo, a confini di parola."""
    parts = [r"\s+".join(re.escape(w) for w in v.split()) for v in sorted(values, key=len, reverse=True)]
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + r")(?!\w)", re.IGNORECASE)


def _dir_parts(path):
    """Un percorso in pezzi, gli stessi per C:\a, C:/a, /c/a e /mnt/c/a."""
    drive = re.match(r"([A-Za-z]):|/mnt/([A-Za-z])(?=/)|/([A-Za-z])(?=/)", path)
    letter = next(g for g in drive.groups() if g).casefold() if drive else ""
    names = re.split(r"[\\/]+", path[drive.end():] if drive else path)
    return (letter, *(n.casefold() for n in names if n))


def _find_dirs(texts):
    """Le cartelle dichiarate, la cartella utente che le contiene e ogni altra cartella utente."""
    found = set()
    for text in texts:
        for m in _DECLARED_DIR.finditer(text):
            home = _HOME_OF_DECLARED.match(m.group(1))
            found.update(_dir_parts(v) for v in (m.group(1), home and home.group()) if v)
        found.update(_dir_parts(m.group()) for m in _HOME_DIR.finditer(text))
    return {d for d in found if len(d) > 1}


def _dir_pattern(dirs):
    parts = []
    for letter, *names in sorted(dirs, key=lambda d: len("/".join(d)), reverse=True):
        root = f"(?:{letter}:|/mnt/{letter}|/{letter})" if letter else ""
        parts.append(root + "".join(r"[\\/]+" + re.escape(n) for n in names))
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + r")(?!\w)", re.IGNORECASE)


def _cover_dirs(text, spans, pattern):
    """La cartella vince su quello che il modello ha visto dentro il percorso; quello che sporge resta coperto."""
    dirs = [(*m.span(), DIR_LABEL) for m in pattern.finditer(text)]
    kept = []
    for s, e, lab in spans:
        pieces = [(s, e)]
        for a, b, _ in dirs:
            pieces = [p for x, y in pieces for p in ((x, min(y, a)), (max(x, b), y)) if p[0] < p[1]]
        kept += [(x, y, lab) for x, y in pieces if text[x:y].strip()]
    return kept + dirs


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
        # "Rossi S.r.l." e "Rossi S.r.l" sono la stessa azienda
        subject = (label, _dir_parts(value) if label == DIR_LABEL else _norm(value).rstrip(" .,;:"))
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


def _cover(spans, start, end, label):
    """Copre un valore noto. Quello che il modello ne ha visto solo in parte ("Zambelli" di "Fulgenzio Zambelli") cede
    al valore intero; con una posizione che sporge fuori si copre solo cio' che resta scoperto."""
    spans[:] = [(s, e, lab) for s, e, lab in spans if lab == DIR_LABEL or not (start <= s and e <= end)]
    pieces = [(start, end)]
    for s, e, _ in spans:
        pieces = [p for x, y in pieces for p in ((x, min(y, s)), (max(x, e), y)) if p[0] < p[1]]
    spans.extend((x, y, label) for x, y in pieces)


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

    dirs = _find_dirs(texts)
    if dirs:
        dir_pattern = _dir_pattern(dirs)
        found = [_cover_dirs(text, spans, dir_pattern) for text, spans in zip(texts, found)]

    wanted = {_norm(t): (TERM_LABEL, t.strip()) for t in terms if t.strip()}
    for text, spans in zip(texts, found):
        for s, e, lab in spans:
            if lab in SPREAD_LABELS and len(_norm(text[s:e])) >= MIN_SPREAD_CHARS:
                wanted.setdefault(_norm(text[s:e]), (lab, text[s:e]))
    if wanted:
        pattern = _pattern([v for _, v in wanted.values()])
        for text, spans in zip(texts, found):
            for m in pattern.finditer(text):
                _cover(spans, *m.span(), wanted[_norm(m.group())][0])

    reserved = {m.group() for text in texts for m in PLACEHOLDER_RE.finditer(text)}
    numbering, out = _Numbering(reserved), []
    for text, spans in zip(texts, found):
        parts, pos = [], 0
        for s, e, lab in sorted(spans):
            value = text[s:e]
            known = None if lab == DIR_LABEL else wanted.get(_norm(value))
            parts += [text[pos:s], numbering.placeholder(known[0] if known else lab, value)]
            pos = e
        out.append("".join(parts) + text[pos:])
    return out, numbering.mapping


def restore(text, mapping):
    return PLACEHOLDER_RE.sub(lambda m: mapping.get(m.group(), m.group()), text)
