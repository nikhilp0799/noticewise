"""Session fixtures for the Step 4 tests (a plugin, see tests/conftest.py).

``speech_ws`` is a speech workspace on the 6-notice test dataset: the repo's
configs/speech.yaml with every path moved into a temporary folder and two SNRs, tone
voices standing in for the synthetic speakers, two consented "recorded" speakers (tone
audio with silence around it, one val English, one test Spanish) and six noise files.
No model is ever loaded.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from noticewise.speech.audio import write_wav
from noticewise.speech.config import SpeechConfig, load_speech_config
from noticewise.speech.data.build import (
    Synth,
    clip_rules,
    read_prompts,
    run_conditions,
    run_script,
    run_sources,
)
from noticewise.speech.data.checks import TONE_SECONDS_PER_CHAR
from noticewise.speech.fake import ToneRecognizer, encode
from noticewise.speech.schema import IN_RATE, Audio
from tests.conftest import REPO_ROOT
from tests.fixtures.dataset import Built

TONE_VOICES = {"en": {"tone-a": "val", "tone-b": "test"}, "es": {"tone-c": "val", "tone-d": "test"}}
SPEAKERS = """\
speakers:
  - {speaker_id: spk01, languages: [en], split: val, consent_signed: 2026-12-20,
     consent_version: 1}
  - {speaker_id: spk02, languages: [es], split: test, consent_signed: 2026-12-20,
     consent_version: 1}
  - {speaker_id: spk03, languages: [en], split: test, consent_signed: 2026-12-20,
     consent_version: 1, withdrawn: true}
"""


def tone_speak(text: str, lang: str, voice: str) -> Audio:
    del lang, voice
    return encode(text, IN_RATE)


def tone_heard(audio: Audio, lang: str) -> str:
    del lang
    return ToneRecognizer().transcribe(audio, "en").text


def tone_synth(cfg: SpeechConfig) -> Synth:
    """Tone voices with error-free tone validators: every clip passes its checks."""
    rules = clip_rules(cfg)
    return Synth(
        "tone",
        tone_speak,
        TONE_VOICES,  # type: ignore[arg-type]
        rules,
        dict.fromkeys(rules.validators, tone_heard),
    )


def speech_config_raw(base: Path, dataset: Path) -> dict[str, Any]:
    raw = yaml.safe_load((REPO_ROOT / "configs" / "speech.yaml").read_text(encoding="utf-8"))
    raw.pop("frozen", None)
    raw["paths"] = {
        "dataset": str(dataset),
        "audio": str(base / "audio"),
        "recordings": str(base / "recordings"),
        "public": str(base / "public"),
        "noise": str(base / "noise"),
        "cache": str(base / "cache"),
        "runs": str(base / "runs"),
        "results": str(base / "results"),
    }
    raw["noise"]["snr_db"] = [10, 0]
    raw["latency"] = {"utterances": 2, "cooldown_s": 0}
    raw["selection"]["bootstrap_resamples"] = 200
    raw["synthetic"]["checks"]["seconds_per_char"] = list(TONE_SECONDS_PER_CHAR)
    return raw


def write_noise(folder: Path) -> None:
    rng = np.random.default_rng(7)
    files = []
    for i, category in enumerate(["household", "household", "street", "street", "tv", "tv"] * 2):
        name = f"n{i:02d}.wav"
        white = rng.normal(0, 0.1, IN_RATE * 2)
        if category == "street":
            white = np.cumsum(white) / 30  # brown-ish rumble
        write_wav(folder / name, Audio(np.clip(white, -1, 1).astype(np.float32), IN_RATE))
        files.append(
            {
                "path": name,
                "source": "TEST",
                "category": category,
                "licence": "CC0-1.0",
                "attribution": "generated in the test",
            }
        )
    (folder / "manifest.yaml").write_text(yaml.safe_dump({"files": files}), encoding="utf-8")


def write_recordings(cfg: SpeechConfig) -> None:
    folder = cfg.paths.recordings
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "speakers.yaml").write_text(SPEAKERS, encoding="utf-8")
    prompts = read_prompts(cfg.paths.audio)
    chosen = {
        "spk01": [p for p in prompts if p.split == "val" and p.language == "en"][:6],
        "spk02": [p for p in prompts if p.split == "test" and p.language == "es"][:6],
        "spk03": [p for p in prompts if p.split == "test" and p.language == "en"][:2],
    }
    pad = Audio.silence(0.4, IN_RATE)
    for speaker, ps in chosen.items():
        for p in ps:
            write_wav(
                folder / speaker / f"{p.prompt_id}.wav", pad.concat(encode(p.text, IN_RATE), pad)
            )
    # Two files that ingest must flag: a test prompt read by a val speaker, and silence.
    test_en = next(p for p in prompts if p.split == "test" and p.language == "en")
    write_wav(folder / "spk01" / f"{test_en.prompt_id}.wav", encode(test_en.text, IN_RATE))
    val_en = [p for p in prompts if p.split == "val" and p.language == "en"][7]
    write_wav(folder / "spk01" / f"{val_en.prompt_id}.wav", Audio.silence(2.0, IN_RATE))


@dataclass
class SpeechWorkspace:
    base: Path
    config_file: Path
    cfg: SpeechConfig
    manifest: dict[str, Any]


def make_speech_ws(base: Path, built: Built) -> SpeechWorkspace:
    raw = speech_config_raw(base, built.out)
    config_file = base / "speech.yaml"
    config_file.write_text(
        yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    cfg = load_speech_config(config_file, root=REPO_ROOT)
    write_noise(cfg.paths.noise)
    run_script(cfg, REPO_ROOT)
    write_recordings(cfg)
    manifest = run_conditions(cfg, run_sources(cfg, synth=tone_synth(cfg)))
    return SpeechWorkspace(base, config_file, cfg, manifest)


@pytest.fixture(scope="session")
def speech_ws(built: Built, tmp_path_factory: pytest.TempPathFactory) -> SpeechWorkspace:
    return make_speech_ws(tmp_path_factory.mktemp("speech_ws"), built)
