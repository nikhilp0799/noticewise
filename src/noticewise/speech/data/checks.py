"""Checks on synthetic question audio before it enters the dataset (decision 3 of the
2026-12-15 review).

A synthetic clip is kept only when

1. **its length fits its text:** between ``chars x min`` and ``chars x max + pad`` seconds,
   with ``chars`` the characters the voice had to say (``tts.spoken_chars``; prompts are
   written in words, so this is what is spoken). A runaway (repeated or babbled words) is
   too long; a clip cut off or skipping words is too short;
2. **a round trip recovers its entities exactly:** an ASR transcribes the clip and
   - an entity prompt's value is read back by the strict extractor (``itn.score_entity``):
     one value, the right one, nothing unparseable;
   - a question that names a document has the document's words, in order (after the same
     normalisation as the word error rate, so "thirty" and "30" match);
   - a question with no entity has nothing to recover: its transcript is recorded only.

Several validator ASRs may be configured, of different families; a clip passes when any
of them recovers its entities. All of them are candidates elsewhere, so keeping only the
clips one particular ASR reads right would flatter that ASR on synthetic audio. A clip
that no validator can read is the voice's fault, not one recogniser's. Validators are
tried in order and the first success stops the round trip.

A failing clip is rejected with its reason, stored apart from the dataset and never
listed as an utterance of any split; ``build.run_conditions`` refuses a build that lists
one.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Final, Literal

from noticewise.speech.data.scripts import Prompt
from noticewise.speech.evals.score import wer_tokens
from noticewise.speech.itn import score_entity
from noticewise.speech.numbers import as_lang
from noticewise.speech.schema import Audio
from noticewise.speech.tts import spoken_chars
from noticewise.speech.verbalize import say_text

CHECKS_VERSION: Final = 1
Transcribe = Callable[[Audio, str], str]  # (audio, language) -> transcript
RejectReason = Literal["duration", "round_trip"]


@dataclass(frozen=True)
class ClipRules:
    """The length range and the validator ASRs, by key (their order is the try order)."""

    seconds_per_char: tuple[float, float]
    pad_s: float
    validators: tuple[str, ...]

    def __post_init__(self) -> None:
        lo, hi = self.seconds_per_char
        if not 0 < lo < hi:
            raise ValueError("seconds_per_char must be (min, max) with 0 < min < max")
        if self.pad_s < 0 or not self.validators:
            raise ValueError("pad_s must be >= 0, with at least one validator")

    def range_for(self, text: str) -> tuple[float, float]:
        chars = spoken_chars(text)
        lo, hi = self.seconds_per_char
        return round(chars * lo, 3), round(chars * hi + self.pad_s, 3)

    @property
    def key(self) -> str:
        """Changes with any rule: a stored result made under other rules is checked again."""
        blob = json.dumps([CHECKS_VERSION, asdict(self)], sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:16]


# The tone voice of speech.fake says 50 bytes a second (two 10 ms tones per UTF-8 byte),
# far faster than speech, so a fake build checks it against its own range.
TONE_SECONDS_PER_CHAR: Final = (0.015, 0.045)


@dataclass(frozen=True)
class Heard:
    asr: str
    text: str
    lost: str | None  # what the transcript did not recover; None when it recovered all


@dataclass(frozen=True)
class ClipCheck:
    prompt_id: str
    speaker: str
    split: str
    language: str
    kind: str
    sha256: str
    seconds: float
    expected_s: tuple[float, float]
    entities: tuple[str, ...]
    rules: str
    reason: RejectReason | None = None
    detail: str = ""
    heard: tuple[Heard, ...] = field(default=())

    @property
    def passed(self) -> bool:
        return self.reason is None

    def to_json(self) -> dict[str, Any]:
        return {**asdict(self), "passed": self.passed}

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> ClipCheck:
        d = {k: v for k, v in data.items() if k != "passed"}
        d["expected_s"] = tuple(d["expected_s"])
        d["entities"] = tuple(d["entities"])
        d["heard"] = tuple(Heard(**h) for h in d["heard"])
        return cls(**d)


def prompt_entities(prompt: Prompt) -> tuple[str, ...]:
    """What a round trip must recover, as ``kind:value`` labels."""
    if prompt.kind == "entity" and prompt.entity_kind and prompt.entity_value:
        year = "" if prompt.year_said else " (no year)"
        return (f"{prompt.entity_kind}:{prompt.entity_value}{year}",)
    if prompt.document:
        return (f"document:{prompt.document}",)
    return ()


def lost_entities(prompt: Prompt, transcript: str) -> str | None:
    """What ``transcript`` fails to recover of the prompt's entities, or None."""
    lang = as_lang(prompt.language)
    if prompt.kind == "entity" and prompt.entity_kind and prompt.entity_value:
        score = score_entity(
            prompt.entity_kind,
            prompt.entity_value,
            transcript,
            lang,
            year_said=prompt.year_said,
        )
        if score.outcome == "correct":
            return None
        heard = f" {list(score.heard)}" if score.heard else ""
        return f"{prompt.entity_kind} {prompt.entity_value}: {score.outcome}{heard}"
    if prompt.document:
        said = wer_tokens(transcript, lang)
        name = wer_tokens(say_text(prompt.document, lang), lang)
        if not _contains(said, name):
            return f"document {prompt.document!r} not heard whole"
    return None


def _contains(words: Sequence[str], part: Sequence[str]) -> bool:
    n = len(part)
    return any(list(words[i : i + n]) == list(part) for i in range(len(words) - n + 1))


def check_clip(
    prompt: Prompt,
    audio: Audio,
    *,
    speaker: str,
    sha256: str,
    rules: ClipRules,
    validators: Mapping[str, Transcribe],
) -> ClipCheck:
    """Length first (no ASR for a clip that fails it), then the round trip."""
    expected = rules.range_for(prompt.text)
    entities = prompt_entities(prompt)
    base = ClipCheck(
        prompt_id=prompt.prompt_id,
        speaker=speaker,
        split=prompt.split,
        language=prompt.language,
        kind=prompt.kind,
        sha256=sha256,
        seconds=round(audio.seconds, 3),
        expected_s=expected,
        entities=entities,
        rules=rules.key,
    )
    lo, hi = expected
    if not lo <= audio.seconds <= hi:
        detail = (
            f"{audio.seconds:.2f} s, expected {lo:.2f}-{hi:.2f} s for "
            f"{spoken_chars(prompt.text)} spoken characters"
        )
        return replace(base, reason="duration", detail=detail)
    heard: list[Heard] = []
    for key in rules.validators:
        text = validators[key](audio, prompt.language)
        lost = lost_entities(prompt, text)
        heard.append(Heard(key, text, lost))
        if lost is None:
            return replace(base, heard=tuple(heard))
    detail = "; ".join(f"{h.asr}: {h.lost}" for h in heard)
    return replace(base, reason="round_trip", detail=detail, heard=tuple(heard))


def rejection_counts(checks: Sequence[ClipCheck]) -> dict[str, int]:
    """Rejected clips by ``split/language/kind/reason``."""
    out: dict[str, int] = {}
    for c in checks:
        if c.reason is not None:
            key = f"{c.split}/{c.language}/{c.kind}/{c.reason}"
            out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))
