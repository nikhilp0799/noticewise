# Minimal type stubs for WeasyPrint 70.0 (see __init__.pyi).
from typing import Any

class Page:
    # Anchor name -> (x0, y0, x1, y1) in CSS px from the page's top-left corner.
    # (WeasyPrint 70.0 returns the element's box, not the (x, y) point its docs describe.)
    anchors: dict[str, tuple[float, float, float, float]]
    width: float
    height: float

class Document:
    pages: list[Page]
    def write_pdf(
        self, target: None = None, zoom: float = 1, finisher: Any = None, **options: Any
    ) -> bytes: ...
