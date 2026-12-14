"""Intent, spoken answers, the cascade turn, the end-to-end stand-in and the session."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest

from noticewise.data.schema import Notice
from noticewise.speech.answers import TEMPLATES, find_question, spoken_answer
from noticewise.speech.cascade import Cascade, reply_for, run_turn
from noticewise.speech.data.truth import documents_of, facts_text, notice_questions
from noticewise.speech.e2e import ToneAnswerer, prompt_text
from noticewise.speech.evals.score import error_counts, score_answer, wer_tokens
from noticewise.speech.fake import ToneRecognizer, ToneSynthesizer, encode
from noticewise.speech.intent import (
    KeywordIntent,
    LlmIntent,
    intent_request,
    intent_schema,
    parse_intent,
)
from noticewise.speech.numbers import Lang
from noticewise.speech.schema import IN_RATE, QUESTION_TYPES, Audio, Intent
from noticewise.speech.session import (
    AudioIn,
    AudioOut,
    BargeIn,
    ClientEvent,
    ErrorMsg,
    ServerEvent,
    Session,
    SessionEnd,
    SessionStart,
    TranscriptMsg,
    TurnDone,
    TurnEnd,
    VadMsg,
    stable_prefix,
    to_json,
    wav_client,
)
from noticewise.speech.vad import EnergyDetector, TurnDetector
from noticewise.speech.verbalize import spoken_digits
from noticewise.vision.runtime import GenOutput, GenRequest, ModelSpec
from tests.fixtures.dataset import Built


@pytest.fixture(scope="module")
def notices(built: Built) -> dict[str, Notice]:
    from noticewise.data.dataset.build import read_splits
    from tests.conftest import REPO_ROOT

    _, sources = read_splits(built.out, REPO_ROOT)
    return {k: v.notice for k, v in sources.items()}


def spoken(text: str) -> Audio:
    pad = Audio.silence(0.3)
    return pad.concat(encode(text, IN_RATE), Audio.silence(1.0))


# ------------------------------------------------------------------------- answers


def test_every_spoken_answer_is_free_of_digits(notices: dict[str, Notice]) -> None:
    for notice in notices.values():
        for q in notice_questions(notice):
            for lang in ("en", "es"):
                text = spoken_answer(q, lang)
                assert spoken_digits(text) == [], text
                if q.answerable:
                    assert score_answer(q, text, lang).outcome == "correct", text


def test_raw_answers_carry_the_printed_value(notices: dict[str, Notice]) -> None:
    notice = notices["s0-000000"]
    rd = find_question(notice_questions(notice), "response_deadline", None)
    assert rd is not None
    assert rd.answerable
    raw = spoken_answer(rd, "en", verbalize=False)
    assert rd.printed[0] in raw
    assert spoken_answer(None, "es") == TEMPLATES["es"]["unclear"]


def test_unanswerable_questions_and_facts(notices: dict[str, Notice]) -> None:
    for notice in notices.values():
        questions = notice_questions(notice)
        ssn = find_question(questions, "ssn", None)
        assert ssn is not None
        if not ssn.answerable:
            assert spoken_answer(ssn, "en") == TEMPLATES["en"]["not_on_notice"]
            assert score_answer(ssn, "I can't find that.", "en").outcome == "correct"
            assert score_answer(ssn, "It is 123-45-6789.", "en").outcome == "wrong"
        facts = facts_text(notice)
        assert "case number" in facts
        assert "response deadline" in facts
        docs = find_question(questions, "requested_documents", None)
        assert docs is not None
        assert score_answer(docs, "nothing", "en").outcome == "missed"


# ------------------------------------------------------------------------- intent


class StubGenerator:
    spec = ModelSpec(key="stub", repo="stub/stub", revision="0", kind="text")

    def __init__(self, text: str) -> None:
        self.text = text
        self.requests: list[GenRequest] = []

    def generate(self, request: GenRequest) -> GenOutput:
        self.requests.append(request)
        return GenOutput(self.text, (self.text,), (0.9, 0.6), 10, 5, 0.01, None, "stop")


def test_llm_intent_is_constrained_to_the_notice() -> None:
    docs = ["Pay stubs for the last 30 days", "A signed lease"]
    schema = intent_schema(docs)
    assert schema["properties"]["question_type"]["enum"] == [*QUESTION_TYPES, "unclear"]
    assert intent_schema([])["properties"]["document"] == {"type": "null"}
    req = intent_request("when is the lease due", docs)
    assert "A signed lease" in req.user
    gen = StubGenerator(
        json.dumps({"question_type": "item_deadline", "document": "A signed lease"})
    )
    intent = LlmIntent(gen).classify("when is the lease due", docs, "en")
    assert intent == Intent("item_deadline", "A signed lease", raw=gen.text, confidence=0.6)
    assert parse_intent("not json", ()).unclear
    assert parse_intent('{"question_type": "weather", "document": null}', ()).unclear
    assert parse_intent('{"question_type": "premium", "document": "x"}', ()).document is None


@pytest.mark.parametrize(
    ("text", "lang", "qtype"),
    [
        ("When is my response due?", "en", "response_deadline"),
        ("¿Cuál es la fecha límite para responder?", "es", "response_deadline"),
        ("What is the income limit?", "en", "income_limit"),
        ("¿Cuál es el límite de ingreso mensual?", "es", "income_limit"),
        ("What is the weather like?", "en", "unclear"),
        ("", "en", "unclear"),
    ],
)
def test_keyword_intent(text: str, lang: Lang, qtype: str) -> None:
    assert KeywordIntent().classify(text, [], lang).question_type == qtype


def test_keyword_intent_finds_documents_said_with_number_words() -> None:
    docs = ["Pay stubs for the last 30 days", "A signed lease or rental agreement"]
    intent = KeywordIntent().classify(
        "¿Para cuándo tengo que entregar esto: Pay stubs for the last treinta days?", docs, "es"
    )
    assert intent == Intent("item_deadline", docs[0], raw=intent.raw, confidence=1.0)


# ------------------------------------------------------------------------- scoring


def test_wer_counts_normalise_numbers_and_punctuation() -> None:
    assert wer_tokens("It's $1,650 on July 9th!", "en") == ["it", "s", "1650", "on", "july", "9th"]
    same = error_counts("twenty twenty-six", "2026", "en")
    assert same.word_errors == 0
    bad = error_counts("the deadline is today", "the line is", "en")
    assert (bad.word_errors, bad.ref_words) == (2, 4)
    assert bad.wer == 0.5
    assert error_counts("", "x", "en").wer is None


# ------------------------------------------------------------------------- cascade, e2e


def cascade(rate: float = 0.0, rule: str = "silence_500") -> Cascade:
    return Cascade(
        turns=TurnDetector(EnergyDetector(), rule),
        recognizer=ToneRecognizer(rate),
        intent=KeywordIntent(),
        synthesizer=ToneSynthesizer(),
    )


def test_a_cascade_turn(notices: dict[str, Notice]) -> None:
    notice = notices["s0-000001"]
    questions = notice_questions(notice)
    result = run_turn(
        cascade(), spoken("What is my case number?"), questions, documents_of(notice), "en"
    )
    assert result.transcript.text == "What is my case number?"
    assert result.intent.question_type == "case_number"
    assert result.question is not None
    assert score_answer(result.question, result.reply, "en").outcome == "correct"
    t = result.timings
    assert t.endpoint_wait_s == pytest.approx(0.5, abs=0.05)
    assert t.first_audio_s is not None
    assert t.first_audio_s >= t.endpoint_wait_s
    assert set(t.to_json()) >= {"asr_s", "intent_s", "tts_first_s", "first_audio_s"}
    assert result.audio.rate == 24000


def test_unclear_and_missing_questions(notices: dict[str, Notice]) -> None:
    notice = notices["s0-000001"]
    questions = notice_questions(notice)
    silent = run_turn(cascade(), Audio.silence(1.0), questions, documents_of(notice), "es")
    assert silent.intent.unclear
    assert silent.reply == TEMPLATES["es"]["unclear"]
    q, reply = reply_for(Intent("item_deadline", "not a document"), questions, "en")
    assert q is None
    assert reply == TEMPLATES["en"]["not_on_notice"]


def test_the_end_to_end_stand_in_answers_from_facts(notices: dict[str, Notice]) -> None:
    notice = notices["s0-000001"]
    facts = facts_text(notice)
    answerer = ToneAnswerer()
    text = answerer.answer(spoken("What is my case number?"), facts, "answer", "en")
    q = find_question(notice_questions(notice), "case_number", None)
    assert q is not None
    assert score_answer(q, text, "en").outcome == "correct"
    assert answerer.answer(spoken("Tell me a joke"), facts, "", "en") == TEMPLATES["en"]["unclear"]
    ssn = find_question(notice_questions(notice), "ssn", None)
    assert ssn is not None
    said = answerer.answer(spoken("What is the full Social Security number?"), facts, "", "en")
    assert score_answer(ssn, said, "en").outcome == "correct"
    assert prompt_text("F", "I").startswith("I\n\nFacts")


# ------------------------------------------------------------------------- session


class Inbox:
    """A client inbox the test feeds while it reads the server's events."""

    def __init__(self) -> None:
        self.queue: asyncio.Queue[ClientEvent | None] = asyncio.Queue()

    def put(self, event: ClientEvent | None) -> None:
        self.queue.put_nowait(event)

    async def __aiter__(self) -> AsyncIterator[ClientEvent]:  # type: ignore[misc]
        while (event := await self.queue.get()) is not None:
            yield event


