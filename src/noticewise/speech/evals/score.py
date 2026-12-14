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
    extract,
    normalize_spoken,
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
    heard = tuple(v for v in extract(kind, text, lang) if not v.startswith("--"))
    if not question.answerable or question.entity_value is None:
        return AnswerScore("correct" if not heard else "wrong", heard)
    gold = truth_value(kind, question.entity_value)
    if not heard:
        return AnswerScore("missed", heard)
    if len(heard) == 1:
        return AnswerScore("correct" if heard[0] == gold else "wrong", heard)
    return AnswerScore("ambiguous", heard)
