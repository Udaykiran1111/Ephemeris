"""Safe text for ReportLab PDFs.

ReportLab's Paragraph parses a markup language: `<img src=...>` reads a local file or URL at render time,
`<a href>` / `<link>` add links, `<onDraw>` calls a canvas callback by name, and unbalanced tags raise. User
text (case notes, titles, uploaded trajectory names, catalogue names) must therefore never reach it raw.

  esc(value)        escape a value for use inside Paragraph markup (& < > become entities)
  SafeParagraph     drop-in Paragraph: removes resource/link/callback tags from any text, and if what remains
                    still does not parse, renders the whole text escaped instead of failing the report.

Every PDF module imports `SafeParagraph as Paragraph`; tests/test_pdf_text.py enforces that.
"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape

from reportlab.platypus import Paragraph as _Paragraph

# Tags that fetch a resource, link out, or run a callback. Formatting tags (<b>, <i>, <br/>, <font size>) stay.
_BLOCKED = re.compile(r"<\s*/?\s*(img|a|link|ondraw|index|seq|seqdefault|seqreset|seqchain|seqformat|span)\b[^>]*>",
                      re.IGNORECASE)
_ANY_TAG = re.compile(r"<[^>]*>")


def esc(value: object) -> str:
    return escape("" if value is None else str(value))


def sanitize(text: object) -> str:
    return _BLOCKED.sub("", "" if text is None else str(text))


class SafeParagraph(_Paragraph):
    def __init__(self, text, style=None, *args, **kwargs):
        clean = sanitize(text)
        try:
            super().__init__(clean, style, *args, **kwargs)
        except ValueError:                                   # unbalanced / invalid markup: show it as text
            super().__init__(esc(_ANY_TAG.sub("", clean)), style, *args, **kwargs)