class ManyChunks(ToneSynthesizer):
    def synthesize(self, text: str, lang: Lang, voice: str | None = None) -> Iterator[Audio]:
        del text, lang, voice
        for _ in range(20):
            yield Audio.silence(0.1, 24000)


def make_session(notice: Notice, **kw: Any) -> Session:
    return Session(
        turns=TurnDetector(EnergyDetector(), "silence_500"),
        recognizer=ToneRecognizer(0.0),
        intent=KeywordIntent(),
        synthesizer=kw.pop("synthesizer", ToneSynthesizer()),
        questions=notice_questions(notice),
        documents=documents_of(notice),
        lang="en",
        **kw,
    )


async def collect(session: Session, inbox: AsyncIterator[ClientEvent]) -> list[ServerEvent]:
    return [e async for e in session.run(inbox)]


def test_a_hands_free_session(notices: dict[str, Notice]) -> None:
    notice = notices["s0-000001"]
    session = make_session(notice, partial_every_s=0.3)
    audio = encode("What phone number should I call with questions?", IN_RATE)
    events = asyncio.run(collect(session, wav_client(Audio.silence(0.3).concat(audio))))
    kinds = [e.type for e in events]
    assert kinds[0] == "vad"
    assert "turn.done" in kinds
    assert session.history == ["idle", "listening", "thinking", "speaking", "idle"]
    partials = [e for e in events if isinstance(e, TranscriptMsg) and not e.final]
    finals = [e for e in events if isinstance(e, TranscriptMsg) and e.final]
    assert partials
    assert len(finals) == 1
    assert all(e.stable_prefix_chars <= len(e.text) for e in partials)
    # Only the final transcript ever reached the intent step.
    assert session.intent_inputs == [(finals[0].text, True)]
    done = next(e for e in events if isinstance(e, TurnDone))
    assert done.question_type == "office_phone"
    assert not done.barged_in
    assert set(done.timings) == {"endpoint_ms", "asr_ms", "intent_ms", "first_audio_ms"}
    assert any(isinstance(e, AudioOut) for e in events)
    assert all(isinstance(to_json(e), dict) for e in events)
    assert to_json(AudioIn(1, 20, b"\x00\x00"))["pcm_bytes"] == 2


