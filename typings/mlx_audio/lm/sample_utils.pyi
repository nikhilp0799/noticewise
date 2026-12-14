# Minimal type stubs for mlx_audio.lm.sample_utils 0.6.10, covering only what noticewise uses.
from collections.abc import Callable
from typing import Any

def make_sampler(temp: float = 0.0) -> Callable[[Any], Any]: ...
