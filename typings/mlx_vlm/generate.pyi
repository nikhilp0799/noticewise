# Minimal type stubs for mlx_vlm.generate 0.8.3, covering only what noticewise uses.
from collections.abc import Callable, Iterator, Sequence
from typing import Any

def stream_generate(
    model: Any,
    processor: Any,
    prompt: str,
    image: str | list[str] | None = None,
    *,
    max_tokens: int = ...,
    temperature: float | None = None,
    logits_processors: Sequence[Callable[[Any, Any], Any]] | None = None,
    **kwargs: Any,
) -> Iterator[Any]: ...
