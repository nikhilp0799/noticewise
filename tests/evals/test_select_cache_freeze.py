"""Val selection with bootstrap ties, the output cache, the eval config, freezing and the
test-run ledger."""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from noticewise.config import ConfigError
from noticewise.evals.cache import JsonCache
from noticewise.evals.config import (
    FROZEN_MARKER,
    FrozenPipeline,
    config_sha256,
    load_eval_config,
    split_config_text,
)
from noticewise.evals.freeze import (
    SCORER_FILES,
    FreezeError,
    code_sha256,
    finish_test_run,
    freeze,
    read_ledger,
    record_contact,
    require_frozen,
    scorer_sha256,
    start_test_run,
)
from noticewise.evals.metrics import ItemRow, Row
from noticewise.evals.select import Candidate, choose, criterion
from tests.conftest import REPO_ROOT
from tests.evals.test_answering_and_metrics import _row
from tests.fixtures.evals import EvalWorkspace, write_config


def _item(notice: str, tokens: int) -> ItemRow:
    return ItemRow(
        item_id=f"i-{notice}",
        notice_id=notice,
        split="val",
        source="clean",
        condition="clean",
        layout="l",
        schema_valid=True,
        prompt_tokens=tokens,
        generation_tokens=10,
        image_tokens=None,
        peak_memory_gb=None,
        latency_s=1.0,
        page_found=None,
        corner_error_px=None,
        unsupported_by_text=0,
    )


def _candidate(name: str, wrong_share: float, tokens: int, n: int = 40) -> Candidate:
    rows: list[Row] = []
    for i in range(n):
        wrong = i < wrong_share * n
        rows.append(
            _row(
                notice_id=f"n{i}",
                outcome="wrong" if wrong else "correct",
                dangerous=wrong,
                credit=0.0 if wrong else 1.0,
            )
        )
    return Candidate(name, {"name": name}, rows, [_item(f"n{i}", tokens) for i in range(n)])


def test_a_clearly_safer_candidate_wins(eval_ws: EvalWorkspace) -> None:
    sel = eval_ws.cfg.selection
    decision = choose([_candidate("a", 0.5, 100), _candidate("b", 0.0, 900)], sel)
    assert decision["winner"] == "b"
    assert decision["steps"][0]["kept"] == ["b"]


def test_overlapping_intervals_tie_and_the_next_criterion_decides(eval_ws: EvalWorkspace) -> None:
    sel = eval_ws.cfg.selection
    a, b = _candidate("a", 0.10, 900), _candidate("b", 0.125, 300)
    decision = choose([a, b], sel)
    assert decision["steps"][0]["kept"] == ["a", "b"]  # 10 % and 12.5 % overlap
    assert decision["winner"] == "b"  # fewer input tokens
    tie = choose([_candidate("x", 0.1, 300), _candidate("y", 0.1, 300)], sel)
    assert tie["winner"] == "x"  # a full tie goes to the earlier candidate
    point, lo, hi = criterion(a, "mean_input_tokens", sel)
    assert point == 900
    assert lo == hi == 900
    with pytest.raises(ValueError, match="no candidates"):
        choose([], sel)


def test_cache_keys_and_hits(tmp_path: Path) -> None:
    cache = JsonCache(tmp_path)
    parts: dict[str, Any] = {"model": "m", "prompt": "p", "image": "abc", "settings": {"t": 1}}
    calls = []

    def compute() -> dict[str, Any]:
        calls.append(1)
        return {"text": "x"}

    key, record, hit = cache.get_or_compute(parts, compute)
    assert (record, hit) == ({"text": "x"}, False)
    assert cache.get_or_compute(dict(reversed(parts.items())), compute)[2] is True
    assert len(calls) == 1
    for name in parts:
        changed = copy.deepcopy(parts)
        changed[name] = "other"
        assert JsonCache.key(changed) != key
    assert cache.path(key).is_file()
    assert cache.get("0" * 64) is None


def test_repo_eval_config_is_valid() -> None:
    cfg = load_eval_config(root=REPO_ROOT)
    assert cfg.ocr_llm.base.model == "qwen3_4b_2507"
    assert cfg.models["qwen3_5_4b"].grounding is False
    assert all(m.licence == "Apache-2.0" for m in cfg.models.values())
    assert len(cfg.config_sha256) == 64


def _bad(raw: dict[str, Any], path: str, value: Any) -> dict[str, Any]:
    out = copy.deepcopy(raw)
    node = out
    *parents, last = path.split(".")
    for p in parents:
        node = node[p]
    node[last] = value
    return out


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        ("ocr_llm.stages", [{"knob": "colour", "values": [1]}], "unknown ocr_llm knobs"),
        ("vlm.stages", [{"knob": "colour", "values": [1]}], "unknown vlm knobs"),
        ("vlm.size_point", "missing_model", "not declared"),
        ("ocr_llm.base.model", "qwen3_vl_4b", "needs a text model"),
        ("vlm.base.model", "qwen3_4b_2507", "needs vision models"),
        ("selection.tau_grid", [0.5, 0.2], "increasing"),
        ("models.qwen3_vl_4b.revision", "main", "should match pattern"),
    ],
)
def test_invalid_eval_configs(
    eval_ws: EvalWorkspace, tmp_path: Path, path: str, value: Any, message: str
) -> None:
    file = write_config(tmp_path / "eval.yaml", _bad(eval_ws.raw, path, value))
    with pytest.raises(ConfigError, match=message):
        load_eval_config(file, root=REPO_ROOT)


