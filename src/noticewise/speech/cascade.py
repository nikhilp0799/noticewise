"""The cascade turn: end of turn, ASR, intent, answer from ground truth, TTS (plan section 2).

``run_turn`` processes one recorded question offline and times each stage. The end-of-turn
wait is audio time (how long the rule waited after the person stopped); the other stages
are measured compute time, so ``first_audio_s`` is the time from the end of speech to the
first output sample a live session would see, on this machine.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from noticewise.speech.answers import (
    TEMPLATES,
    NoticeQuestion,
    find_question,
    spoken_answer,
)
from noticewise.speech.asr import Recognizer
from noticewise.speech.audio import resample
from noticewise.speech.intent import IntentModel
from noticewise.speech.numbers import Lang
from noticewise.speech.schema import OUT_RATE, UNCLEAR, Audio, Intent, Transcript
from noticewise.speech.tts import Synthesizer
from noticewise.speech.vad import Segment, TurnDetector, first_turn

PAD_S = 0.2  # audio kept before the detected speech start


@dataclass
class Cascade:
    turns: TurnDetector
    recognizer: Recognizer
    intent: IntentModel
    synthesizer: Synthesizer
    voice: str | None = None
    verbalize: bool = True


@dataclass(frozen=True)
class Timings:
    endpoint_wait_s: float | None
    asr_s: float
    intent_s: float
    tts_first_s: float | None
    tts_total_s: float
    output_s: float

    @property
    def first_audio_s(self) -> float | None:
        if self.tts_first_s is None:
            return None
        return round(
            (self.endpoint_wait_s or 0.0) + self.asr_s + self.intent_s + self.tts_first_s, 3
        )

    def to_json(self) -> dict[str, float | None]:
        return {
            "endpoint_wait_s": self.endpoint_wait_s,
            "asr_s": self.asr_s,
            "intent_s": self.intent_s,
            "tts_first_s": self.tts_first_s,
            "tts_total_s": self.tts_total_s,
            "output_s": self.output_s,
            "first_audio_s": self.first_audio_s,
        }


@dataclass(frozen=True)
class TurnResult:
    transcript: Transcript
    intent: Intent
    question: NoticeQuestion | None
    reply: str
    audio: Audio
    segment: Segment
    timings: Timings


def reply_for(
    intent: Intent, questions: Sequence[NoticeQuestion], lang: Lang, *, verbalize: bool = True
) -> tuple[NoticeQuestion | None, str]:
    """(the question answered, the reply text). Unclear: ask again; a question type this
    notice does not have: say it is not on the notice."""
    if intent.unclear:
        return None, spoken_answer(None, lang)
    q = find_question(list(questions), intent.question_type, intent.document)
    if q is None:
        return None, TEMPLATES[lang]["not_on_notice"]
    return q, spoken_answer(q, lang, verbalize=verbalize)


def speak(
    synthesizer: Synthesizer, text: str, lang: Lang, voice: str | None
) -> tuple[Audio, float | None, float]:
    """(audio at 24 kHz, seconds to the first chunk, seconds in total)."""
    started = time.perf_counter()
    first: float | None = None
    parts: list[np.ndarray] = []
    for chunk in synthesizer.synthesize(text, lang, voice):
        if first is None:
            first = time.perf_counter() - started
        parts.append(resample(chunk, OUT_RATE).samples)
    total = time.perf_counter() - started
    samples = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
    return Audio(samples.astype(np.float32), OUT_RATE), first, total


def run_turn(
    cascade: Cascade,
    audio: Audio,
    questions: Sequence[NoticeQuestion],
    documents: Sequence[str],
    lang: Lang,
) -> TurnResult:
    segment = first_turn(cascade.turns, audio)
    start = max(0.0, (segment.speech_start or 0.0) - PAD_S)
    end = segment.turn_end if segment.turn_end is not None else audio.seconds
    clip = Audio(audio.samples[round(start * audio.rate) : round(end * audio.rate)], audio.rate)
    t0 = time.perf_counter()
    transcript = cascade.recognizer.transcribe(clip, lang)
    asr_s = time.perf_counter() - t0
    t1 = time.perf_counter()
    intent = (
        cascade.intent.classify(transcript.text, documents, lang)
        if transcript.text.strip()
        else Intent(UNCLEAR)
    )
    intent_s = time.perf_counter() - t1
    question, reply = reply_for(intent, questions, lang, verbalize=cascade.verbalize)
    out, first, total = speak(cascade.synthesizer, reply, lang, cascade.voice)
    timings = Timings(
        endpoint_wait_s=segment.endpoint_wait_s,
        asr_s=round(asr_s, 4),
        intent_s=round(intent_s, 4),
        tts_first_s=None if first is None else round(first, 4),
        tts_total_s=round(total, 4),
        output_s=round(out.seconds, 3),
    )
    return TurnResult(transcript, intent, question, reply, out, segment, timings)
