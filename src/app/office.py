# -*- coding: utf-8 -*-
"""Testo di Word, Excel e PowerPoint, in Markdown, con MarkItDown (MIT). Tutto in locale."""
import io
import os
import re

EXTENSIONS = (".docx", ".xlsx", ".pptx")
# MarkItDown non legge tutto: chi riceve il testo deve saperlo, invece di credere il documento completo.
NOTE = "[Documento convertito in testo: immagini, intestazioni, pie' di pagina e commenti non sono inclusi.]"

# Un agente senza lettore apre il file e stampa l'XML. Word spezza le parole fra piu' pezzi ("Fulg" + "enzio Zam" + "belli"):
# un paragrafo alla volta (w:p, a:p) o una stringa di Excel (si), a:t e' PowerPoint, t senza prefisso Excel.
_PARAGRAPH_END = re.compile(r"(</(?:w:p|a:p|si|is)>)")
_RUN_TEXT = {tag: re.compile(rf"(<{tag}(?: [^<>]*)?>)([^<]*)(</{tag}>)") for tag in ("w:t", "w:delText", "a:t", "t")}
_GAP = re.compile(r"<(?:w:tab|w:br|w:cr|a:br)\b")


def is_office(name):
    return os.path.splitext((name or "").lower())[1] in EXTENSIONS



def _join_paragraph(part, node):
    found = list(node.finditer(part))
    if len(found) < 2:
        return part
    words = [found[0].group(2)]
    for before, m in zip(found, found[1:]):
        words += [" " if _GAP.search(part, before.end(), m.start()) else "", m.group(2)]
    out, pos = [], 0
    for i, m in enumerate(found):
        out += [part[pos:m.start(2)], "".join(words) if i == 0 else ""]
        pos = m.end(2)
    return "".join(out) + part[pos:]


def join_runs(text):
    """L'XML di Office con tutto il testo di un paragrafo nel suo primo pezzo: solo cosi' un nome spezzato si riconosce."""
    for tag, node in _RUN_TEXT.items():
        if f"</{tag}>" in text:
            text = "".join(_join_paragraph(part, node) for part in _PARAGRAPH_END.split(text))
    return text


def to_text(name, data):
    from markitdown import MarkItDown

    ext = os.path.splitext(name.lower())[1]
    text = MarkItDown(enable_plugins=False).convert_stream(io.BytesIO(data), file_extension=ext).text_content.strip()
    return f"{NOTE}\n\n{text}" if text else ""