def test_config_errors(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_eval_config(tmp_path / "none.yaml", root=REPO_ROOT)
    (tmp_path / "bad.yaml").write_text("a: [", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_eval_config(tmp_path / "bad.yaml", root=REPO_ROOT)
    (tmp_path / "list.yaml").write_text("- 1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="mapping"):
        load_eval_config(tmp_path / "list.yaml", root=REPO_ROOT)


WINNER = FrozenPipeline(settings={"pipeline": "vlm", "model": "qwen3_vl_4b"}, tau=0.9)


def test_freeze_writes_once_and_test_runs_need_it(eval_ws: EvalWorkspace, tmp_path: Path) -> None:
    file = write_config(tmp_path / "eval.yaml", eval_ws.raw)
    unfrozen = load_eval_config(file, root=REPO_ROOT)
    with pytest.raises(FreezeError, match="need frozen settings"):
        require_frozen(unfrozen, REPO_ROOT)
    block = freeze(file, {"vlm": WINNER}, root=REPO_ROOT, frozen_at="2026-12-07T00:00:00+00:00")
    assert block.scorer_sha256 == scorer_sha256(REPO_ROOT)
    text = file.read_text(encoding="utf-8")
    assert FROZEN_MARKER in text
    assert split_config_text(text)[1]
    frozen = load_eval_config(file, root=REPO_ROOT)
    assert require_frozen(frozen, REPO_ROOT) == block
    assert frozen.config_sha256 == unfrozen.config_sha256 == config_sha256(text)
    with pytest.raises(FreezeError, match="already frozen"):
        freeze(file, {"vlm": WINNER}, root=REPO_ROOT)
    file.write_text(text.replace("max_tokens: 1200", "max_tokens: 1300"), encoding="utf-8")
    with pytest.raises(FreezeError, match="changed after it was frozen"):
        require_frozen(load_eval_config(file, root=REPO_ROOT), REPO_ROOT)


def test_test_runs_refuse_a_changed_scorer(eval_ws: EvalWorkspace, tmp_path: Path) -> None:
    root = tmp_path / "repo"
    for name in SCORER_FILES:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / name, root / name)
    file = write_config(tmp_path / "eval.yaml", eval_ws.raw)
    freeze(file, {"vlm": WINNER}, root=root)
    cfg = load_eval_config(file, root=REPO_ROOT)
    assert require_frozen(cfg, root).scorer_sha256 == scorer_sha256(REPO_ROOT)
    metrics = root / "src/noticewise/evals/metrics.py"
    metrics.write_text(metrics.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    with pytest.raises(FreezeError, match="scoring code changed after freezing"):
        require_frozen(cfg, root)


def test_ledger_refuses_a_second_run_without_a_reason(
    eval_ws: EvalWorkspace, tmp_path: Path
) -> None:
    ledger = tmp_path / "ledger.jsonl"
    kw: dict[str, Any] = {
        "pipeline": "vlm",
        "split": "test",
        "settings": {"a": 1},
        "cfg": eval_ws.cfg,
        "root": REPO_ROOT,
        "models": {"m": "r"},
    }
    first = start_test_run(ledger, rerun_reason=None, **kw)
    resumed = start_test_run(ledger, rerun_reason=None, **kw)  # interrupted: resume
    assert resumed["resumed"]
    assert not first["resumed"]
    finish_test_run(ledger, resumed, {"ok": True})
    with pytest.raises(FreezeError, match="needs --rerun-reason"):
        start_test_run(ledger, rerun_reason=None, **kw)
    again = start_test_run(ledger, rerun_reason="fixed a scoring bug", **kw)
    assert again["rerun_reason"] == "fixed a scoring bug"
    events = [e["event"] for e in read_ledger(ledger)]
    assert events == ["started", "started", "finished", "started"]
    assert read_ledger(tmp_path / "none.jsonl") == []
    assert len(code_sha256(REPO_ROOT)) == 64
    assert json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])["code_sha256"]
    contact = record_contact(
        ledger,
        items=[{"item_id": "photo-ph_0", "split": "test"}],
        note="looked at",
        time="2026-12-07T00:00:00+00:00",
    )
    assert contact["split"] == "test"
    with pytest.raises(FreezeError, match="needs --rerun-reason"):  # contact lines are skipped
        start_test_run(ledger, rerun_reason=None, **kw)
    assert read_ledger(ledger)[-1]["event"] == "test_data_contact"
