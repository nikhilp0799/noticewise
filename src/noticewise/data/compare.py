"""Compare two ``ground_truth.jsonl`` files: everything exactly, box coordinates within a
tolerance.

On the same machine generation is byte-identical. Across machines (macOS vs the Ubuntu CI
runner) the system's Pango/HarfBuzz/FreeType can shift glyphs by fractions of a point even
with identical fonts, so boxes are compared within a tolerance (0.5 pt by default, from
``configs/data.yaml``) and every other value must match exactly.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

BOX_COORDS: Final = frozenset({"x0", "y0", "x1", "y1"})
MAX_REPORTED: Final = 20


@dataclass
class Comparison:
    differences: list[str] = field(default_factory=list)
    max_box_delta_pt: float = 0.0
    boxes_compared: int = 0

    @property
    def ok(self) -> bool:
        return not self.differences


def compare_ground_truth(expected: Path, actual: Path, tolerance_pt: float) -> Comparison:
    result = Comparison()
    left = expected.read_text(encoding="utf-8").splitlines()
    right = actual.read_text(encoding="utf-8").splitlines()
    if len(left) != len(right):
        result.differences.append(f"line count differs: {len(left)} vs {len(right)}")
    for number, (a, b) in enumerate(zip(left, right, strict=False), start=1):
        _compare(json.loads(a), json.loads(b), f"line {number}", tolerance_pt, result)
    del result.differences[MAX_REPORTED:]
    return result


def _compare(a: Any, b: Any, path: str, tolerance: float, result: Comparison) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            result.differences.append(f"{path}: keys differ {sorted(a)} vs {sorted(b)}")
            return
        is_box = a.keys() >= BOX_COORDS
        for key in a:
            if is_box and key in BOX_COORDS:
                delta = abs(float(a[key]) - float(b[key]))
                result.max_box_delta_pt = max(result.max_box_delta_pt, delta)
                if delta > tolerance:
                    result.differences.append(
                        f"{path}.{key}: {a[key]} vs {b[key]} (|Δ| {delta:.2f} pt > {tolerance} pt)"
                    )
            else:
                _compare(a[key], b[key], f"{path}.{key}", tolerance, result)
        if is_box:
            result.boxes_compared += 1
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            result.differences.append(f"{path}: length {len(a)} vs {len(b)}")
            return
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            _compare(x, y, f"{path}[{i}]", tolerance, result)
    elif a != b:
        result.differences.append(f"{path}: {a!r} vs {b!r}")
