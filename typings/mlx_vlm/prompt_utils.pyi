# Minimal type stubs for mlx_vlm.prompt_utils 0.8.3, covering only what noticewise uses.
from typing import Any

def apply_chat_template(
    processor: Any,
    config: Any,
    prompt: str | dict[str, Any] | list[Any],
    add_generation_prompt: bool = True,
    return_messages: bool = False,
    num_images: int = 0,
    **kwargs: Any,
) -> str: ...
