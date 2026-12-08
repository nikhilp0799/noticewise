# Minimal type stubs for mlx-vlm 0.8.3, covering only what noticewise uses. Installed on
# Apple silicon only (the models extra); Linux CI type-checks against these stubs.
from typing import Any

def load(path_or_hf_repo: str, *, revision: str | None = None) -> tuple[Any, Any]: ...
