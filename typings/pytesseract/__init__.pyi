# Minimal type stubs for pytesseract 0.3.13, covering only what noticewise uses.
# pytesseract ships no type information (no py.typed).
from typing import Any

class TesseractNotFoundError(OSError): ...
class TesseractError(RuntimeError): ...

class Output:
    BYTES: str
    DATAFRAME: str
    DICT: str
    STRING: str

def image_to_string(
    image: Any, lang: str | None = None, config: str = "", **kwargs: Any
) -> str: ...
def image_to_data(
    image: Any,
    lang: str | None = None,
    config: str = "",
    nice: int = 0,
    output_type: str = ...,
    timeout: int = 0,
    pandas_config: dict[str, Any] | None = None,
) -> Any: ...
def image_to_osd(
    image: Any, lang: str = "osd", config: str = "", nice: int = 0, output_type: str = ...
) -> str: ...
def get_tesseract_version() -> Any: ...
