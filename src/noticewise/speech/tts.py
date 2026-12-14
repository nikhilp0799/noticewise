"""Speech synthesis: the ``Synthesizer`` protocol, the runaway guard and the mlx-audio adapter.

``synthesize`` yields audio chunks at the model's rate, one or more per sentence, so the
first sentence (which holds the value) can play while the rest is generated. Callers
resample to the 24 kHz output rate at the edge.

**The runaway guard** (decision 5 of the 2026-12-14 review). A sampling TTS can run away:
in the 2026-12-13 smoke run Qwen3-TTS spoke 23 s for a 5 s Spanish sentence, with words
that were not in the text. ``GuardedSynthesizer`` checks each sentence against a limit of
``ratio x characters x seconds per character``; the seconds per character (per language)
and the ratio are calibrated on val (``noticewise.speech.evals.metrics.calibrate_guard``)
and frozen. A sentence over its limit is generated again once with another seed; if that
is too long as well, ``TtsRunawayError`` is raised and the caller shows the answer as text
instead. Generation is capped a little above the limit, so a runaway costs little time.
Without limits (on val, before calibration) the guard only measures.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Final, Protocol

import numpy as np

from noticewise.speech.asr import require_mlx_audio
from noticewise.speech.config import SpeechModel, TtsGuardCalibration, TtsGuardSettings
from noticewise.speech.numbers import Lang
from noticewise.speech.schema import Audio

DEFAULT_CAP_FACTOR: Final = 1.25


class Synthesizer(Protocol):
    name: str

    def synthesize(
        self,
        text: str,
        lang: Lang,
        voice: str | None = None,
        *,
        max_seconds: float | None = None,
        seed: int | None = None,
    ) -> Iterator[Audio]:
        """Audio for ``text``; generation stops near ``max_seconds`` when given, and
        ``seed`` fixes the sampling (the guard's retry uses another one)."""
        ...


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


def spoken_chars(text: str) -> int:
    """Characters a TTS has to say: everything but white space."""
    return sum(not c.isspace() for c in text)


@dataclass(frozen=True)
class RunawayLimits:
    """The calibrated guard: a sentence may last ``ratio`` times its expected length."""

    seconds_per_char: Mapping[str, float]
    ratio: float
    min_limit_s: float
    cap_factor: float = DEFAULT_CAP_FACTOR
    retries: int = 1

    def limit_s(self, sentence: str, lang: str) -> float:
        expected = spoken_chars(sentence) * self.seconds_per_char[lang]
        return max(self.min_limit_s, self.ratio * expected)

    def key(self) -> dict[str, object]:
        """What a cached output depends on."""
        return {
            "seconds_per_char": dict(sorted(self.seconds_per_char.items())),
            "ratio": self.ratio,
            "min_limit_s": self.min_limit_s,
            "cap_factor": self.cap_factor,
            "retries": self.retries,
        }


def guard_limits(
    settings: TtsGuardSettings, calibration: TtsGuardCalibration | None
) -> RunawayLimits | None:
    """The guard's limits once calibrated; None (measure only) before."""
    if calibration is None:
        return None
    return RunawayLimits(
        seconds_per_char=dict(calibration.seconds_per_char),
        ratio=calibration.ratio,
        min_limit_s=settings.min_limit_s,
        cap_factor=settings.cap_factor,
        retries=settings.retries,
    )


@dataclass(frozen=True)
class SentenceCheck:
    """One sentence through the guard.

    ``seconds`` is the audio kept, or the last attempt's length when the guard gave up;
    ``runaway`` means the first attempt was over the limit; ``fallback`` that every
    attempt was, so the answer went out as text.
    """

    chars: int
    seconds: float
    attempts: int
    runaway: bool
    fallback: bool
    limit_s: float | None

    def to_json(self) -> dict[str, object]:
        return {
            "chars": self.chars,
            "seconds": self.seconds,
            "attempts": self.attempts,
            "runaway": self.runaway,
            "fallback": self.fallback,
            "limit_s": self.limit_s,
        }

    @classmethod
    def from_json(cls, data: Mapping[str, object]) -> SentenceCheck:
        limit = data.get("limit_s")
        return cls(
            chars=int(str(data["chars"])),
            seconds=float(str(data["seconds"])),
            attempts=int(str(data["attempts"])),
            runaway=bool(data["runaway"]),
            fallback=bool(data["fallback"]),
            limit_s=None if limit is None else float(str(limit)),
        )


class TtsRunawayError(Exception):
    """Every attempt at a sentence was too long: show the answer as text."""

    def __init__(self, sentence: str, check: SentenceCheck) -> None:
        super().__init__(
            f"TTS ran away on {sentence!r}: {check.seconds:.1f} s over a "
            f"{check.limit_s:.1f} s limit after {check.attempts} attempts"
        )
        self.sentence = sentence
        self.check = check


class GuardedSynthesizer:
    """A ``Synthesizer`` that rejects runaway sentences (module docstring).

    Each sentence is generated whole before it is yielded, so its length can be checked;
    the sentence is the streaming unit anyway. ``checks`` lists the sentences since the
    last ``reset``.
    """

    def __init__(self, inner: Synthesizer, limits: RunawayLimits | None) -> None:
        self.inner = inner
        self.limits = limits
        self.name = inner.name
        self.checks: list[SentenceCheck] = []

    def reset(self) -> None:
        self.checks = []

    def synthesize(
        self,
        text: str,
        lang: Lang,
        voice: str | None = None,
        *,
        max_seconds: float | None = None,
        seed: int | None = None,
    ) -> Iterator[Audio]:
        del max_seconds, seed  # the guard sets both, per sentence
        for sentence in split_sentences(text):
            yield from self._sentence(sentence, lang, voice)

    def _sentence(self, sentence: str, lang: Lang, voice: str | None) -> Iterator[Audio]:
        limits = self.limits
        limit = None if limits is None else limits.limit_s(sentence, lang)
        cap = None if limits is None or limit is None else limit * limits.cap_factor
        attempts = 1 if limits is None else 1 + limits.retries
        seconds = 0.0
        for attempt in range(attempts):
            chunks = list(
                self.inner.synthesize(sentence, lang, voice, max_seconds=cap, seed=attempt)
            )
            seconds = round(sum(c.seconds for c in chunks), 3)
            if limit is None or seconds <= limit:
                self.checks.append(
                    SentenceCheck(
                        spoken_chars(sentence), seconds, attempt + 1, attempt > 0, False, limit
                    )
                )
                yield from chunks
                return
        check = SentenceCheck(spoken_chars(sentence), seconds, attempts, True, True, limit)
        self.checks.append(check)
        raise TtsRunawayError(sentence, check)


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

    def synthesize(
        self,
        text: str,
        lang: Lang,
        voice: str | None = None,
        *,
        max_seconds: float | None = None,
        seed: int | None = None,
    ) -> Iterator[Audio]:
        import mlx.core as mx

        voice = voice or self.default_voice(lang)
        options = self.spec.generate_options(lang, voice)
        if "instruct" not in self.spec.options and voice is not None:
            options["voice"] = voice
        if max_seconds is not None and self.spec.tokens_per_second is not None:
            options["max_tokens"] = math.ceil(max_seconds * self.spec.tokens_per_second)
        if seed is not None:
            mx.random.seed(seed)
        for sentence in split_sentences(text):
            for result in self.model.generate(text=sentence, **options):
                samples = np.asarray(result.audio, dtype=np.float32).reshape(-1)
                yield Audio(samples, int(result.sample_rate))
