"""Fakes for CI: a tone "voice" that a fake recognizer can read back.

CI never downloads a model. ``ToneSynthesizer`` turns text into audio that carries the text
(each UTF-8 byte as two 10 ms tones, one per nibble, on exact FFT bins, after a 30 ms
pilot tone), and ``ToneRecognizer`` decodes it, so the whole chain (mixing, VAD, ASR,
intent, answer, TTS, round trip, scoring, report) runs for real on audio.

``ToneRecognizer`` then substitutes a seeded share of the words (``error_rate``), the way
a real recognizer mishears, so the metrics have errors to count. Decoding survives
resampling and moderate noise; at low SNR it fails like a real model would, with garbled
text.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Callable, Iterator
from typing import Final

import numpy as np

from noticewise.speech.audio import resample
from noticewise.speech.numbers import Lang
from noticewise.speech.schema import IN_RATE, OUT_RATE, Audio, Transcript, Word
from noticewise.speech.tts import split_sentences

SEGMENT_S: Final = 0.01
BASE_BIN: Final = 5  # nibble n is bin 5 + n of a 10 ms window: 500 to 2000 Hz
PILOT_BIN: Final = 25  # 2500 Hz
PILOT_SEGMENTS: Final = 3
AMPLITUDE: Final = 0.3
GAP_S: Final = 0.05
MIN_PEAK: Final = 0.1  # of a full-scale tone's bin magnitude
ALIGN: Final = 0.95
SWAP_WORDS: Final = ("the", "a", "of", "uh", "and", "de", "el", "la")
RUNAWAY_REPEATS: Final = 6


def _seed(*parts: object) -> int:
    return int(hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def _tone(bin_index: int, rate: int) -> np.ndarray:
    n = round(SEGMENT_S * rate)
    t = np.arange(n) / rate
    return AMPLITUDE * np.sin(2 * np.pi * (bin_index / SEGMENT_S) * t)


def encode(text: str, rate: int = OUT_RATE) -> Audio:
    parts = [_tone(PILOT_BIN, rate) for _ in range(PILOT_SEGMENTS)]
    for byte in text.encode("utf-8"):
        parts.append(_tone(BASE_BIN + (byte >> 4), rate))
        parts.append(_tone(BASE_BIN + (byte & 0xF), rate))
    return Audio(np.concatenate(parts).astype(np.float32), rate)


def _peak(x: np.ndarray, pos: int, n: int) -> tuple[int, float]:
    spectrum = np.abs(np.fft.rfft(x[pos : pos + n]))
    k = int(np.argmax(spectrum))
    return k, float(spectrum[k])


def _find_pilot(x: np.ndarray, pos: int, n: int) -> int | None:
    floor = n * AMPLITUDE * MIN_PEAK
    for i in range(pos, len(x) - n + 1, n // 4):
        k, mag = _peak(x, i, n)
        if k == PILOT_BIN and mag >= floor:
            powers = [_peak_at(x, i + s, n, PILOT_BIN) for s in range(0, n, 4)]
            top = max(powers)
            return i + 4 * next(j for j, p in enumerate(powers) if p >= ALIGN * top)
    return None


def _peak_at(x: np.ndarray, pos: int, n: int, k: int) -> float:
    seg = x[pos : pos + n]
    return float(np.abs(np.fft.rfft(seg))[k]) if len(seg) == n else 0.0


def decode(audio: Audio) -> str:
    """The text carried by ``encode`` audio (bursts joined by spaces), or "" when none."""
    x = resample(audio, IN_RATE).samples if audio.rate != IN_RATE else audio.samples
    n = round(SEGMENT_S * IN_RATE)
    floor = n * AMPLITUDE * MIN_PEAK
    texts: list[str] = []
    pos = 0
    while (start := _find_pilot(x, pos, n)) is not None:
        p = start
        while p + n <= len(x) and _peak(x, p, n)[0] == PILOT_BIN:
            p += n
        nibbles: list[int] = []
        while p + n <= len(x):
            k, mag = _peak(x, p, n)
            if not BASE_BIN <= k < BASE_BIN + 16 or mag < floor:
                break
            nibbles.append(k - BASE_BIN)
            p += n
        data = bytes((nibbles[i] << 4) | nibbles[i + 1] for i in range(0, len(nibbles) - 1, 2))
        texts.append(data.decode("utf-8", errors="replace"))
        pos = p + n // 4
    return " ".join(t for t in texts if t)


class ToneSynthesizer:
    """The fake TTS: one tone-coded chunk per sentence, with a short gap between.

    ``runaway(sentence, seed)`` makes it run away like a sampling TTS can: the sentence is
    coded ``RUNAWAY_REPEATS`` times over (more words than the text). ``max_seconds`` cuts
    the output, as a real model's token cap does.
    """

    name = "tone_tts"
    rate = OUT_RATE

    def __init__(self, runaway: Callable[[str, int | None], bool] | None = None) -> None:
        self.runaway = runaway

    def synthesize(
        self,
        text: str,
        lang: Lang,
        voice: str | None = None,
        *,
        max_seconds: float | None = None,
        seed: int | None = None,
    ) -> Iterator[Audio]:
        del lang, voice
        for sentence in split_sentences(text):
            repeats = RUNAWAY_REPEATS if self.runaway and self.runaway(sentence, seed) else 1
            audio = encode(" ".join([sentence] * repeats)).concat(Audio.silence(GAP_S, OUT_RATE))
            if max_seconds is not None:
                audio = Audio(audio.samples[: round(max_seconds * audio.rate)], audio.rate)
            yield audio


class ToneRecognizer:
    """The fake ASR: decodes tone audio, then mishears a seeded share of its words."""

    def __init__(self, error_rate: float = 0.0, name: str = "tone_asr") -> None:
        self.error_rate = error_rate
        self.name = name

    def transcribe(self, audio: Audio, lang: Lang) -> Transcript:
        text = decode(audio)
        words = text.split()
        rng = random.Random(_seed(self.name, text))  # noqa: S311 - test data
        out: list[Word] = []
        for w in words:
            if rng.random() < self.error_rate:
                out.append(
                    Word(rng.choice(SWAP_WORDS), probability=round(rng.uniform(0.2, 0.7), 3))
                )
            else:
                out.append(Word(w, probability=0.97))
        return Transcript(" ".join(w.text for w in out), lang, words=tuple(out))
