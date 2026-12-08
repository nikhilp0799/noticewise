"""The exact page text from the PDF, shaped like OCR lines (plan change C3).

The "oracle text" reference row gives pipeline A's text model this text instead of
Tesseract's, so its failures cannot come from reading. It runs on clean pages only, where
the PDF text is exactly what the image shows; boxes are the PDF word boxes in the clean
render's pixels.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final

from noticewise.data.locate import open_pdf
from noticewise.vision.ocr import Line, Word

POINTS_PER_IN: Final = 72.0


def pdf_lines(pdf: Path, page: int, dpi: int) -> list[Line]:
    """Words of one PDF page grouped into lines (PyMuPDF's block and line order)."""
    scale = dpi / POINTS_PER_IN
    grouped: dict[tuple[int, int], list[Word]] = {}
    with open_pdf(pdf.read_bytes()) as doc:
        # Page.get_text is unannotated (see noticewise.data.locate.page_rawdict).
        get_text: Any = getattr(doc[page], "get_text")  # noqa: B009
        for x0, y0, x1, y1, text, block, line, _ in get_text("words", sort=True):
            if not str(text).strip():
                continue
            box = (
                round(x0 * scale, 2),
                round(y0 * scale, 2),
                round(x1 * scale, 2),
                round(y1 * scale, 2),
            )
            grouped.setdefault((int(block), int(line)), []).append(Word(str(text), box, 100.0))
    return [Line(n, tuple(words)) for n, words in enumerate(grouped.values())]
