"""Evaluation runs: ASR over conditions, the cascade's answers, the end-to-end answers and
the TTS round trip. Every model output is cached by content key (``JsonCache``), so a
rescore never reruns a model.

- ``run_asr``: each condition (an utterance under clean or noisy audio) through the
  end-of-turn rule (questions and entity sentences only; read speech is transcribed whole)
  and one recognizer; WER and CER counts, the transcript confidence and, for entity
  sentences, the entity outcome.
- ``add_cascade_answers``: intent on each question transcript, the reply from ground truth,
  and the reply scored (``score_answer``).
- ``run_e2e``: the end-to-end model on each question condition, its text scored the same way.
- ``run_roundtrip``: answer texts through the guarded TTS and two ASR judges, each scored.
  The judges are strict: a value with words the TTS added inside its number phrase is
  ``unparseable``, and for verbalised answers every extra word a judge hears is counted
  (``TripRow.extra_words``); an answer survives only if both judges heard the true value,
  they did not both hear extra words, and the TTS did not fall back to text.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Final

import numpy as np

from noticewise.data.schema import Notice
from noticewise.evals.cache import JsonCache
from noticewise.speech.answers import NoticeQuestion, find_question, spoken_answer
from noticewise.speech.asr import Recognizer
from noticewise.speech.audio import read_wav, write_wav
from noticewise.speech.cascade import Spoken, reply_for, speak
from noticewise.speech.config import SpeechConfig
from noticewise.speech.data.build import load_condition
from noticewise.speech.data.corpus import Condition, NoiseFile, Utterance
from noticewise.speech.data.truth import documents_of, facts_text, notice_questions
from noticewise.speech.e2e import AudioAnswerer
from noticewise.speech.evals.score import error_counts, extra_words, score_answer
from noticewise.speech.intent import IntentModel
from noticewise.speech.itn import score_entity
from noticewise.speech.numbers import Lang, as_lang
from noticewise.speech.schema import IN_RATE, UNCLEAR, Audio, Intent, Transcript, Word
from noticewise.speech.tts import (
    GuardedSynthesizer,
    RunawayLimits,
    SentenceCheck,
    Synthesizer,
)
from noticewise.speech.vad import SpeechDetector, TurnDetector, TurnModel, first_turn
from noticewise.vision.runtime import runtime_versions

RUNTIME_PACKAGES: Final = ("mlx", "mlx-audio", "mlx-lm", "llguidance")
TURN_SETS: Final = frozenset({"questions", "entities"})
TAIL_SILENCE_S: Final = 1.0  # after a prompt, so the end-of-turn rule can fire


@dataclass
class Toolkit:
    """How a run gets its models; the real one loads MLX models, the test one fakes."""

    recognizer: Callable[[str, bool], Recognizer]  # (model key, detect language)
    synthesizer: Callable[[str], Synthesizer]
    intent: Callable[[str], IntentModel]
    detector: Callable[[], SpeechDetector]
    turn_model: Callable[[], TurnModel | None]
    answerer: Callable[[str], AudioAnswerer]
    model_ids: Callable[[str], str]  # key -> "repo@revision" (or the fake's name)


@dataclass
class Row:
    """One condition through one system (fields that do not apply stay None)."""

    design: str
    system: str
    cond_id: str
    utt_id: str
    set: str
    source: str
    speaker: str
    split: str
    language: str
    category: str
    snr_db: float | None
    measured_snr_db: float | None
    hypothesis: str
    confidence: float | None
    word_errors: int
    ref_words: int
    char_errors: int
    ref_chars: int
    asr_s: float | None
    audio_s: float
    endpoint_wait_s: float | None = None
    detected_language: str | None = None
    speaker_overlap_unknown: bool = False
    notice_id: str | None = None
    qtype: str | None = None
    document: str | None = None
    answerable: bool | None = None
    entity_kind: str | None = None
    style: str | None = None
    entity_outcome: str | None = None
    entity_heard: tuple[str, ...] = ()
    intent_type: str | None = None
    intent_document: str | None = None
    intent_ok: bool | None = None
    reply: str | None = None
    answer_outcome: str | None = None
    answer_heard: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Row:
        data = dict(data)
        data["entity_heard"] = tuple(data.get("entity_heard", ()))
        data["answer_heard"] = tuple(data.get("answer_heard", ()))
        return cls(**data)


@dataclass
class TripRow:
    """One spoken answer through the guarded TTS and two judges.

    ``extra_words``: per judge, words heard that the text did not have (verbalised answers
    only; None otherwise). ``checks``: the guard's record of each sentence.
    ``tts_fallback``: the TTS ran away on every attempt, so the answer went out as text and
    the judges had nothing to hear.
    """

    design: str
    tts: str
    verbalized: bool
    notice_id: str
    split: str
    language: str
    qtype: str
    document: str | None
    kind: str
    text: str
    judges: tuple[str, str]
    transcripts: tuple[str, str]
    outcomes: tuple[str, str]
    tts_s: float | None = None
    audio_s: float = 0.0
    extra_words: tuple[int, int] | None = None
    checks: tuple[dict[str, Any], ...] = ()
    tts_fallback: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def agree(self) -> bool:
        return self.outcomes[0] == self.outcomes[1]

    @property
    def extra_words_heard(self) -> bool:
        """Both judges heard words the TTS was not given: a TTS defect, counted."""
        return self.extra_words is not None and min(self.extra_words) > 0

    @property
    def runaway(self) -> bool:
        """A sentence's first attempt ran over the guard's limit (retried or not)."""
        return any(c["runaway"] for c in self.checks)

    @property
    def survived(self) -> bool:
        return (
            self.outcomes == ("correct", "correct")
            and not self.extra_words_heard
            and not self.tts_fallback
        )

    @property
    def dangerous(self) -> bool:
        """Both judges heard a different value: a wrong value came out of the speaker."""
        return self.outcomes == ("wrong", "wrong")

    def to_json(self) -> dict[str, Any]:
        out = asdict(self)
        for name in DERIVED:
            out[name] = getattr(self, name)
        return out

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> TripRow:
        data = {k: v for k, v in data.items() if k not in DERIVED}
        for k in ("judges", "transcripts", "outcomes"):
            data[k] = tuple(data[k])
        if data.get("extra_words") is not None:
            data["extra_words"] = tuple(data["extra_words"])
        data["checks"] = tuple(data.get("checks", ()))
        return cls(**data)


DERIVED: Final = ("agree", "survived", "dangerous", "extra_words_heard", "runaway")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _transcript_json(t: Transcript, latency_s: float | None) -> dict[str, Any]:
    return {
        "text": t.text,
        "words": [asdict(w) for w in t.words],
        "detected_language": t.detected_language,
        "latency_s": latency_s,
    }


def _transcript_from(data: dict[str, Any], lang: str) -> Transcript:
    words = tuple(Word(**w) for w in data.get("words", ()))
    return Transcript(
        data["text"], lang, words=words, detected_language=data.get("detected_language")
    )


def transcribe_cached(
    cache: JsonCache,
    recognizer: Recognizer,
    model_id: str,
    audio: Audio,
    lang: Lang,
    extra: dict[str, Any],
) -> tuple[Transcript, float | None]:
    parts = {
        "kind": "asr",
        "model": model_id,
        "runtime": runtime_versions(RUNTIME_PACKAGES),
        "audio": _sha(np.asarray(audio.samples, dtype=np.float32).tobytes()),
        "rate": audio.rate,
        "lang": lang,
        **extra,
    }

    def compute() -> dict[str, Any]:
        import time

        started = time.perf_counter()
        t = recognizer.transcribe(audio, lang)
        return _transcript_json(t, round(time.perf_counter() - started, 4))

    _, record, _ = cache.get_or_compute(parts, compute)
    return _transcript_from(record, lang), record.get("latency_s")


def _questions(notices: dict[str, Notice]) -> dict[str, list[NoticeQuestion]]:
    return {n: notice_questions(notice) for n, notice in notices.items()}


def truth_question(
    questions: dict[str, list[NoticeQuestion]], u: Utterance | Row
) -> NoticeQuestion | None:
    if u.notice_id is None or u.qtype is None:
        return None
    return find_question(questions[u.notice_id], u.qtype, u.document)


# ------------------------------------------------------------------------- ASR


def run_asr(
    cfg: SpeechConfig,
    toolkit: Toolkit,
    cache: JsonCache,
    *,
    asr_key: str,
    end_of_turn: str,
    utterances: Sequence[Utterance],
    conditions: Iterable[Condition],
    noise: dict[str, NoiseFile],
    detect_language: bool = False,
    design: str = "cascade",
    progress: Callable[[int], None] | None = None,
) -> list[Row]:
    by_id = {u.utt_id: u for u in utterances}
    recognizer = toolkit.recognizer(asr_key, detect_language)
    model_id = toolkit.model_ids(asr_key)
    noise_audio: dict[str, Audio] = {}
    rows: list[Row] = []
    for i, cond in enumerate(conditions):
        u = by_id.get(cond.utt_id)
        if u is None:
            continue
        audio, measured = load_condition(cfg, u, cond, noise, noise_audio)
        wait: float | None = None
        extra: dict[str, Any] = {
            "detect_language": detect_language,
            "options": cfg.models[asr_key].options if asr_key in cfg.models else {},
        }
        if u.set in TURN_SETS:
            padded = audio.concat(Audio.silence(TAIL_SILENCE_S, IN_RATE))
            turns = TurnDetector(toolkit.detector(), end_of_turn, toolkit.turn_model())
            seg = first_turn(turns, padded)
            start = max(0.0, (seg.speech_start or 0.0) - 0.2)
            end = seg.turn_end if seg.turn_end is not None else padded.seconds
            audio = Audio(padded.samples[round(start * IN_RATE) : round(end * IN_RATE)], IN_RATE)
            wait = seg.endpoint_wait_s
        transcript, latency = transcribe_cached(
            cache, recognizer, model_id, audio, as_lang(u.language), extra
        )
        counts = error_counts(u.text, transcript.text, as_lang(u.language))
        row = Row(
            design=design,
            system=f"{asr_key}+{end_of_turn}" + ("+auto_language" if detect_language else ""),
            cond_id=cond.cond_id,
            utt_id=u.utt_id,
            set=u.set,
            source=u.source,
            speaker=f"{u.source}:{u.speaker}",
            split=u.split,
            language=u.language,
            category=cond.category,
            snr_db=cond.snr_db,
            measured_snr_db=measured,
            hypothesis=transcript.text,
            confidence=transcript.confidence,
            word_errors=counts.word_errors,
            ref_words=counts.ref_words,
            char_errors=counts.char_errors,
            ref_chars=counts.ref_chars,
            asr_s=latency,
            audio_s=round(audio.seconds, 3),
            endpoint_wait_s=wait,
            detected_language=transcript.detected_language,
            speaker_overlap_unknown=u.speaker_overlap_unknown,
            notice_id=u.notice_id,
            qtype=u.qtype,
            document=u.document,
            answerable=u.answerable,
            entity_kind=u.entity_kind,
            style=u.style,
        )
        if u.entity_kind is not None and u.entity_value is not None:
            es = score_entity(
                u.entity_kind,
                u.entity_value,
                transcript.text,
                as_lang(u.language),
                year_said=u.year_said,
            )
            row.entity_outcome, row.entity_heard = es.outcome, es.heard
        rows.append(row)
        if progress is not None:
            progress(i)
    return rows


# ------------------------------------------------------------------------- cascade answers


def classify_cached(
    cache: JsonCache, model: IntentModel, model_id: str, text: str, docs: Sequence[str], lang: Lang
) -> Intent:
    if not text.strip():
        return Intent(UNCLEAR)
    parts = {
        "kind": "intent",
        "model": model_id,
        "text": text,
        "documents": list(docs),
        "lang": lang,
    }

    def compute() -> dict[str, Any]:
        it = model.classify(text, docs, lang)
        return {
            "question_type": it.question_type,
            "document": it.document,
            "raw": it.raw,
            "confidence": it.confidence,
        }

    _, rec, _ = cache.get_or_compute(parts, compute)
    return Intent(
        rec["question_type"], rec["document"], raw=rec["raw"], confidence=rec["confidence"]
    )


def add_cascade_answers(
    rows: Sequence[Row],
    toolkit: Toolkit,
    cache: JsonCache,
    *,
    intent_key: str,
    notices: dict[str, Notice],
) -> list[Row]:
    model = toolkit.intent(intent_key)
    model_id = toolkit.model_ids(intent_key)
    questions = _questions(notices)
    out = []
    for r in rows:
        if r.set != "questions" or r.notice_id is None:
            out.append(r)
            continue
        lang = as_lang(r.language)
        docs = documents_of(notices[r.notice_id])
        intent = classify_cached(cache, model, model_id, r.hypothesis, docs, lang)
        _, reply = reply_for(intent, questions[r.notice_id], lang)
        truth = truth_question(questions, r)
        scored = score_answer(truth, reply, lang) if truth is not None else None
        out.append(
            replace(
                r,
                intent_type=intent.question_type,
                intent_document=intent.document,
                intent_ok=intent.question_type == r.qtype
                and (r.qtype != "item_deadline" or intent.document == r.document),
                reply=reply,
                answer_outcome=None if scored is None else scored.outcome,
                answer_heard=() if scored is None else scored.heard,
            )
        )
    return out


# ------------------------------------------------------------------------- end to end


def run_e2e(
    cfg: SpeechConfig,
    toolkit: Toolkit,
    cache: JsonCache,
    *,
    utterances: Sequence[Utterance],
    conditions: Iterable[Condition],
    noise: dict[str, NoiseFile],
    notices: dict[str, Notice],
) -> list[Row]:
    key = cfg.e2e.model
    model = toolkit.answerer(key)
    model_id = toolkit.model_ids(key)
    questions = _questions(notices)
    by_id = {u.utt_id: u for u in utterances if u.set == "questions"}
    noise_audio: dict[str, Audio] = {}
    rows = []
    for cond in conditions:
        u = by_id.get(cond.utt_id)
        if u is None or u.notice_id is None:
            continue
        lang = as_lang(u.language)
        audio, measured = load_condition(cfg, u, cond, noise, noise_audio)
        facts = facts_text(notices[u.notice_id])
        instruction = cfg.e2e.instruction[lang]
        parts = {
            "kind": "e2e",
            "model": model_id,
            "runtime": runtime_versions(RUNTIME_PACKAGES),
            "audio": _sha(np.asarray(audio.samples, dtype=np.float32).tobytes()),
            "facts": facts,
            "instruction": instruction,
        }

        def compute(
            audio: Audio = audio,
            facts: str = facts,
            instruction: str = instruction,
            lang: Lang = lang,
        ) -> dict[str, Any]:
            import time

            started = time.perf_counter()
            text = model.answer(audio, facts, instruction, lang)
            return {"text": text, "latency_s": round(time.perf_counter() - started, 4)}

        _, rec, _ = cache.get_or_compute(parts, compute)
        truth = truth_question(questions, u)
        scored = score_answer(truth, rec["text"], lang) if truth is not None else None
        rows.append(
            Row(
                design="e2e",
                system=key,
                cond_id=cond.cond_id,
                utt_id=u.utt_id,
                set=u.set,
                source=u.source,
                speaker=f"{u.source}:{u.speaker}",
                split=u.split,
                language=u.language,
                category=cond.category,
                snr_db=cond.snr_db,
                measured_snr_db=measured,
                hypothesis="",
                confidence=None,
                word_errors=0,
                ref_words=0,
                char_errors=0,
                ref_chars=0,
                asr_s=rec.get("latency_s"),
                audio_s=round(audio.seconds, 3),
                notice_id=u.notice_id,
                qtype=u.qtype,
                document=u.document,
                answerable=u.answerable,
                reply=rec["text"],
                answer_outcome=None if scored is None else scored.outcome,
                answer_heard=() if scored is None else scored.heard,
            )
        )
    return rows


# ------------------------------------------------------------------------- round trip


def tts_cached(
    cache: JsonCache,
    synthesizer: GuardedSynthesizer,
    model_id: str,
    text: str,
    lang: Lang,
    voice: str | None,
) -> Spoken:
    """The guarded TTS output for ``text``, cached by model, text, voice and guard limits."""
    limits = synthesizer.limits
    parts = {
        "kind": "tts",
        "model": model_id,
        "runtime": runtime_versions(RUNTIME_PACKAGES),
        "text": text,
        "lang": lang,
        "voice": voice,
        "guard": None if limits is None else limits.key(),
    }
    key = cache.key(parts)
    wav = cache.directory / "tts" / key[:2] / f"{key}.wav"
    record = cache.get(key)
    if record is None or not wav.is_file():
        spoken = speak(synthesizer, text, lang, voice)
        write_wav(wav, spoken.audio)
        record = {
            "tts_s": round(spoken.total_s, 4),
            "seconds": spoken.audio.seconds,
            "fallback": spoken.fallback,
            "checks": [c.to_json() for c in spoken.checks],
        }
        cache.put(key, record)
    return Spoken(
        audio=read_wav(wav),
        first_s=None,
        total_s=float(record["tts_s"]),
        fallback=bool(record.get("fallback", False)),
        checks=tuple(SentenceCheck.from_json(c) for c in record.get("checks", ())),
    )


def answer_texts(
    notices: dict[str, Notice],
    splits: Mapping[str, str],
    split: str,
    languages: Sequence[str],
    *,
    verbalize: bool,
) -> list[tuple[str, NoticeQuestion, Lang, str]]:
    """(notice id, question, language, reply text) for every answerable question."""
    out = []
    for nid, notice in sorted(notices.items()):
        if splits.get(nid) != split:
            continue
        for q in notice_questions(notice):
            if not q.answerable:
                continue
            for lang in languages:
                lang_code = as_lang(lang)
                out.append((nid, q, lang_code, spoken_answer(q, lang_code, verbalize=verbalize)))
    return out


def run_roundtrip(
    toolkit: Toolkit,
    cache: JsonCache,
    *,
    design: str,
    tts_key: str,
    judges: tuple[str, str],
    items: Sequence[tuple[str, NoticeQuestion, Lang, str]],
    split: str,
    verbalized: bool,
    limits: RunawayLimits | None = None,
    voice_of: Callable[[Lang], str | None] = lambda _: None,
) -> list[TripRow]:
    """Each answer text through the TTS behind the runaway guard (``limits`` None: measure
    only, as on val before calibration), then both judges."""
    synthesizer = GuardedSynthesizer(toolkit.synthesizer(tts_key), limits)
    tts_id = toolkit.model_ids(tts_key)
    recognizers = [toolkit.recognizer(j, False) for j in judges]
    judge_ids = [toolkit.model_ids(j) for j in judges]
    rows = []
    for nid, q, lang, text in items:
        spoken = tts_cached(cache, synthesizer, tts_id, text, lang, voice_of(lang))
        if spoken.fallback:
            heard = ["", ""]
        else:
            heard = [
                transcribe_cached(cache, rec, jid, spoken.audio, lang, {"judge": True})[0].text
                for rec, jid in zip(recognizers, judge_ids, strict=True)
            ]
        outcomes = tuple(score_answer(q, h, lang).outcome for h in heard)
        extra = (
            (extra_words(text, heard[0]), extra_words(text, heard[1]))
            if verbalized and not spoken.fallback
            else None
        )
        rows.append(
            TripRow(
                design=design,
                tts=tts_key,
                verbalized=verbalized,
                notice_id=nid,
                split=split,
                language=lang,
                qtype=q.qtype,
                document=q.document,
                kind=q.kind,
                text=text,
                judges=judges,
                transcripts=(heard[0], heard[1]),
                outcomes=(outcomes[0], outcomes[1]),
                tts_s=round(spoken.total_s, 4),
                audio_s=round(spoken.audio.seconds, 3),
                extra_words=extra,
                checks=tuple(c.to_json() for c in spoken.checks),
                tts_fallback=spoken.fallback,
            )
        )
    return rows


def e2e_answer_items(
    rows: Sequence[Row], notices: dict[str, Notice]
) -> list[tuple[str, NoticeQuestion, Lang, str]]:
    """The end-to-end model's clean-condition answers, for its round trip."""
    questions = _questions(notices)
    out = []
    for r in rows:
        if r.design != "e2e" or r.snr_db is not None or r.reply is None:
            continue
        truth = truth_question(questions, r)
        if truth is None or not truth.answerable or r.notice_id is None:
            continue
        out.append((r.notice_id, truth, as_lang(r.language), r.reply))
    return out


def write_rows(path: Path, rows: Iterable[Row | TripRow]) -> None:
    from noticewise.speech.data.corpus import write_jsonl

    write_jsonl(path, (r.to_json() for r in rows))
