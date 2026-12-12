"""The frozen settings and the test-run ledger (decision 7).

- ``freeze`` writes the val winners and their tau below the frozen marker of
  ``configs/eval.yaml``, with the hash of the hand-written part above it.
- ``require_frozen`` refuses a test run unless that block exists and both the hand-written
  part and the scoring code (``SCORER_FILES``) are unchanged since.
- ``record_contact`` writes a ``test_data_contact`` line: test data that was looked at
  outside a test run, so the record of what touched the test sets is complete.
- The ledger (``docs/results/step3_test_runs.jsonl``, kept in git) gets a line when a test
  run starts and when it finishes. Starting a (pipeline, split) that already finished needs
  a written reason; resuming an interrupted run with the same settings does not.
- The code hash is a sha256 of ``src/noticewise/vision`` and ``src/noticewise/evals``, so no
  git command is needed.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any, Final

import yaml

from noticewise.evals.config import (
    FROZEN_MARKER,
    EvalConfig,
    FrozenBlock,
    FrozenPipeline,
    config_sha256,
    split_config_text,
)
from noticewise.vision.pipeline import canonical_sha256

LEDGER_FILE: Final = "step3_test_runs.jsonl"
CODE_DIRS: Final = ("src/noticewise/vision", "src/noticewise/evals")
SCORER_FILES: Final = (
    "src/noticewise/evals/answers.py",
    "src/noticewise/evals/answering.py",
    "src/noticewise/evals/metrics.py",
)
RUN_EVENTS: Final = frozenset({"started", "finished"})


class FreezeError(Exception):
    """Freezing or a test run was refused."""


def code_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for folder in CODE_DIRS:
        for path in sorted((root / folder).rglob("*.py")):
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
    return digest.hexdigest()


def scorer_sha256(root: Path) -> str:
    """Hash of the scoring code: answer normalisation, the answer mapping and the metrics."""
    digest = hashlib.sha256()
    for name in SCORER_FILES:
        digest.update(name.encode())
        digest.update(b"\0")
        digest.update((root / name).read_bytes())
    return digest.hexdigest()


def now() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()


def freeze(
    config_file: Path,
    winners: dict[str, FrozenPipeline],
    *,
    root: Path,
    frozen_at: str | None = None,
) -> FrozenBlock:
    """Write the frozen block; refuses to replace an existing one."""
    text = config_file.read_text(encoding="utf-8")
    head, tail = split_config_text(text)
    if tail:
        raise FreezeError(
            f"{config_file} is already frozen; delete the block below the marker by hand to "
            "freeze again, and say why in the report"
        )
    block = FrozenBlock(
        config_sha256=config_sha256(text),
        scorer_sha256=scorer_sha256(root),
        frozen_at=frozen_at or now(),
        ocr_llm=winners.get("ocr_llm"),
        vlm=winners.get("vlm"),
    )
    dumped = yaml.safe_dump(
        {"frozen": block.model_dump(mode="json", exclude_none=True)}, sort_keys=True
    )
    config_file.write_text(f"{head.rstrip()}\n\n{FROZEN_MARKER}\n{dumped}", encoding="utf-8")
    return block


def require_frozen(cfg: EvalConfig, root: Path) -> FrozenBlock:
    if cfg.frozen is None:
        raise FreezeError(
            "test runs need frozen settings: run val selection, then noticewise eval freeze"
        )
    if cfg.frozen.config_sha256 != cfg.config_sha256:
        raise FreezeError(
            "configs/eval.yaml changed after it was frozen (hash "
            f"{cfg.config_sha256[:12]} != frozen {cfg.frozen.config_sha256[:12]}); test runs "
            "use exactly the frozen configuration"
        )
    current = scorer_sha256(root)
    if cfg.frozen.scorer_sha256 != current:
        raise FreezeError(
            f"the scoring code changed after freezing (hash {current[:12]} != frozen "
            f"{cfg.frozen.scorer_sha256[:12]}; files: {', '.join(SCORER_FILES)}); test runs "
            "use exactly the frozen scorer"
        )
    return cfg.frozen


def read_ledger(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _append(path: Path, entry: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")


def start_test_run(
    ledger: Path,
    *,
    pipeline: str,
    split: str,
    settings: dict[str, Any],
    cfg: EvalConfig,
    root: Path,
    models: dict[str, str],
    rerun_reason: str | None,
) -> dict[str, Any]:
    """Record the start of a test run, or refuse it."""
    entries = [
        e
        for e in read_ledger(ledger)
        if e["event"] in RUN_EVENTS and (e["pipeline"], e["split"]) == (pipeline, split)
    ]
    settings_sha = canonical_sha256(settings)
    finished = [e for e in entries if e["event"] == "finished"]
    last = entries[-1] if entries else None
    resuming = (
        last is not None and last["event"] == "started" and last["settings_sha256"] == settings_sha
    )
    if finished and not rerun_reason:
        raise FreezeError(
            f"{pipeline} already ran on {split} ({finished[-1]['time']}); a second test run "
            "needs --rerun-reason, which goes into the ledger and the report"
        )
    entry = {
        "event": "started",
        "time": now(),
        "pipeline": pipeline,
        "split": split,
        "settings_sha256": settings_sha,
        "config_sha256": cfg.config_sha256,
        "code_sha256": code_sha256(root),
        "models": models,
        "resumed": resuming and not finished,
        "rerun_reason": rerun_reason,
    }
    _append(ledger, entry)
    return entry


def record_contact(
    ledger: Path, *, items: list[dict[str, str]], note: str, time: str | None = None
) -> dict[str, Any]:
    """Record test data that was processed outside a test run (``items``: one
    ``{"item_id", "split"}`` per image)."""
    entry = {
        "event": "test_data_contact",
        "time": time or now(),
        "pipeline": None,
        "split": ",".join(sorted({i["split"] for i in items})),
        "items": items,
        "note": note,
    }
    _append(ledger, entry)
    return entry


def finish_test_run(ledger: Path, started: dict[str, Any], summary: dict[str, Any]) -> None:
    _append(
        ledger,
        {
            "event": "finished",
            "time": now(),
            "pipeline": started["pipeline"],
            "split": started["split"],
            "settings_sha256": started["settings_sha256"],
            "summary": summary,
        },
    )
