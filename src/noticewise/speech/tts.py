"""Speech synthesis: the ``Synthesizer`` protocol and the mlx-audio adapter.

``synthesize`` yields audio chunks at the model's rate, one or more per sentence, so the
first sentence (which holds the value) can play while the rest is generated. Callers
resample to the 24 kHz output rate at the edge.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Protocol

import numpy as np

from noticewise.speech.asr import require_mlx_audio
from noticewise.speech.config import SpeechModel
from noticewise.speech.numbers import Lang
from noticewise.speech.schema import Audio


class Synthesizer(Protocol):
    name: str

    def synthesize(self, text: str, lang: Lang, voice: str | None = None) -> Iterator[Audio]: ...


def split_sentences(text: str) -> list[str]:
    """Sentence chunks for streaming TTS: split after . ? ! that end a word."""
    out, current = [], []
    for word in text.split():
        current.append(word)
        if word[-1:] in ".?!":
            out.append(" ".join(current))
            current = []
    if current:
        out.append(" ".join(current))
    return out


class MlxAudioSynthesizer:  # pragma: no cover - needs Apple silicon and downloaded weights
    def __init__(self, key: str, model: SpeechModel) -> None:
        require_mlx_audio()
        from mlx_audio.tts import load

        self.name = key
        self.spec = model
        self.model = load(model.repo, revision=model.revision)

    def default_voice(self, lang: Lang) -> str | None:
        voices = self.spec.voices.get(lang, ())
        return voices[0] if voices else None

    def synthesize(self, text: str, lang: Lang, voice: str | None = None) -> Iterator[Audio]:
        voice = voice or self.default_voice(lang)
        options = self.spec.generate_options(lang, voice)
        if "instruct" not in self.spec.options and voice is not None:
            options["voice"] = voice
        for sentence in split_sentences(text):
            for result in self.model.generate(text=sentence, **options):
                samples = np.asarray(result.audio, dtype=np.float32).reshape(-1)
                yield Audio(samples, int(result.sample_rate))
