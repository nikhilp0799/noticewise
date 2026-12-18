"""Checks on synthetic question audio before it enters the dataset (decision 3 of the
2026-12-15 review, refined 2026-12-16).

A synthetic clip is kept only when

1. **its length fits its text:** between ``chars x min`` and ``chars x max + pad`` seconds,
   with ``chars`` the characters the voice had to say (``tts.spoken_chars``; prompts are
   written in words, so this is what is spoken). A runaway (repeated or babbled words) is
   too long; a clip cut off or skipping words is too short;
2. **a round trip reads it back:** an ASR transcribes the clip and
   - an entity prompt's value is read back by the strict extractor (``itn.score_entity``):
     one value, the right one, nothing unparseable (reason ``round_trip``);
   - a question that names a document has the document's words, in order, after the same
     normalisation as the word error rate, so "thirty" and "30" match (``round_trip``);
   - a question with no entity is transcribed within a loose word error rate
     (``max_wer``, 0.5): this catches garbled or wrong speech, not a recogniser's slips
     (reason ``wer``).

Every configured validator ASR (of different families) transcribes every clip of the
right length, and the clip passes when any of them reads it back. All of them are
candidates elsewhere, so keeping only the clips one particular ASR reads right would
flatter that ASR on synthetic audio; a clip that no validator can read is the voice's
fault. Running all of them gives each validator's own pass rate (``validator_rates``).

A failing clip is rejected with its reason, stored apart from the dataset and never
listed as an utterance of any split; ``build.run_conditions`` refuses a build that lists
one. Rejections are counted by split, language, kind and reason, and per voice and
language, where a rate over the configured limit (10 %) is flagged (``voice_rates``):
rejected prompts are not synthesised again, so a voice that loses many leaves a hole.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Final, Literal

from noticewise.speech.data.scripts import Prompt
from noticewise.speech.evals.score import error_counts, wer_tokens
from noticewise.speech.itn import score_entity
from noticewise.speech.numbers import as_lang
from noticewise.speech.schema import Audio
from noticewise.speech.tts import spoken_chars
from noticewise.speech.verbalize import say_text

CHECKS_VERSION: Final = 2
Transcribe = Callable[[Audio, str], str]  # (audio, language) -> transcript
RejectReason = Literal["duration", "round_trip", "wer"]


@dataclass(frozen=True)
class ClipRules:
    """The length range, the loose WER limit and the validator ASRs, by key."""

    seconds_per_char: tuple[float, float]
    pad_s: float
    validators: tuple[str, ...]
    max_wer: float = 0.5

    def __post_init__(self) -> None:
        lo, hi = self.seconds_per_char
        if not 0 < lo < hi:
            raise ValueError("seconds_per_char must be (min, max) with 0 < min < max")
        if self.pad_s < 0 or not self.validators:
            raise ValueError("pad_s must be >= 0, with at least one validator")
        if self.max_wer <= 0:
            raise ValueError("max_wer must be positive")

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
    wer: float | None  # against the prompt's text, recorded for every transcript
    lost: str | None  # why it does not read the clip back; None when it does


@dataclass(frozen=True)
class ClipCheck:
    prompt_id: str
    speaker: str  # one voice in one language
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


def transcript_wer(prompt: Prompt, transcript: str) -> float | None:
    return error_counts(prompt.text, transcript, as_lang(prompt.language)).wer


def lost_entities(prompt: Prompt, transcript: str, max_wer: float = 0.5) -> str | None:
    """Why ``transcript`` does not read the prompt back, or None when it does."""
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
    wer = transcript_wer(prompt, transcript)
    if wer is None or wer > max_wer:
        shown = "no words" if wer is None else f"{wer:.2f}"
        return f"WER {shown} over {max_wer:g}"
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
    """Length first (no ASR for a clip that fails it), then every validator."""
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
    heard = []
    for key in rules.validators:
        text = validators[key](audio, prompt.language)
        wer = transcript_wer(prompt, text)
        heard.append(
            Heard(
                key,
                text,
                None if wer is None else round(wer, 4),
                lost_entities(prompt, text, rules.max_wer),
            )
        )
    if any(h.lost is None for h in heard):
        return replace(base, heard=tuple(heard))
    reason: RejectReason = "round_trip" if entities else "wer"
    detail = "; ".join(f"{h.asr}: {h.lost}" for h in heard)
    return replace(base, reason=reason, detail=detail, heard=tuple(heard))


# ------------------------------------------------------------------------- counts


def rejection_counts(checks: Sequence[ClipCheck]) -> dict[str, int]:
    """Rejected clips by ``split/language/kind/reason``."""
    out: dict[str, int] = {}
    for c in checks:
        if c.reason is not None:
            key = f"{c.split}/{c.language}/{c.kind}/{c.reason}"
            out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))


def validator_rates(checks: Sequence[ClipCheck]) -> dict[str, dict[str, Any]]:
    """Each validator's own pass rate, by ``asr/language``, over the clips it transcribed
    (those of the right length)."""
    counts: dict[str, list[int]] = {}
    for c in checks:
        for h in c.heard:
            n = counts.setdefault(f"{h.asr}/{c.language}", [0, 0])
            n[0] += 1
            n[1] += h.lost is None
    return {
        key: {"transcribed": n, "read_back": ok, "rate": round(ok / n, 4)}
        for key, (n, ok) in sorted(counts.items())
    }


def voice_rates(checks: Sequence[ClipCheck], limit: float) -> tuple[dict[str, Any], list[str]]:
    """Rejections per voice and language (a speaker), and a flag for each over ``limit``."""
    counts: dict[str, list[Any]] = {}
    for c in checks:
        n = counts.setdefault(c.speaker, [c.language, 0, 0])
        n[1] += 1
        n[2] += not c.passed
    rates: dict[str, Any] = {}
    flags: list[str] = []
    for speaker, (language, n, bad) in sorted(counts.items()):
        rate = bad / n
        rates[speaker] = {
            "language": language,
            "checked": n,
            "rejected": bad,
            "rate": round(rate, 4),
            "flagged": rate > limit,
        }
        if rate > limit:
            flags.append(
                f"{speaker} ({language}): {bad} of {n} clips rejected ({rate:.1%}), "
                f"over the {limit:.0%} limit"
            )
    return rates, flags
