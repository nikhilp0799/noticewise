# Minimal type stubs for mlx_lm.sample_utils 0.32.2, covering only what noticewise uses.
from collections.abc import Callable
from typing import Any

def make_sampler(temp: float = 0.0) -> Callable[[Any], Any]: ...
