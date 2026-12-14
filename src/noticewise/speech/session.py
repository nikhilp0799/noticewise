"""The streaming voice session (plan section 6), in process, ready for a transport in Step 13.

Client events: ``session.start``, ``audio.in`` (16 kHz PCM16 frames), ``turn.end``
(push-to-talk release), ``barge_in`` and ``session.end``. Server events: ``vad``,
``transcript`` (partial or final), ``answer.text``, ``audio.out`` (24 kHz PCM16 chunks),
``turn.done`` with the timings, and ``error``. Every event has a JSON envelope
(``to_json``); audio events carry their PCM bytes beside it, the way a WebRTC data channel
and audio track would.

States: ``idle -> listening -> thinking -> speaking -> idle``. ``barge_in`` while speaking
drops the rest of the reply and goes back to listening. If the TTS runs away on every
attempt (``tts.GuardedSynthesizer``), the audio stops, an ``error`` with code
``tts_fallback`` says the answer is shown as text (``answer.text`` already carries it), and
``turn.done`` records ``tts_fallback``.

**Only a final transcript reaches the intent step.** Partial transcripts re-decode the
growing buffer every ``partial_every_s`` and report the prefix two passes agree on
("local agreement"); they are shown, timed, and never answered.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal

import numpy as np

from noticewise.speech.answers import NoticeQuestion
from noticewise.speech.asr import Recognizer
from noticewise.speech.audio import from_pcm16, resample, to_pcm16
from noticewise.speech.cascade import reply_for
from noticewise.speech.intent import IntentModel
from noticewise.speech.numbers import Lang
from noticewise.speech.schema import FRAME_MS, IN_RATE, OUT_RATE, UNCLEAR, Audio, Intent
from noticewise.speech.tts import Synthesizer, TtsRunawayError
from noticewise.speech.vad import TurnDetector

State = Literal["idle", "listening", "thinking", "speaking"]
PARTIAL_EVERY_S: Final = 0.5
PAD_S: Final = 0.2
TTS_FALLBACK: Final = "tts_fallback"


# ------------------------------------------------------------------------- events


@dataclass(frozen=True)
class SessionStart:
    session_id: str
    language: str
    notice_id: str
    sample_rate_in: int = IN_RATE
    type: str = "session.start"


@dataclass(frozen=True)
class AudioIn:
    seq: int
    capture_ms: int
    pcm: bytes
    type: str = "audio.in"


@dataclass(frozen=True)
class TurnEnd:
    type: str = "turn.end"


@dataclass(frozen=True)
class BargeIn:
    type: str = "barge_in"


@dataclass(frozen=True)
class SessionEnd:
    type: str = "session.end"


ClientEvent = SessionStart | AudioIn | TurnEnd | BargeIn | SessionEnd


@dataclass(frozen=True)
class VadMsg:
    state: Literal["speech_start", "speech_end"]
    at_ms: int
    type: str = "vad"


@dataclass(frozen=True)
class TranscriptMsg:
    text: str
    final: bool
    stable_prefix_chars: int
    at_ms: int
    type: str = "transcript"


@dataclass(frozen=True)
class AnswerText:
    delta: str
    final: bool
    type: str = "answer.text"


@dataclass(frozen=True)
class AudioOut:
    seq: int
    pcm: bytes
    type: str = "audio.out"


@dataclass(frozen=True)
class TurnDone:
    timings: dict[str, Any]
    question_type: str
    barged_in: bool = False
    type: str = "turn.done"


@dataclass(frozen=True)
class ErrorMsg:
    code: str
    message: str
    type: str = "error"


ServerEvent = VadMsg | TranscriptMsg | AnswerText | AudioOut | TurnDone | ErrorMsg


def to_json(event: ClientEvent | ServerEvent) -> dict[str, Any]:
    """The JSON envelope of an event; PCM bytes are replaced by their length."""
    out: dict[str, Any] = {}
    for k, v in event.__dict__.items():
        out["pcm_bytes" if k == "pcm" else k] = len(v) if k == "pcm" else v
    return out


def stable_prefix(previous: str, current: str) -> str:
    """The words two successive partial transcripts agree on, from the start."""
    agreed = []
    for a, b in zip(previous.split(), current.split(), strict=False):
        if a != b:
            break
        agreed.append(a)
    return " ".join(agreed)


# ------------------------------------------------------------------------- session


@dataclass
class Session:
    turns: TurnDetector
    recognizer: Recognizer
    intent: IntentModel
    synthesizer: Synthesizer
    questions: Sequence[NoticeQuestion]
    documents: Sequence[str]
    lang: Lang
    voice: str | None = None
    verbalize: bool = True
    partial_every_s: float = PARTIAL_EVERY_S
    state: State = "idle"
    history: list[State] = field(default_factory=list)
    intent_inputs: list[tuple[str, bool]] = field(default_factory=list)  # (text, final)
    _audio: list[np.ndarray] = field(default_factory=list)
    _heard_s: float = 0.0
    _speech_start_s: float | None = None
    _speech_end_s: float | None = None
    _next_partial_s: float = 0.0
    _last_partial: str = ""
    _speaking: asyncio.Task[None] | None = None
    _out: asyncio.Queue[ServerEvent | None] | None = None
    _seq: int = 0
    _turn: tuple[dict[str, Any], str] | None = None

    def _set(self, state: State) -> None:
        self.state = state
        self.history.append(state)

    async def _emit(self, event: ServerEvent) -> None:
        if self._out is not None:
            await self._out.put(event)

    def _buffer(self) -> Audio:
        samples = np.concatenate(self._audio) if self._audio else np.zeros(0, np.float32)
        start = max(0.0, (self._speech_start_s or 0.0) - PAD_S)
        return Audio(samples[round(start * IN_RATE) :].astype(np.float32), IN_RATE)

    def _reset_turn(self) -> None:
        self.turns.reset()
        self._audio = []
        self._heard_s = 0.0
        self._speech_start_s = self._speech_end_s = None
        self._next_partial_s = 0.0
        self._last_partial = ""

    async def _on_audio(self, event: AudioIn, rate: int) -> None:
        if self.state in ("thinking", "speaking"):
            return  # half duplex: barge_in is how a person interrupts
        chunk = from_pcm16(event.pcm, rate)
        if rate != IN_RATE:
            chunk = resample(chunk, IN_RATE)
        self._audio.append(chunk.samples)
        self._heard_s += chunk.seconds
        for vad in self.turns.feed(chunk):
            if vad.kind == "speech_start":
                self._speech_start_s = vad.at_s
                self._next_partial_s = vad.at_s + self.partial_every_s
                self._set("listening")
                await self._emit(VadMsg("speech_start", round(vad.at_s * 1000)))
            elif vad.kind == "speech_end":
                self._speech_end_s = vad.at_s
                await self._emit(VadMsg("speech_end", round(vad.at_s * 1000)))
            else:
                await self._finish_turn(endpoint_wait=vad.at_s - (self._speech_end_s or vad.at_s))
                return
        if self.state == "listening" and self._heard_s >= self._next_partial_s:
            self._next_partial_s = self._heard_s + self.partial_every_s
            partial = self.recognizer.transcribe(self._buffer(), self.lang).text
            agreed = stable_prefix(self._last_partial, partial)
            self._last_partial = partial
            await self._emit(
                TranscriptMsg(partial, False, len(agreed), round(self._heard_s * 1000))
            )

    async def _finish_turn(self, endpoint_wait: float) -> None:
        if self._speech_start_s is None:
            self._reset_turn()
            return
        self._set("thinking")
        t0 = time.perf_counter()
        transcript = self.recognizer.transcribe(self._buffer(), self.lang)
        asr_s = time.perf_counter() - t0
        await self._emit(
            TranscriptMsg(transcript.text, True, len(transcript.text), round(self._heard_s * 1000))
        )
        t1 = time.perf_counter()
        if transcript.text.strip():
            self.intent_inputs.append((transcript.text, True))
            intent = self.intent.classify(transcript.text, self.documents, self.lang)
        else:
            intent = Intent(UNCLEAR)
        intent_s = time.perf_counter() - t1
        question, reply = reply_for(intent, self.questions, self.lang, verbalize=self.verbalize)
        await self._emit(AnswerText(reply, True))
        self._reset_turn()
        self._set("speaking")
        timings: dict[str, Any] = {
            "endpoint_ms": round(endpoint_wait * 1000),
            "asr_ms": round(asr_s * 1000),
            "intent_ms": round(intent_s * 1000),
            "first_audio_ms": None,
        }
        qtype = intent.question_type if question is not None or intent.unclear else "not_on_notice"
        self._turn = (timings, qtype)
        self._speaking = asyncio.create_task(self._speak(reply, timings, qtype, t0))

    async def _speak(self, reply: str, timings: dict[str, Any], qtype: str, started: float) -> None:
        self._turn = (timings, qtype)
        try:
            for chunk in self.synthesizer.synthesize(reply, self.lang, self.voice):
                if timings.get("first_audio_ms") is None:
                    timings["first_audio_ms"] = round(
                        (time.perf_counter() - started) * 1000 + timings["endpoint_ms"]
                    )
                self._seq += 1
                await self._emit(AudioOut(self._seq, to_pcm16(resample(chunk, OUT_RATE))))
                await asyncio.sleep(0)  # let a barge_in through between chunks
        except TtsRunawayError as exc:
            # The reply already went out as answer.text: the client shows it instead.
            timings["tts_fallback"] = True
            await self._emit(ErrorMsg(TTS_FALLBACK, f"{exc}; the answer is shown as text"))
        self._turn = None
        await self._emit(TurnDone(dict(timings), qtype))
        self._set("idle")

    async def _barge_in(self) -> None:
        task = self._speaking
        if self.state != "speaking" or task is None or task.done():
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        if self._turn is not None:  # cancelled before or while speaking: close the turn
            timings, qtype = self._turn
            self._turn = None
            await self._emit(TurnDone(dict(timings), qtype, barged_in=True))
        self._reset_turn()
        self._set("listening")

    async def run(self, inbox: AsyncIterator[ClientEvent]) -> AsyncIterator[ServerEvent]:
        """Server events for the client events in ``inbox``, until ``session.end``."""
        self._out = asyncio.Queue()
        out = self._out
        self._set("idle")

        async def reader() -> None:
            rate = IN_RATE
            try:
                async for event in inbox:
                    if isinstance(event, SessionStart):
                        rate = event.sample_rate_in
                        if event.language != self.lang:
                            await self._emit(
                                ErrorMsg(
                                    "language", f"session is {self.lang}, not {event.language}"
                                )
                            )
                    elif isinstance(event, AudioIn):
                        await self._on_audio(event, rate)
                    elif isinstance(event, TurnEnd):
                        if self.state == "listening":
                            await self._finish_turn(endpoint_wait=0.0)
                    elif isinstance(event, BargeIn):
                        await self._barge_in()
                    else:
                        break
                if self._speaking is not None and not self._speaking.done():
                    await self._speaking
            finally:
                await out.put(None)

        task = asyncio.create_task(reader())
        while (event := await out.get()) is not None:
            yield event
        await task


# ------------------------------------------------------------------------- test client


async def wav_client(
    audio: Audio,
    *,
    session_id: str = "test",
    lang: str = "en",
    notice_id: str = "",
    tail_silence_s: float = 1.0,
    push_to_talk: bool = False,
) -> AsyncIterator[ClientEvent]:
    """A client that streams ``audio`` in 20 ms frames, then silence, then ends."""
    yield SessionStart(session_id, lang, notice_id)
    audio = resample(audio, IN_RATE) if audio.rate != IN_RATE else audio
    full = audio.concat(Audio.silence(tail_silence_s, IN_RATE))
    size = IN_RATE * FRAME_MS // 1000
    for seq, start in enumerate(range(0, len(full.samples), size)):
        frame = Audio(full.samples[start : start + size], IN_RATE)
        yield AudioIn(seq, seq * FRAME_MS, to_pcm16(frame))
    if push_to_talk:
        yield TurnEnd()
    yield SessionEnd()
