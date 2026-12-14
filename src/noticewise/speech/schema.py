"""Audio, transcripts, voice-activity events and the question types a voice turn can ask.

Audio is float32 mono in [-1, 1] with its sample rate. The edges of the system use fixed
rates: 16 kHz in (microphone, ASR) and 24 kHz out (TTS, speaker); ``noticewise.speech.audio``
resamples anything else at the edge.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final, Literal

import numpy as np
import numpy.typing as npt

IN_RATE: Final = 16_000
OUT_RATE: Final = 24_000
FRAME_MS: Final = 20

Samples = npt.NDArray[np.float32]
EntityKind = Literal["date", "money", "id", "phone"]
ENTITY_KINDS: Final[tuple[EntityKind, ...]] = ("date", "money", "id", "phone")
VadKind = Literal["speech_start", "speech_end", "turn_end"]

# The 2C question types (configs/dataset.yaml) a person can ask by voice, plus "unclear".
QUESTION_TYPES: Final = (
    "response_deadline",
    "hearing_request_deadline",
    "requested_documents",
    "income_on_file",
    "income_limit",
    "premium",
    "case_number",
    "office_phone",
    "ssn",
    "earliest_item_deadline",
    "item_deadline",
)
UNCLEAR: Final = "unclear"


@dataclass(frozen=True)
class Audio:
    samples: Samples
    rate: int

    def __post_init__(self) -> None:
        if self.samples.ndim != 1:
            raise ValueError("audio must be mono (one dimension)")
        if self.rate <= 0:
            raise ValueError("the sample rate must be positive")

    @property
    def seconds(self) -> float:
        return len(self.samples) / self.rate

    @classmethod
    def silence(cls, seconds: float, rate: int = IN_RATE) -> Audio:
        return cls(np.zeros(round(seconds * rate), dtype=np.float32), rate)

    def concat(self, *others: Audio) -> Audio:
        for o in others:
            if o.rate != self.rate:
                raise ValueError(f"cannot join {o.rate} Hz audio to {self.rate} Hz audio")
        return Audio(np.concatenate([self.samples, *(o.samples for o in others)]), self.rate)


@dataclass(frozen=True)
class Word:
    text: str
    start_s: float | None = None
    end_s: float | None = None
    probability: float | None = None


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str
    final: bool = True
    words: tuple[Word, ...] = ()
    detected_language: str | None = None  # what the model reported, when it reports one

    @property
    def confidence(self) -> float | None:
        """The minimum word probability (the Step 3 C1 rule); None if the model gives none."""
        probs = [w.probability for w in self.words if w.probability is not None]
        return min(probs) if probs else None


@dataclass(frozen=True)
class VadEvent:
    kind: VadKind
    at_s: float


@dataclass(frozen=True)
class Intent:
    """What the person asked: a 2C question type (or ``unclear``) and, for an item deadline,
    which requested document."""

    question_type: str
    document: str | None = None
    raw: str = ""  # the model output, for error analysis
    confidence: float | None = None
    extra: dict[str, float] = field(default_factory=dict)

    @property
    def unclear(self) -> bool:
        return self.question_type == UNCLEAR