def test_barge_in_drops_the_rest_of_the_reply(notices: dict[str, Notice]) -> None:
    notice = notices["s0-000001"]
    session = make_session(notice, synthesizer=ManyChunks())

    async def scenario() -> list[ServerEvent]:
        inbox = Inbox()

        async def feed() -> None:
            async for event in wav_client(spoken("What is my case number?"), tail_silence_s=0.0):
                if not isinstance(event, SessionEnd):
                    inbox.put(event)

        await feed()
        out: list[ServerEvent] = []
        async for event in session.run(inbox):
            out.append(event)
            if isinstance(event, AudioOut) and event.seq == 2:
                inbox.put(BargeIn())
                inbox.put(SessionEnd())
                inbox.put(None)
        return out

    events = asyncio.run(scenario())
    audio = [e for e in events if isinstance(e, AudioOut)]
    done = [e for e in events if isinstance(e, TurnDone)]
    assert len(audio) < 20
    assert done
    assert done[-1].barged_in
    assert session.history[-1] == "listening"


def test_push_to_talk_language_mismatch_and_empty_turns(notices: dict[str, Notice]) -> None:
    notice = notices["s0-000001"]
    session = make_session(notice)

    async def client() -> AsyncIterator[ClientEvent]:
        yield SessionStart("s", "es", notice.notice_id)
        speech = encode("What is my monthly premium?", IN_RATE)
        size = 320
        for seq, start in enumerate(range(0, len(speech.samples), size)):
            from noticewise.speech.audio import to_pcm16

            yield AudioIn(
                seq, seq * 20, to_pcm16(Audio(speech.samples[start : start + size], IN_RATE))
            )
        yield TurnEnd()
        yield BargeIn()  # before the first chunk plays: the turn still closes
        yield SessionEnd()

    events = asyncio.run(collect(session, client()))
    assert isinstance(events[0], ErrorMsg)
    done = next(e for e in events if isinstance(e, TurnDone))
    assert done.timings["endpoint_ms"] == 0
    assert done.barged_in
    assert session.history[-1] == "listening"
    assert any(isinstance(e, VadMsg) for e in events)
    assert stable_prefix("the case number", "the case numbers are") == "the case"
    quiet = make_session(notice)
    assert [
        e.type
        for e in asyncio.run(collect(quiet, wav_client(Audio.silence(0.5), push_to_talk=True)))
    ] == []
