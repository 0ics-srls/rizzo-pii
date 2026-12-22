# -*- coding: utf-8 -*-
"""Testo di Word, Excel e PowerPoint, in Markdown, con MarkItDown (MIT). Tutto in locale."""
import io
import os

EXTENSIONS = (".docx", ".xlsx", ".pptx")
# MarkItDown non legge tutto: chi riceve il testo deve saperlo, invece di credere il documento completo.
NOTE = "[Documento convertito in testo: immagini, intestazioni, pie' di pagina e commenti non sono inclusi.]"


def is_office(name):
    return os.path.splitext((name or "").lower())[1] in EXTENSIONS


def to_text(name, data):
    from markitdown import MarkItDown

    ext = os.path.splitext(name.lower())[1]
    text = MarkItDown(enable_plugins=False).convert_stream(io.BytesIO(data), file_extension=ext).text_content.strip()
    return f"{NOTE}\n\n{text}" if text else ""
