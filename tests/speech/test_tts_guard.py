"""The TTS runaway guard, the text fallback and the strict round-trip judge (decisions 4 and 5
of the 2026-12-14 review)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from noticewise.data.schema import Notice
from noticewise.evals.cache import JsonCache
from noticewise.speech.answers import NoticeQuestion
from noticewise.speech.cascade import Cascade, run_turn, speak
from noticewise.speech.config import TtsGuardCalibration, TtsGuardSettings
from noticewise.speech.data.truth import documents_of, notice_questions
from noticewise.speech.evals.metrics import calibrate_guard, trip_summary
from noticewise.speech.evals.run import TripRow, run_roundtrip
from noticewise.speech.evals.score import extra_words, insertions, plain_words, score_answer
from noticewise.speech.evals.toolkit import fake_toolkit
from noticewise.speech.fake import RUNAWAY_REPEATS, ToneRecognizer, ToneSynthesizer, encode
from noticewise.speech.intent import KeywordIntent
from noticewise.speech.schema import IN_RATE, Audio
from noticewise.speech.session import (
    TTS_FALLBACK,
    AudioOut,
    ErrorMsg,
    Session,
    TurnDone,
    wav_client,
)
from noticewise.speech.tts import (
    GuardedSynthesizer,
    RunawayLimits,
    SentenceCheck,
    TtsRunawayError,
    guard_limits,
    spoken_chars,
)
from noticewise.speech.vad import EnergyDetector, TurnDetector
from tests.fixtures.dataset import Built

SETTINGS = TtsGuardSettings(
    ratio_grid=(1.5, 2.0, 3.0), max_false_trips=0.01, min_limit_s=0.5, cap_factor=1.25, retries=1
)
SENTENCE = "Your monthly premium is three hundred dollars."


def measured_rate(lang: str = "en") -> float:
    """Seconds per character of the tone voice on ``SENTENCE``."""
    audio = speak(ToneSynthesizer(), SENTENCE, lang, None).audio  # type: ignore[arg-type]
    return audio.seconds / spoken_chars(SENTENCE)


def limits(ratio: float = 2.0) -> RunawayLimits:
    rate = measured_rate()
    return RunawayLimits({"en": rate, "es": rate}, ratio, min_limit_s=0.5)


def runs_away(seeds: set[int | None]) -> ToneSynthesizer:
    return ToneSynthesizer(runaway=lambda _sentence, seed: seed in seeds)


@pytest.fixture(scope="module")
def notices(built: Built) -> dict[str, Notice]:
    from noticewise.data.dataset.build import read_splits
    from tests.conftest import REPO_ROOT

    _, sources = read_splits(built.out, REPO_ROOT)
    return {k: v.notice for k, v in sources.items()}


# ------------------------------------------------------------------------- the guard


def test_without_limits_the_guard_only_measures() -> None:
    guard = GuardedSynthesizer(runs_away({0}), None)
    spoken = speak(guard, f"{SENTENCE} Thank you.", "en", None)
    assert not spoken.fallback
    assert [c.attempts for c in spoken.checks] == [1, 1]
    assert spoken.checks[0].limit_s is None
    assert not any(c.runaway for c in spoken.checks)  # nothing to compare with yet
    assert spoken.checks[0].seconds > RUNAWAY_REPEATS / 2 * measured_rate() * len(SENTENCE)


def test_a_runaway_sentence_is_retried_with_another_seed() -> None:
    guard = GuardedSynthesizer(runs_away({0}), limits())
    spoken = speak(guard, SENTENCE, "en", None)
    assert not spoken.fallback
    (check,) = spoken.checks
    assert (check.attempts, check.runaway, check.fallback) == (2, True, False)
    assert check.limit_s is not None
    assert check.seconds <= check.limit_s
    assert spoken.audio.seconds == pytest.approx(check.seconds, abs=0.01)


def test_a_sentence_that_runs_away_twice_falls_back_to_text() -> None:
    guard = GuardedSynthesizer(runs_away({0, 1}), limits())
    with pytest.raises(TtsRunawayError, match="ran away") as err:
        list(guard.synthesize(SENTENCE, "en"))
    assert err.value.check.fallback
    spoken = speak(guard, f"{SENTENCE} Thank you.", "en", None)
    assert spoken.fallback
    assert spoken.audio.seconds == 0  # the answer goes out as text, never half spoken
    assert spoken.first_s is None
    assert spoken.checks[0].attempts == 2
    # Generation was capped near the limit: a runaway costs little time.
    limit = spoken.checks[0].limit_s
    assert limit is not None
    assert spoken.checks[0].seconds <= limit * 1.25 + 0.01


def test_limits_have_a_floor_and_a_cache_key() -> None:
    lim = limits()
    assert lim.limit_s("Hi.", "en") == 0.5  # short sentences are never cut below the floor
    assert lim.limit_s(SENTENCE, "en") > 0.5
    assert lim.key()["ratio"] == 2.0
    assert guard_limits(SETTINGS, None) is None
    calibrated = guard_limits(
        SETTINGS, TtsGuardCalibration(seconds_per_char={"en": 0.07}, ratio=2.0)
    )
    assert calibrated is not None
    assert (calibrated.ratio, calibrated.retries, calibrated.min_limit_s) == (2.0, 1, 0.5)
    check = SentenceCheck(10, 1.5, 2, True, False, 3.0)
    assert SentenceCheck.from_json(check.to_json()) == check
    assert spoken_chars(" a b\tc ") == 3


def test_a_cascade_turn_falls_back_to_text(notices: dict[str, Notice]) -> None:
    notice = notices["s0-000001"]
    cascade = Cascade(
        turns=TurnDetector(EnergyDetector(), "silence_500"),
        recognizer=ToneRecognizer(0.0),
        intent=KeywordIntent(),
        synthesizer=GuardedSynthesizer(runs_away({0, 1}), limits()),
    )
    audio = Audio.silence(0.3).concat(encode("What is my case number?", IN_RATE))
    result = run_turn(cascade, audio, notice_questions(notice), documents_of(notice), "en")
    assert result.tts_fallback
    assert result.reply.startswith("Your case number is")
    assert result.audio.seconds == 0
    assert result.timings.first_audio_s is None


def test_a_session_shows_the_answer_as_text_after_a_runaway(notices: dict[str, Notice]) -> None:
    notice = notices["s0-000001"]
    session = Session(
        turns=TurnDetector(EnergyDetector(), "silence_500"),
        recognizer=ToneRecognizer(0.0),
        intent=KeywordIntent(),
        synthesizer=GuardedSynthesizer(runs_away({0, 1}), limits()),
        questions=notice_questions(notice),
        documents=documents_of(notice),
        lang="en",
    )
    audio = Audio.silence(0.3).concat(encode("What is my case number?", IN_RATE))

    async def collect() -> list[Any]:
        return [e async for e in session.run(wav_client(audio))]

    events = asyncio.run(collect())
    assert not any(isinstance(e, AudioOut) for e in events)
    errors = [e for e in events if isinstance(e, ErrorMsg)]
    assert [e.code for e in errors] == [TTS_FALLBACK]
    done = next(e for e in events if isinstance(e, TurnDone))
    assert done.timings["tts_fallback"] is True
    assert session.state == "idle"


# ------------------------------------------------------------------------- calibration


def trip(lang: str, sentences: list[tuple[int, float]], *, survived: bool = True) -> TripRow:
    outcomes = ("correct", "correct") if survived else ("unparseable", "unparseable")
    return TripRow(
        design="cascade",
        tts="tone_tts",
        verbalized=True,
        notice_id=f"n-{lang}-{len(sentences)}-{survived}",
        split="val",
        language=lang,
        qtype="premium",
        document=None,
        kind="money",
        text="x",
        judges=("a", "b"),
        transcripts=("x", "x"),
        outcomes=outcomes,
        extra_words=(0, 0),
        checks=tuple(SentenceCheck(c, s, 1, False, False, None).to_json() for c, s in sentences),
    )


def test_the_guard_is_calibrated_on_val() -> None:
    good = [trip("en", [(50, 3.5), (40, 2.8)]), trip("es", [(50, 4.0), (60, 4.8)])]
    runaway = trip("es", [(50, 23.0)], survived=False)
    cal = calibrate_guard([*good, runaway], SETTINGS)
    assert cal["seconds_per_char"]["en"] == pytest.approx(0.07)
    assert cal["seconds_per_char"]["es"] == pytest.approx(0.08)  # the median shrugs off 23 s
    assert cal["ratio"] == 1.5  # no good sentence trips at the smallest ratio
    first = cal["table"][0]
    assert (first["false_trip_rate"], first["caught"], first["failed_sentences"]) == (0, 1, 1)
    assert "catches 1 of 1" in cal["note"]


def test_the_calibration_says_when_it_cannot_measure_false_trips() -> None:
    cal = calibrate_guard([trip("en", [(50, 3.5)], survived=False)], SETTINGS)
    assert cal["ratio"] == 3.0  # the most lenient
    assert "most lenient" in cal["note"]
    assert "['en']" in cal["note"]
    slow = [trip("en", [(10, 0.7)] * 50 + [(10, 2.0)] * 3)]
    assert calibrate_guard(slow, SETTINGS)["ratio"] == 3.0  # 1.5 and 2.0 trip too many
    with pytest.raises(ValueError, match="no val TTS sentence"):
        calibrate_guard([trip("en", [])], SETTINGS)


# ------------------------------------------------------------------------- strict judge


def premium() -> NoticeQuestion:
    return NoticeQuestion(qtype="premium", kind="money", answer="613.63", printed=("$613.63",))


def test_the_round_trip_judge_is_strict_about_extra_words() -> None:
    q = premium()
    # Words the TTS added inside the amount: never 613.00, never tolerated.
    heard = "Su prima mensual es de 613 dólares y es con 63 centavos."
    assert score_answer(q, heard, "es").outcome == "unparseable"
    assert score_answer(q, "Su prima mensual es de 613.63 dólares.", "es").outcome == "correct"
    text = "Su prima mensual es de seiscientos trece dólares con sesenta y tres centavos."
    # A judge writing words hears the two extra words ...
    said = "Su prima mensual es de seiscientos trece dólares y es con sesenta y tres centavos."
    assert extra_words(text, said) == 2
    assert score_answer(q, said, "es").outcome == "unparseable"
    # ... one writing digits gives fewer words than the text, so only the strict value
    # reading catches the defect there: the two checks work together.
    assert extra_words(text, heard) == 0
    assert extra_words(text, "Su prima mensual es de $613.63.") == 0
    assert extra_words("twenty twenty-six", "2026") == 0
    assert extra_words("twenty twenty-six", "twenty twenty six") == 0
    assert extra_words("a b", "a uh b") == 1
    assert insertions(["a", "b"], ["a", "x"]) == 0  # a substitution is no extra word
    assert insertions([], ["x", "y"]) == 2
    assert plain_words("Él dijo: ¡veintiún-dólares!") == ["el", "dijo", "veintiun", "dolares"]


def test_extra_words_and_fallbacks_fail_the_round_trip() -> None:
    clean = trip("en", [(40, 2.8)])
    assert clean.survived
    babble = TripRow(**{**clean.__dict__, "extra_words": (2, 1)})
    assert babble.extra_words_heard
    assert not babble.survived  # a TTS defect, counted
    one_judge = TripRow(**{**clean.__dict__, "extra_words": (2, 0)})
    assert one_judge.survived  # one judge alone may have misheard
    fallback = TripRow(**{**clean.__dict__, "tts_fallback": True})
    assert not fallback.survived
    assert TripRow.from_json(babble.to_json()) == babble
    unverbalised = TripRow(**{**clean.__dict__, "extra_words": None})
    assert not unverbalised.extra_words_heard


def test_the_round_trip_counts_runaways_per_language(
    notices: dict[str, Notice], tmp_path: Path
) -> None:
    from noticewise.speech.answers import spoken_answer

    notice = notices["s0-000001"]
    q = next(q for q in notice_questions(notice) if q.qtype == "premium")
    items = [
        (notice.notice_id, q, "es", spoken_answer(q, "es")),
        (notice.notice_id, q, "en", spoken_answer(q, "en")),
    ]
    toolkit = fake_toolkit(error_rate=0.0)
    # The Spanish voice runs away on every attempt, the English one on the first only.
    toolkit.synthesizer = lambda _key: ToneSynthesizer(
        runaway=lambda s, seed: seed == 0 or s.startswith("Su")
    )
    rows = run_roundtrip(
        toolkit,
        JsonCache(tmp_path / "cache"),
        design="cascade",
        tts_key="qwen3_tts",
        judges=("whisper_turbo", "parakeet_v3"),
        items=items,  # type: ignore[arg-type]
        split="test",
        verbalized=True,
        limits=limits(),
    )
    es, en = rows
    assert es.tts_fallback
    assert es.runaway
    assert not es.survived
    assert es.transcripts == ("", "")
    assert es.extra_words is None
    assert en.runaway
    assert not en.tts_fallback
    assert en.survived
    assert en.checks[0]["attempts"] == 2
    from noticewise.speech.config import Selection

    sel = Selection(
        bootstrap_resamples=100,
        bootstrap_seed=0,
        interval=0.95,
        tau_grid=(0.5,),
        target_selective_risk=0.02,
        sources=("synthetic",),
    )
    summary = trip_summary(rows, sel)
    assert summary["tts_runaway"]["value"] == 1.0
    assert summary["tts_fallback"]["value"] == 0.5
    assert summary["extra_words"]["value"] == 0.0
    # A second run reads the guarded output back from the cache, checks included.
    again = run_roundtrip(
        toolkit,
        JsonCache(tmp_path / "cache"),
        design="cascade",
        tts_key="qwen3_tts",
        judges=("whisper_turbo", "parakeet_v3"),
        items=items,  # type: ignore[arg-type]
        split="test",
        verbalized=True,
        limits=limits(),
    )
    assert [r.to_json() for r in again] == [r.to_json() for r in rows]
