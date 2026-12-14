"""Speech recognition: the ``Recognizer`` protocol and the mlx-audio adapter.

The adapter is the only code that touches mlx-audio's speech-to-text API. The language is
always set (not detected) unless a run asks for detection (the ``language_auto``
ablation): language detection on short questions is a known failure. Word probabilities
are kept when the model gives them (Whisper with word timestamps).
"""

from __future__ import annotations

import time
from typing import Any, Protocol

import numpy as np

from noticewise.speech.audio import resample
from noticewise.speech.config import SpeechModel
from noticewise.speech.numbers import Lang
from noticewise.speech.schema import IN_RATE, Audio, Transcript, Word
from noticewise.vision.runtime import ModelsUnavailableError


class Recognizer(Protocol):
    name: str

    def transcribe(self, audio: Audio, lang: Lang) -> Transcript: ...


def require_mlx_audio() -> None:
    try:
        import mlx_audio  # noqa: F401
    except ImportError as exc:
        raise ModelsUnavailableError(
            "mlx-audio is not installed; speech models run on Apple silicon with: "
            "uv sync --extra models"
        ) from exc


def words_from_segments(segments: Any) -> tuple[Word, ...]:
    """Whisper-style ``segments[].words[]`` (word, start, end, probability) as ``Word``s."""
    out: list[Word] = []
    for seg in segments or ():
        for w in seg.get("words", ()) if isinstance(seg, dict) else ():
            prob = w.get("probability")
            out.append(
                Word(
                    text=str(w.get("word", "")).strip(),
                    start_s=w.get("start"),
                    end_s=w.get("end"),
                    probability=None if prob is None else round(float(prob), 4),
                )
            )
    return tuple(w for w in out if w.text)


class MlxAudioRecognizer:  # pragma: no cover - needs Apple silicon and downloaded weights
    def __init__(self, key: str, model: SpeechModel, *, detect_language: bool = False) -> None:
        require_mlx_audio()
        from mlx_audio.stt import load

        self.name = key
        self.spec = model
        self.detect_language = detect_language
        self.model = load(model.repo, revision=model.revision)
        self.last_latency_s = 0.0

    def transcribe(self, audio: Audio, lang: Lang) -> Transcript:
        import mlx.core as mx

        samples = resample(audio, IN_RATE).samples if audio.rate != IN_RATE else audio.samples
        options = self.spec.generate_options(lang)
        if self.detect_language:
            options.pop("language", None)
        started = time.perf_counter()
        result = self.model.generate(mx.array(np.asarray(samples, dtype=np.float32)), **options)
        self.last_latency_s = time.perf_counter() - started
        text = str(getattr(result, "text", "") or "").strip()
        words = (
            words_from_segments(getattr(result, "segments", None))
            if self.spec.word_probabilities
            else ()
        )
        detected = getattr(result, "language", None)
        return Transcript(
            text=text,
            language=lang,
            words=words,
            detected_language=None if detected is None else str(detected),
        )
