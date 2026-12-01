"""Typed adapters for the PyMuPDF calls used to compose and rasterise print sheets.

PyMuPDF ships ``py.typed``, but several of the functions used here (``new_shape``,
``Rect``, ``Point``, ``show_pdf_page``, …) are unannotated, so mypy --strict rejects calling
them directly. This module is the one place they are called; everything it returns is typed.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Final

import numpy as np
import pymupdf

Rect = tuple[float, float, float, float]
RGB_CHANNELS: Final = 3


def _call(obj: object, name: str, *args: Any, **kwargs: Any) -> Any:
    fn: Any = getattr(obj, name)
    return fn(*args, **kwargs)


def new_document() -> pymupdf.Document:
    doc: pymupdf.Document = _call(pymupdf, "open")
    return doc


def new_page(doc: pymupdf.Document, width: float, height: float) -> pymupdf.Page:
    page: pymupdf.Page = _call(doc, "new_page", width=width, height=height)
    return page


def show_page(page: pymupdf.Page, rect: Rect, source: pymupdf.Document, pno: int) -> None:
    """Place page ``pno`` of ``source`` into ``rect`` of ``page`` (aspect ratio kept)."""
    _call(page, "show_pdf_page", _call(pymupdf, "Rect", *rect), source, pno)


def fill_rects(
    page: pymupdf.Page, rects: Iterable[Rect], color: tuple[float, float, float]
) -> None:
    shape: Any = _call(page, "new_shape")
    for rect in rects:
        shape.draw_rect(_call(pymupdf, "Rect", *rect))
    shape.finish(color=None, fill=color, width=0)
    shape.commit()


def insert_text(
    page: pymupdf.Page,
    x: float,
    y: float,
    text: str,
    size: float,
    color: tuple[float, float, float],
) -> None:
    _call(
        page,
        "insert_text",
        _call(pymupdf, "Point", x, y),
        text,
        fontsize=size,
        fontname="helv",
        color=color,
    )


def to_bytes(doc: pymupdf.Document) -> bytes:
    """Serialise deterministically: fixed (empty) metadata, no new /ID, compressed."""
    _call(doc, "set_metadata", {})
    data: bytes = _call(doc, "tobytes", garbage=3, deflate=True, no_new_id=True)
    return data


def rasterize(page: pymupdf.Page, dpi: int) -> np.ndarray:
    """RGB uint8 array of the page at ``dpi``."""
    pix: Any = _call(page, "get_pixmap", dpi=dpi, alpha=False)
    buf = np.frombuffer(pix.samples, dtype=np.uint8)
    return buf.reshape(pix.height, pix.width, RGB_CHANNELS).copy()
