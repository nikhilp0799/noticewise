"""The model toolkits: real MLX models (loaded once, kept until released) or the CI fakes."""

from __future__ import annotations

import gc
from pathlib import Path
from typing import Any, Final

import numpy as np

from noticewise.speech.asr import MlxAudioRecognizer, Recognizer
from noticewise.speech.audio import rms
from noticewise.speech.config import SpeechConfig
from noticewise.speech.e2e import (
    AudioAnswerer,
    ToneAnswerer,
    VoxtralWorkerAnswerer,
    voxtral_command,
)
from noticewise.speech.evals.run import Toolkit
from noticewise.speech.fake import ToneRecognizer, ToneSynthesizer
from noticewise.speech.intent import IntentModel, KeywordIntent, LlmIntent
from noticewise.speech.schema import Audio
from noticewise.speech.tts import MlxAudioSynthesizer, Synthesizer
from noticewise.speech.vad import (
    EnergyDetector,
    SileroDetector,
    SmartTurnModel,
    SpeechDetector,
    TurnModel,
)
from noticewise.vision.runtime import MlxTextGenerator, ModelSpec

QUIET_TAIL_S: Final = 0.25
QUIET_RMS: Final = 0.01


class QuietTailTurnModel:
    """CI stand-in for smart-turn: the turn is complete when the last 0.25 s is quiet."""

    name = "quiet_tail"

    def complete(self, audio: Audio) -> float:
        tail = audio.samples[-round(QUIET_TAIL_S * audio.rate) :]
        return 1.0 if rms(np.asarray(tail)) < QUIET_RMS else 0.0


def fake_toolkit(error_rate: float = 0.05) -> Toolkit:
    """Tone TTS and ASR, keyword intent, energy VAD: no model is ever loaded."""
    recognizers: dict[tuple[str, bool], Recognizer] = {}

    def recognizer(key: str, detect: bool) -> Recognizer:
        # Each fake "model" mishears a different seeded share, so selection has a choice.
        rate = error_rate * (1 + (sum(map(ord, key)) % 3))
        return recognizers.setdefault((key, detect), ToneRecognizer(rate, name=key))

    return Toolkit(
        recognizer=recognizer,
        synthesizer=lambda _key: ToneSynthesizer(),
        intent=lambda _key: KeywordIntent(),
        detector=EnergyDetector,
        turn_model=QuietTailTurnModel,
        answerer=lambda _key: ToneAnswerer(),
        model_ids=lambda key: f"fake:{key}",
    )


def converted_weights(cfg: SpeechConfig, key: str, root: Path) -> Path:
    bits = cfg.model(key).quantize_bits
    return root / "models" / f"{key}-{bits}bit"


class RealToolkit:  # pragma: no cover - needs Apple silicon and downloaded weights
    """Loads each MLX model once on first use; ``release`` frees them all."""

    def __init__(self, cfg: SpeechConfig, root: Path) -> None:
        self.cfg = cfg
        self.root = root
        self.loaded: dict[str, Any] = {}

    def _get(self, key: str, make: Any) -> Any:
        if key not in self.loaded:
            self.loaded[key] = make()
        return self.loaded[key]

    def recognizer(self, key: str, detect: bool) -> Recognizer:
        model = self.cfg.model(key)
        r: Recognizer = self._get(
            f"asr:{key}:{detect}",
            lambda: MlxAudioRecognizer(key, model, detect_language=detect),
        )
        return r

    def synthesizer(self, key: str) -> Synthesizer:
        s: Synthesizer = self._get(
            f"tts:{key}", lambda: MlxAudioSynthesizer(key, self.cfg.model(key))
        )
        return s

    def intent(self, key: str) -> IntentModel:
        m = self.cfg.model(key)
        spec = ModelSpec(key=key, repo=m.repo, revision=m.revision, kind="text")
        i: IntentModel = self._get(f"intent:{key}", lambda: LlmIntent(MlxTextGenerator(spec)))
        return i

    def detector(self) -> SpeechDetector:
        d: SpeechDetector = self._get(
            "vad", lambda: SileroDetector(self.cfg.model(self.cfg.cascade.vad))
        )
        d.reset()
        return d

    def turn_model(self) -> TurnModel | None:
        keys = [k for k, m in self.cfg.models.items() if m.role == "turn"]
        if not keys:
            return None
        t: TurnModel = self._get("turn", lambda: SmartTurnModel(self.cfg.model(keys[0])))
        return t

    def answerer(self, key: str) -> AudioAnswerer:
        """The end-to-end model, in its worker (converted weights when present)."""
        model = self.cfg.model(key)
        weights = converted_weights(self.cfg, key, self.root)
        source, revision = (
            (str(weights), None) if weights.is_dir() else (model.repo, model.revision)
        )
        worker = self.cfg.e2e.worker
        a: AudioAnswerer = self._get(
            f"e2e:{key}",
            lambda: VoxtralWorkerAnswerer(
                key,
                voxtral_command(worker.python, source, revision),
                startup_timeout_s=worker.startup_timeout_s,
                request_timeout_s=worker.request_timeout_s,
            ),
        )
        return a

    def model_id(self, key: str) -> str:
        m = self.cfg.model(key)
        if m.quantize_bits is not None:
            return f"{m.model_id}+q{m.quantize_bits}"
        return m.model_id

    def release(self) -> None:
        for loaded in self.loaded.values():
            if isinstance(loaded, VoxtralWorkerAnswerer):
                loaded.close()
        self.loaded.clear()
        gc.collect()
        try:
            import mlx.core as mx

            mx.clear_cache()
        except ImportError:
            pass

    def toolkit(self) -> Toolkit:
        return Toolkit(
            recognizer=self.recognizer,
            synthesizer=self.synthesizer,
            intent=self.intent,
            detector=self.detector,
            turn_model=self.turn_model,
            answerer=self.answerer,
            model_ids=self.model_id,
        )
