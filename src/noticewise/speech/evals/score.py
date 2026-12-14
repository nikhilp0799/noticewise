"""Scoring: word error rate, entities heard, and the value in an answer.

**WER and CER.** Reference and hypothesis go through the same normalisation: ITN (number
words to digits, so "twenty twenty-six" and "2026" match), lower case, accents and
punctuation removed, a number's thousands separators dropped. Errors are word-level edit
operations (substitutions, deletions, insertions) over reference words; CER does the same
over characters without spaces. The counts are kept, so rates pool correctly.

**Answers.** One scorer serves both designs: the cascade's reply text, the end-to-end
model's text, and either one transcribed back from speech. The value of the asked question
is looked for with the entity extractors (``noticewise.speech.itn``):

- ``correct``: exactly the true value; for a document list, every document named;
- ``wrong``: a different value of the question's kind (a wrong value spoken: dangerous for
  dates);
- ``ambiguous``: several values including or excluding the truth;
- ``unparseable``: a number phrase of the kind that could not be read whole (no value is
  taken from it, ``noticewise.speech.itn``); in a spoken answer, words the TTS added inside
  a number phrase land here and are counted, not tolerated;
- ``missed``: no value (asked again, refused, or nothing heard).

For a question the notice cannot answer, ``correct`` means no value of its kind was given.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

from noticewise.speech.answers import NoticeQuestion
from noticewise.speech.itn import (
    ENTITY_OUTCOMES,
    EntityOutcome,
    Reading,
    extract,
    normalize_spoken,
    outcome_of,
    truth_value,
)
from noticewise.speech.numbers import Lang, fold
from noticewise.speech.verbalize import say_text

_PUNCT_RE: Final = re.compile(r"[^\w\s]")
_THOUSANDS_RE: Final = re.compile(r"(?<=\d)[,.](?=\d{3}\b)")
AnswerOutcome = EntityOutcome
ANSWER_OUTCOMES: Final = ENTITY_OUTCOMES


def wer_tokens(text: str, lang: Lang) -> list[str]:
    spoken = normalize_spoken(text, lang)
    spoken = _THOUSANDS_RE.sub("", spoken).replace("-", " ").replace("$", " ")
    return _PUNCT_RE.sub(" ", fold(spoken)).split()


def edit_distance(ref: list[str], hyp: list[str]) -> int:
    previous = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, start=1):
        current = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, start=1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (r != h))
        previous = current
    return previous[-1]


def insertions(ref: list[str], hyp: list[str]) -> int:
    """Words of ``hyp`` that a minimum edit alignment to ``ref`` cannot match or substitute:
    the extra words heard. Ties go to substitutions, so no extra word is counted that a
    substitution explains."""
    rows = len(ref) + 1
    # cost[i][j] = (edits, insertions) for ref[:i] against hyp[:j]
    previous = [(j, j) for j in range(len(hyp) + 1)]
    for i in range(1, rows):
        current = [(i, 0)] + [(0, 0)] * len(hyp)
        for j in range(1, len(hyp) + 1):
            sub = previous[j - 1]
            sub = (sub[0] + (ref[i - 1] != hyp[j - 1]), sub[1])
            dele = (previous[j][0] + 1, previous[j][1])
            ins = (current[j - 1][0] + 1, current[j - 1][1] + 1)
            current[j] = min(sub, dele, ins)
        previous = current
    return previous[-1][1]


def plain_words(text: str) -> list[str]:
    """Words as written: folded, punctuation and hyphens as spaces, no ITN."""
    return _PUNCT_RE.sub(" ", fold(text).replace("-", " ")).split()


def extra_words(text: str, heard: str) -> int:
    """Words a judge heard that ``text`` (what the TTS was given) does not have.

    Plain words, no ITN: a judge that writes "2026" for "twenty twenty-six" gives fewer
    words, never more, and a misheard number word stays one substitution (after ITN it
    could split one number into several). Meaningful for verbalised text, which has no
    digits or symbols for a TTS to expand into more words.
    """
    return insertions(plain_words(text), plain_words(heard))


@dataclass(frozen=True)
class ErrorCounts:
    word_errors: int
    ref_words: int
    char_errors: int
    ref_chars: int

    @property
    def wer(self) -> float | None:
        return self.word_errors / self.ref_words if self.ref_words else None


def error_counts(reference: str, hypothesis: str, lang: Lang) -> ErrorCounts:
    ref, hyp = wer_tokens(reference, lang), wer_tokens(hypothesis, lang)
    ref_c, hyp_c = list("".join(ref)), list("".join(hyp))
    return ErrorCounts(edit_distance(ref, hyp), len(ref), edit_distance(ref_c, hyp_c), len(ref_c))


def _documents_named(question: NoticeQuestion, text: str, lang: Lang) -> tuple[int, int]:
    said = " ".join(wer_tokens(text, lang))
    names = [str(d) for d in question.answer or ()]
    hits = 0
    for name in names:
        forms = {" ".join(wer_tokens(name, lang)), " ".join(wer_tokens(say_text(name, lang), lang))}
        hits += any(f in said for f in forms)
    return hits, len(names)


Kind = Literal["date", "money", "id", "phone"]


@dataclass(frozen=True)
class AnswerScore:
    outcome: AnswerOutcome
    heard: tuple[str, ...]

    @property
    def wrong_value(self) -> bool:
        return self.outcome == "wrong"


def score_answer(question: NoticeQuestion, text: str, lang: Lang) -> AnswerScore:
    """Did ``text`` give the true value of ``question`` (module docstring)?"""
    if question.kind == "documents":
        if not question.answerable:
            return AnswerScore("correct", ())
        hits, total = _documents_named(question, text, lang)
        if hits == total:
            return AnswerScore("correct", (f"{hits}/{total}",))
        return AnswerScore("missed" if hits == 0 else "ambiguous", (f"{hits}/{total}",))
    kind = question.entity_kind
    if kind is None:  # pragma: no cover - every other kind has an entity
        raise ValueError(f"no entity kind for {question.kind}")
    reading = extract(kind, text, lang)
    # A date without its year is no answer to a deadline question.
    dated = tuple(v for v in reading.values if not v.startswith("--"))
    reading = Reading(dated, reading.unparseable)
    if not question.answerable or question.entity_value is None:
        if reading.unparseable:
            return AnswerScore("unparseable", reading.unparseable)
        return AnswerScore("correct" if not reading.values else "wrong", reading.values)
    scored = outcome_of(reading, truth_value(kind, question.entity_value))
    return AnswerScore(scored.outcome, scored.heard)
