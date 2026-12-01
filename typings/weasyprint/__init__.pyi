# Minimal type stubs for WeasyPrint 70.0, covering only what noticewise uses.
# WeasyPrint ships no type information (no py.typed); these keep mypy --strict meaningful.
from pathlib import Path
from typing import Any

from weasyprint.document import Document

__version__: str

class HTML:
    def __init__(
        self,
        guess: Any = None,
        filename: str | Path | None = None,
        url: str | None = None,
        file_obj: Any = None,
        string: str | None = None,
        encoding: str | None = None,
        base_url: str | Path | None = None,
        url_fetcher: Any = None,
        media_type: str = "print",
    ) -> None: ...
    def render(self, **options: Any) -> Document: ...
