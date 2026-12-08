# Minimal type stubs for mlx-lm 0.32.2, covering only what noticewise uses. Installed on
# Apple silicon only (the models extra); Linux CI type-checks against these stubs.
from collections.abc import Callable, Iterator, Sequence
from typing import Any

def load(path_or_hf_repo: str, *, revision: str | None = None) -> tuple[Any, Any]: ...
def stream_generate(
    model: Any,
    tokenizer: Any,
    prompt: str,
    *,
    max_tokens: int = ...,
    sampler: Callable[[Any], Any] | None = None,
    logits_processors: Sequence[Callable[[Any, Any], Any]] | None = None,
) -> Iterator[Any]: ...
