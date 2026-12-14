"""Voice activity and end of turn (decision 2).

A ``SpeechDetector`` gives a speech probability per hop of 16 kHz audio: Silero VAD (32 ms
hops) through mlx-audio, or ``EnergyDetector``, a level threshold that serves CI and is a
reference row. ``TurnDetector`` turns the probabilities into events:

- ``speech_start`` once speech lasts ``min_speech_s``;
- ``speech_end`` once it is followed by ``min_silence_s`` of silence (the event carries the
  time speech stopped);
- ``turn_end`` when the person has finished, by one of two rules:
  - ``silence_<ms>``: the silence after speech reaches that many milliseconds;
  - ``smart_turn``: smart-turn-v3 judges the turn complete from the audio so far, asked
    every ``smart_every_s`` of silence; ``smart_max_s`` of silence ends the turn anyway.

A turn that ends too early cuts off "December... fourth"; too late adds latency. Both are
measured on val.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Final, Protocol

import numpy as np

from noticewise.speech.asr import require_mlx_audio
from noticewise.speech.audio import dbfs, resample
from noticewise.speech.config import SpeechModel
from noticewise.speech.schema import IN_RATE, Audio, VadEvent

THRESHOLD: Final = 0.5
MIN_SPEECH_S: Final = 0.1
MIN_SILENCE_S: Final = 0.1
SMART_EVERY_S: Final = 0.1
SMART_MIN_S: Final = 0.2
SMART_MAX_S: Final = 1.5
SMART_THRESHOLD: Final = 0.5
SMART_WINDOW_S: Final = 8.0


class SpeechDetector(Protocol):
    name: str
    hop: int  # samples at 16 kHz

    def reset(self) -> None: ...

    def probability(self, samples: np.ndarray) -> float: ...


class TurnModel(Protocol):
    name: str

    def complete(self, audio: Audio) -> float: ...


@dataclass
class EnergyDetector:
    """Speech probability from the level: a logistic curve around ``threshold_db``."""

    threshold_db: float = -40.0
    slope_db: float = 2.0
    name: str = "energy"
    hop: int = 320

    def reset(self) -> None:
        return None

    def probability(self, samples: np.ndarray) -> float:
        return 1.0 / (1.0 + math.exp(-(dbfs(samples) - self.threshold_db) / self.slope_db))


class SileroDetector:  # pragma: no cover - needs Apple silicon and downloaded weights
    name = "silero_vad"
    hop = 512

    def __init__(self, model: SpeechModel) -> None:
        require_mlx_audio()
        from mlx_audio.vad import load

        self.model = load(model.repo, revision=model.revision)
        self.state: object | None = None

    def reset(self) -> None:
        self.state = None

    def probability(self, samples: np.ndarray) -> float:
        prob, self.state = self.model.feed(
            np.asarray(samples, dtype=np.float32), self.state, sample_rate=IN_RATE
        )
        return float(np.asarray(prob).reshape(-1)[0])


class SmartTurnModel:  # pragma: no cover - needs Apple silicon and downloaded weights
    name = "smart_turn"

    def __init__(self, model: SpeechModel) -> None:
        require_mlx_audio()
        from mlx_audio.vad import load

        self.model = load(model.repo, revision=model.revision)

    def complete(self, audio: Audio) -> float:
        tail = audio.samples[-round(SMART_WINDOW_S * audio.rate) :]
        out = self.model.predict_endpoint(np.asarray(tail, dtype=np.float32), sample_rate=IN_RATE)
        return float(out.probability)


def silence_ms(rule: str) -> int | None:
    return int(rule.removeprefix("silence_")) if rule.startswith("silence_") else None


@dataclass
class TurnDetector:
    detector: SpeechDetector
    rule: str = "silence_500"
    turn_model: TurnModel | None = None
    threshold: float = THRESHOLD
    _buffer: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.float32))
    _audio: list[np.ndarray] = field(default_factory=list)
    _t: float = 0.0
    _speaking: bool = False
    _run_s: float = 0.0
    _silence_s: float = 0.0
    _last_speech_s: float | None = None
    _ended_speech: bool = False
    _next_smart_s: float = 0.0
    turn_ended: bool = False
    smart_calls: int = 0

    def __post_init__(self) -> None:
        if silence_ms(self.rule) is None and self.rule != "smart_turn":
            raise ValueError(f"unknown end-of-turn rule {self.rule!r}")
        if self.rule == "smart_turn" and self.turn_model is None:
            raise ValueError("the smart_turn rule needs a turn model")

    def reset(self) -> None:
        self.detector.reset()
        self._buffer = np.zeros(0, dtype=np.float32)
        self._audio = []
        self._t = 0.0
        self._speaking = self._ended_speech = self.turn_ended = False
        self._run_s = self._silence_s = 0.0
        self._last_speech_s = None
        self.smart_calls = 0

    def _turn_over(self, hop_s: float) -> bool:
        ms = silence_ms(self.rule)
        if ms is not None:
            return self._silence_s * 1000 >= ms - 1e-6
        if self._silence_s >= SMART_MAX_S:
            return True
        if self._silence_s < SMART_MIN_S or self._t + 1e-9 < self._next_smart_s:
            return False
        self._next_smart_s = self._t + SMART_EVERY_S - hop_s / 2
        model = self.turn_model
        if model is None:  # pragma: no cover - __post_init__ refuses this
            return True
        self.smart_calls += 1
        heard = Audio(np.concatenate(self._audio), IN_RATE)
        return model.complete(heard) > SMART_THRESHOLD

    def feed(self, chunk: Audio) -> list[VadEvent]:
        """Events for the audio fed so far; times are seconds from the first sample fed."""
        if chunk.rate != IN_RATE:
            chunk = resample(chunk, IN_RATE)
        self._buffer = np.concatenate([self._buffer, chunk.samples])
        hop = self.detector.hop
        hop_s = hop / IN_RATE
        events: list[VadEvent] = []
        while len(self._buffer) >= hop and not self.turn_ended:
            samples, self._buffer = self._buffer[:hop], self._buffer[hop:]
            self._audio.append(samples)
            speech = self.detector.probability(samples) >= self.threshold
            self._t += hop_s
            if speech:
                self._run_s += hop_s
                self._silence_s = 0.0
                self._last_speech_s = self._t
                self._ended_speech = False
                if not self._speaking and self._run_s >= MIN_SPEECH_S - 1e-9:
                    self._speaking = True
                    events.append(VadEvent("speech_start", round(self._t - self._run_s, 3)))
                continue
            self._run_s = 0.0
            if self._last_speech_s is None or not self._speaking:
                continue
            self._silence_s += hop_s
            if not self._ended_speech and self._silence_s >= MIN_SILENCE_S - 1e-9:
                self._ended_speech = True
                events.append(VadEvent("speech_end", round(self._last_speech_s, 3)))
            if self._ended_speech and self._turn_over(hop_s):
                self.turn_ended = True
                events.append(VadEvent("turn_end", round(self._t, 3)))
        return events


@dataclass(frozen=True)
class Segment:
    """The first turn in a recording (times in seconds; None when not found)."""

    speech_start: float | None
    speech_end: float | None
    turn_end: float | None
    events: tuple[VadEvent, ...]

    @property
    def endpoint_wait_s(self) -> float | None:
        if self.turn_end is None or self.speech_end is None:
            return None
        return round(self.turn_end - self.speech_end, 3)


def first_turn(turns: TurnDetector, audio: Audio, frame_s: float = 0.02) -> Segment:
    """Feed ``audio`` in frames until the first turn ends (or the audio does)."""
    turns.reset()
    audio = resample(audio, IN_RATE) if audio.rate != IN_RATE else audio
    size = round(frame_s * IN_RATE)
    events: list[VadEvent] = []
    for start in range(0, len(audio.samples), size):
        events += turns.feed(Audio(audio.samples[start : start + size], IN_RATE))
        if turns.turn_ended:
            break

    def first(kind: str) -> float | None:
        return next((e.at_s for e in events if e.kind == kind), None)

    return Segment(first("speech_start"), first("speech_end"), first("turn_end"), tuple(events))
