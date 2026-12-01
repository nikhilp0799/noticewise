"""Cross-machine comparison of ground truth, and the committed golden file."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from noticewise.data.compare import compare_ground_truth
from noticewise.data.config import DataConfig
from noticewise.data.generate import GROUND_TRUTH_FILE, generate_run

GOLDEN = Path(__file__).parent / "golden" / "ground_truth_s0_n5.jsonl"
GOLDEN_SEED, GOLDEN_N = 0, 5


def _write(path: Path, records: list[dict[str, Any]]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


def _record(x0: float, text: str = "a") -> dict[str, Any]:
    return {"text": text, "boxes": [{"page": 0, "x0": x0, "y0": 1.0, "x1": x0 + 5, "y1": 2.0}]}


def test_identical_and_within_tolerance(tmp_path: Path) -> None:
    a = _write(tmp_path / "a.jsonl", [_record(10.0)])
    b = _write(tmp_path / "b.jsonl", [_record(10.3)])
    result = compare_ground_truth(a, b, tolerance_pt=0.5)
    assert result.ok
    assert result.boxes_compared == 1
    assert abs(result.max_box_delta_pt - 0.3) < 1e-9


def test_box_beyond_tolerance_and_value_changes_are_reported(tmp_path: Path) -> None:
    a = _write(tmp_path / "a.jsonl", [_record(10.0), _record(1.0)])
    b = _write(tmp_path / "b.jsonl", [_record(11.0), _record(1.0, text="b")])
    result = compare_ground_truth(a, b, tolerance_pt=0.5)
    assert not result.ok
    assert any("x0" in d and "> 0.5 pt" in d for d in result.differences)
    assert any("'a' vs 'b'" in d for d in result.differences)


def test_structure_differences(tmp_path: Path) -> None:
    a = _write(tmp_path / "a.jsonl", [{"k": [1, 2]}, {"x": 1}])
    b = _write(tmp_path / "b.jsonl", [{"k": [1]}])
    result = compare_ground_truth(a, b, tolerance_pt=0.5)
    assert any("line count" in d for d in result.differences)
    assert any("length 2 vs 1" in d for d in result.differences)
    c = _write(tmp_path / "c.jsonl", [{"k": [1, 2]}, {"y": 1}])
    assert any("keys differ" in d for d in compare_ground_truth(a, c, 0.5).differences)


def test_matches_committed_golden_within_tolerance(data_cfg: DataConfig, tmp_path: Path) -> None:
    """The golden file was generated on macOS. On the same machine the match is exact; on
    other machines (CI on Ubuntu) boxes may move by fractions of a point, within tolerance."""
    run = generate_run(data_cfg, n=GOLDEN_N, seed=GOLDEN_SEED, out=tmp_path / "run")
    result = compare_ground_truth(
        GOLDEN, run.out / GROUND_TRUTH_FILE, data_cfg.render.cross_machine_box_tolerance_pt
    )
    assert result.ok, "\n".join(result.differences)
    assert result.boxes_compared > 100
    print(f"golden: {result.boxes_compared} boxes, max |delta| {result.max_box_delta_pt:.3f} pt")  # noqa: T201
