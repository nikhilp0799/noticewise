"""Fiducials printed in the margins: ArUco markers (geometry) and QR codes (identity).

Everything is drawn as vector squares from the exact bit matrices, so the printed geometry
is known to the point. Marker corners are listed in ArUco order (top-left, top-right,
bottom-right, bottom-left of the upright marker), which is the order the detector returns.

QR payload: ``NW1:<PRINTSET ID>:<NOTICE ID>:<page>/<pages>:<CHECK>``, upper case, e.g.
``NW1:3FA9C210:S0-000007:1/2:8C41E0``. Every character is in the QR alphanumeric set, so
the payload fits QR version 2 (25 modules): larger modules in the same printed size, which
matters for blurred phone photos. ``page`` is 0-based. ``CHECK`` is the first 6 hex
characters of SHA-256 of everything before it. No personal fields are ever encoded.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Final

import cv2
import numpy as np
import pymupdf
import segno

from noticewise.data import pdfops
from noticewise.data.photos.config import (
    POINTS_PER_IN,
    FooterSpec,
    MarkerSpec,
    PrintsetSettings,
    QrSlot,
)

PAYLOAD_VERSION: Final = "NW1"
CHECK_HEX: Final = 6
QR_VERSION: Final = 2
QR_ERROR: Final = "m"
QR_QUIET_MODULES: Final = 2
MARKER_BORDER_BITS: Final = 1
BLACK: Final = (0.0, 0.0, 0.0)
FOOTER_GREY: Final = (0.35, 0.35, 0.35)
_DICTIONARIES: Final = {"DICT_4X4_50": cv2.aruco.DICT_4X4_50}
_PAYLOAD_RE: Final = re.compile(
    r"^NW1:(?P<printset>[0-9A-F]{8}):(?P<notice>S\d+-\d{6}):(?P<page>\d+)/(?P<pages>\d+):"
    r"(?P<check>[0-9A-F]{6})$"
)

Point = tuple[float, float]
Quad = tuple[Point, Point, Point, Point]


class PayloadError(ValueError):
    """A QR payload is malformed or its checksum does not match."""


@dataclass(frozen=True)
class Payload:
    printset_id: str
    notice_id: str
    page: int
    pages: int

    def encode(self) -> str:
        notice = self.notice_id.upper()
        body = f"{PAYLOAD_VERSION}:{self.printset_id.upper()}:{notice}:{self.page}/{self.pages}"
        return f"{body}:{_check(body)}"


def _check(body: str) -> str:
    return hashlib.sha256(body.encode("ascii")).hexdigest()[:CHECK_HEX].upper()


def decode_payload(text: str) -> Payload:
    """Parse and verify a payload. Raises :class:`PayloadError` with the reason."""
    match = _PAYLOAD_RE.match(text)
    if match is None:
        raise PayloadError(f"QR payload not recognised: {text[:60]!r}")
    body = text.rsplit(":", 1)[0]
    if _check(body) != match["check"]:
        raise PayloadError("QR checksum mismatch")
    page, pages = int(match["page"]), int(match["pages"])
    if not 0 <= page < pages:
        raise PayloadError(f"QR page {page} is out of range for {pages} page(s)")
    return Payload(match["printset"].lower(), match["notice"].lower(), page, pages)


# ------------------------------------------------------------------------- bit matrices


def dictionary(name: str) -> cv2.aruco.Dictionary:
    return cv2.aruco.getPredefinedDictionary(_DICTIONARIES[name])


def marker_bits(dictionary_name: str, marker_id: int) -> np.ndarray:
    """Marker cells including the black border, True = black, shape (n, n)."""
    d = dictionary(dictionary_name)
    cells = d.markerSize + 2 * MARKER_BORDER_BITS
    img = cv2.aruco.generateImageMarker(d, marker_id, cells, borderBits=MARKER_BORDER_BITS)
    return np.asarray(img < 128)


def qr_bits(payload: str) -> np.ndarray:
    """QR modules including the quiet zone, True = black."""
    code = segno.make(payload, version=QR_VERSION, error=QR_ERROR, micro=False, boost_error=False)
    rows = [list(row) for row in code.matrix_iter(scale=1, border=QR_QUIET_MODULES)]
    return np.asarray(rows, dtype=bool)


# ------------------------------------------------------------------------- geometry (pt)


def _square_pt(cx_in: float, cy_in: float, size_in: float) -> tuple[float, float, float, float]:
    half = size_in / 2
    return (
        (cx_in - half) * POINTS_PER_IN,
        (cy_in - half) * POINTS_PER_IN,
        (cx_in + half) * POINTS_PER_IN,
        (cy_in + half) * POINTS_PER_IN,
    )


def rect_quad(rect: tuple[float, float, float, float]) -> Quad:
    x0, y0, x1, y1 = rect
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def marker_quad_pt(settings: PrintsetSettings, marker: MarkerSpec) -> Quad:
    """Outer corners of the marker (border included) in ArUco order, points."""
    return rect_quad(_square_pt(marker.x, marker.y, settings.marker_size_in))


def qr_rect_pt(settings: PrintsetSettings, slot: QrSlot) -> tuple[float, float, float, float]:
    """The QR square including its quiet zone, points."""
    return _square_pt(slot.x, slot.y, settings.qr_size_in)


def footer_rect_pt(footer: FooterSpec) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = footer.rect
    return (x0 * POINTS_PER_IN, y0 * POINTS_PER_IN, x1 * POINTS_PER_IN, y1 * POINTS_PER_IN)


# ------------------------------------------------------------------------- drawing


def _cell_rects(
    rect: tuple[float, float, float, float], bits: np.ndarray
) -> list[tuple[float, float, float, float]]:
    """Black cells of a bit matrix laid out in ``rect``, horizontal runs merged."""
    x0, y0, x1, y1 = rect
    rows, cols = bits.shape
    cw, ch = (x1 - x0) / cols, (y1 - y0) / rows
    out: list[tuple[float, float, float, float]] = []
    for r in range(rows):
        c = 0
        while c < cols:
            if bits[r, c]:
                start = c
                while c < cols and bits[r, c]:
                    c += 1
                out.append((x0 + start * cw, y0 + r * ch, x0 + c * cw, y0 + (r + 1) * ch))
            else:
                c += 1
    return out


def draw_fiducials(
    page: pymupdf.Page,
    settings: PrintsetSettings,
    payloads: dict[str, str],
    footer_text: str,
) -> None:
    """Draw every marker, the QR codes (one payload per slot) and the footer onto ``page``."""
    rects: list[tuple[float, float, float, float]] = []
    for marker in settings.markers:
        square = _square_pt(marker.x, marker.y, settings.marker_size_in)
        rects += _cell_rects(square, marker_bits(settings.dictionary, marker.id))
    for slot in settings.qr_slots:
        rects += _cell_rects(qr_rect_pt(settings, slot), qr_bits(payloads[slot.slot]))
    pdfops.fill_rects(page, rects, BLACK)
    x0, _, _, y1 = footer_rect_pt(settings.footer)
    pdfops.insert_text(page, x0, y1 - 2, footer_text, settings.footer.font_size_pt, FOOTER_GREY)
