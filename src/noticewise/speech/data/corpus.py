"""Utterances, speaker splits and noise conditions: the speech evaluation manifest.

An ``Utterance`` is one clean audio file with its reference text, speaker and split. A
``Condition`` is an utterance under one noise setting (clean, or a noise file at an SNR);
noisy audio is mixed on the fly with a seed taken from the condition, so nothing but the
clean files is stored and every mix can be rebuilt exactly.

Splits are by speaker: a speaker's utterances are all in one split.

- ``public`` (MLS): by a salted hash of the speaker id;
- ``fleurs``: test only, ``speaker_overlap_unknown`` (FLEURS has no speaker ids);
- ``human``: the split written in ``speakers.yaml`` before any scoring;
- ``synthetic``: voices are assigned to splits by a salted hash of the voice name.

Noise files are split the same way (by a hash of the file name), and a condition only
draws noise from its own split's pool, so selection never tunes to a recording.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Final, Literal

from noticewise.speech.data.scripts import Prompt
from noticewise.speech.schema import EntityKind

SpeechSource = Literal["public", "fleurs", "human", "synthetic"]
SpeechSet = Literal["public_read", "fleurs_test", "questions", "entities"]
UTTERANCES_FILE: Final = "utterances.jsonl"
CONDITIONS_FILE: Final = "conditions.jsonl"
PROMPTS_FILE: Final = "prompts.jsonl"


def hash_unit(salt: str, key: str) -> float:
    """A stable number in [0, 1) for ``key``."""
    digest = hashlib.sha256(f"{salt}|{key}".encode()).hexdigest()
    return int(digest[:15], 16) / float(1 << 60)


def split_by_hash(salt: str, key: str, val_fraction: float) -> Literal["val", "test"]:
    return "val" if hash_unit(salt, key) < val_fraction else "test"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class Utterance:
    utt_id: str
    set: SpeechSet
    source: SpeechSource
    speaker: str
    split: Literal["val", "test"]
    language: str
    path: str  # relative to the audio folder
    sha256: str
    seconds: float
    text: str  # the reference: what was said
    prompt_id: str | None = None
    notice_id: str | None = None
    qtype: str | None = None
    document: str | None = None
    answerable: bool | None = None
    entity_kind: EntityKind | None = None
    entity_value: str | None = None
    year_said: bool = True
    style: str | None = None
    speaker_overlap_unknown: bool = False

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> Utterance:
        return cls(**data)

    @classmethod
    def from_prompt(
        cls,
        prompt: Prompt,
        *,
        source: SpeechSource,
        speaker: str,
        path: str,
        sha256: str,
        seconds: float,
    ) -> Utterance:
        return cls(
            utt_id=f"{source}-{speaker}-{prompt.prompt_id}",
            set="questions" if prompt.kind == "question" else "entities",
            source=source,
            speaker=speaker,
            split=prompt.split,
            language=prompt.language,
            path=path,
            sha256=sha256,
            seconds=round(seconds, 3),
            text=prompt.text,
            prompt_id=prompt.prompt_id,
            notice_id=prompt.notice_id,
            qtype=prompt.qtype,
            document=prompt.document,
            answerable=prompt.answerable,
            entity_kind=prompt.entity_kind,
            entity_value=prompt.entity_value,
            year_said=prompt.year_said,
            style=prompt.style,
        )


@dataclass(frozen=True)
class NoiseFile:
    noise_id: str
    path: str  # relative to the noise folder
    source: str  # DEMAND, MUSAN, FSD50K, ...
    category: str  # household, street, tv
    licence: str
    attribution: str
    split: Literal["val", "test"]
    sha256: str = ""


@dataclass(frozen=True)
class Condition:
    """One utterance under one noise setting; ``noise_id`` None means clean."""

    cond_id: str
    utt_id: str
    noise_id: str | None
    category: str
    snr_db: float | None
    seed: int

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> Condition:
        return cls(**data)


def conditions_for(
    utterances: Iterable[Utterance],
    noise: Sequence[NoiseFile],
    snrs: Sequence[float],
    categories: Sequence[str],
) -> list[Condition]:
    """Clean plus one condition per SNR; the category and file are chosen by a hash of the
    utterance id, from the utterance's own split."""
    pools: dict[tuple[str, str], list[NoiseFile]] = {}
    for n in sorted(noise, key=lambda n: n.noise_id):
        pools.setdefault((n.split, n.category), []).append(n)
    out: list[Condition] = []
    for u in utterances:
        out.append(Condition(f"{u.utt_id}|clean", u.utt_id, None, "clean", None, 0))
        usable = [c for c in categories if (u.split, c) in pools]
        if not usable:
            continue
        for snr in snrs:
            key = f"{u.utt_id}|{snr:g}"
            category = usable[int(hash_unit("category", key) * len(usable))]
            pool = pools[(u.split, category)]
            chosen = pool[int(hash_unit("file", key) * len(pool))]
            seed = int(hashlib.sha256(key.encode()).hexdigest()[:8], 16)
            out.append(
                Condition(f"{key}|{category}", u.utt_id, chosen.noise_id, category, snr, seed)
            )
    return out


def write_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".partial")
    tmp.write_text(
        "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8",
    )
    tmp.replace(path)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def read_utterances(audio_dir: Path) -> list[Utterance]:
    return [Utterance.from_json(r) for r in read_jsonl(audio_dir / UTTERANCES_FILE)]


def read_conditions(audio_dir: Path) -> list[Condition]:
    return [Condition.from_json(r) for r in read_jsonl(audio_dir / CONDITIONS_FILE)]


def leaks(utterances: Iterable[Utterance], noise: Iterable[NoiseFile] = ()) -> list[str]:
    """Speakers or noise files found in more than one split (should be empty)."""
    seen: dict[str, set[str]] = {}
    for u in utterances:
        seen.setdefault(f"speaker:{u.source}:{u.speaker}", set()).add(u.split)
    for n in noise:
        seen.setdefault(f"noise:{n.noise_id}", set()).add(n.split)
    return sorted(k for k, splits in seen.items() if len(splits) > 1)


def with_split(u: Utterance, split: Literal["val", "test"]) -> Utterance:
    return replace(u, split=split)
