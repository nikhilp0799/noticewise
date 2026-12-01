# Minimal type stubs for pytesseract 0.3.13, covering only what noticewise uses.
# pytesseract ships no type information (no py.typed).
from typing import Any

class TesseractNotFoundError(OSError): ...

def image_to_string(
    image: Any, lang: str | None = None, config: str = "", **kwargs: Any
) -> str: ...
def get_tesseract_version() -> Any: ...
