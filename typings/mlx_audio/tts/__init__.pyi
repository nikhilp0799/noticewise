# Minimal type stubs for mlx_audio.tts 0.6.10, covering only what noticewise uses.
from pathlib import Path
from typing import Any

def load(
    model_path: str | Path, lazy: bool = False, strict: bool = False, **kwargs: Any
) -> Any: ...
