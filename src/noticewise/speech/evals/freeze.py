"""The frozen Step 4 settings and the test-run ledger (the Step 3 discipline, decision 10).

- ``freeze`` writes the val winners, tau and the TTS guard's calibration below the frozen
  marker of
  ``configs/speech.yaml``, with the hash of the hand-written part and of the scoring code;
- ``require_frozen`` refuses a test run unless that block exists and neither the
  hand-written part nor the scoring code (``SCORER_FILES``) changed since;
- the ledger (``docs/results/step4_test_runs.jsonl``, kept in git) gets a line when a test
  run starts and when it finishes; a second run of a design needs a written reason.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Final

import yaml

from noticewise.evals.freeze import now, read_ledger
from noticewise.speech.config import (
    FROZEN_MARKER,
    FrozenSpeech,
    SpeechConfig,
    TtsGuardCalibration,
    speech_config_sha256,
    split_text,
)
from noticewise.vision.pipeline import canonical_sha256

LEDGER_FILE: Final = "step4_test_runs.jsonl"
CODE_DIR: Final = "src/noticewise/speech"
SCORER_FILES: Final = (
    "src/noticewise/evals/answers.py",
    "src/noticewise/speech/numbers.py",
    "src/noticewise/speech/itn.py",
    "src/noticewise/speech/verbalize.py",
    "src/noticewise/speech/answers.py",
    "src/noticewise/speech/evals/score.py",
    "src/noticewise/speech/evals/metrics.py",
)


class FreezeError(Exception):
    """Freezing or a test run was refused."""


def scorer_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for name in SCORER_FILES:
        digest.update(name.encode())
        digest.update(b"\0")
        digest.update((root / name).read_bytes())
    return digest.hexdigest()


def code_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted((root / CODE_DIR).rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def freeze(
    config_file: Path,
    cascade: dict[str, str],
    tau: float,
    tau_note: str,
    *,
    tts_guard: TtsGuardCalibration,
    root: Path,
    frozen_at: str | None = None,
) -> FrozenSpeech:
    text = config_file.read_text(encoding="utf-8")
    head, tail = split_text(text)
    if tail:
        raise FreezeError(
            f"{config_file} is already frozen; delete the block below the marker by hand to "
            "freeze again, and say why in the report"
        )
    block = FrozenSpeech(
        config_sha256=speech_config_sha256(text),
        scorer_sha256=scorer_sha256(root),
        frozen_at=frozen_at or now(),
        cascade=cascade,
        tau=tau,
        tau_note=tau_note,
        tts_guard=tts_guard,
    )
    dumped = yaml.safe_dump({"frozen": block.model_dump(mode="json")}, sort_keys=True)
    config_file.write_text(f"{head.rstrip()}\n\n{FROZEN_MARKER}\n{dumped}", encoding="utf-8")
    return block


def require_frozen(cfg: SpeechConfig, root: Path) -> FrozenSpeech:
    if cfg.frozen is None:
        raise FreezeError(
            "test runs need frozen settings: run val selection, then noticewise speech freeze"
        )
    if cfg.frozen.config_sha256 != cfg.config_sha256:
        raise FreezeError(
            f"configs/speech.yaml changed after it was frozen (hash {cfg.config_sha256[:12]} "
            f"!= frozen {cfg.frozen.config_sha256[:12]}); test runs use the frozen configuration"
        )
    current = scorer_sha256(root)
    if cfg.frozen.scorer_sha256 != current:
        raise FreezeError(
            f"the scoring code changed after freezing (hash {current[:12]} != frozen "
            f"{cfg.frozen.scorer_sha256[:12]}); test runs use the frozen scorer"
        )
    return cfg.frozen


def _append(path: Path, entry: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")


def start_test_run(
    ledger: Path,
    *,
    design: str,
    settings: dict[str, Any],
    cfg: SpeechConfig,
    root: Path,
    models: dict[str, str],
    rerun_reason: str | None,
) -> dict[str, Any]:
    entries = [e for e in read_ledger(ledger) if e.get("design") == design]
    finished = [e for e in entries if e["event"] == "finished"]
    if finished and not rerun_reason:
        raise FreezeError(
            f"{design} already ran on test ({finished[-1]['time']}); a second test run needs "
            "--rerun-reason, which goes into the ledger and the report"
        )
    entry = {
        "event": "started",
        "time": now(),
        "design": design,
        "split": "test",
        "settings_sha256": canonical_sha256(settings),
        "config_sha256": cfg.config_sha256,
        "code_sha256": code_sha256(root),
        "models": models,
        "rerun_reason": rerun_reason,
    }
    _append(ledger, entry)
    return entry


def finish_test_run(ledger: Path, started: dict[str, Any], summary: dict[str, Any]) -> None:
    _append(
        ledger,
        {
            "event": "finished",
            "time": now(),
            "design": started["design"],
            "split": "test",
            "settings_sha256": started["settings_sha256"],
            "summary": summary,
        },
    )
