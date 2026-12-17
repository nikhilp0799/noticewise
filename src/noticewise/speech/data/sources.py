"""Where utterances come from: recordings, synthetic voices, public sets and noise files.

- **Recordings** (decision 13): ``<recordings>/speakers.yaml`` lists anonymous speaker ids,
  their languages, their split and the date of their signed consent; audio is
  ``<recordings>/<speaker>/<prompt_id>.wav``. A withdrawn speaker's files are never read,
  and their ingested copies are deleted. Ingest checks each file (readable, length,
  silence, clipping, speaking rate) and skips and lists the ones that fail.
- **Synthetic voices**: a TTS model that is not a candidate reads the prompts; each voice is
  a speaker, and voices go to val or test by a salted hash. Every clip is checked (length
  for its text, and an ASR round trip of its entities: ``checks``) and a failing clip is
  rejected, kept apart and never listed.
- **Public sets**: Multilingual LibriSpeech (OpenSLR layout: ``transcripts.txt`` and
  ``audio/<speaker>/<book>/<utt>.flac``) and FLEURS (``<lang>/test.tsv`` and
  ``<lang>/audio/test/``), read from local downloads.
- **Noise**: ``<noise>/manifest.yaml`` lists each file with its source, category and
  licence; a licence outside the allowed list is an error.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from noticewise.speech.audio import (
    AudioError,
    clipped_fraction,
    dbfs,
    read_audio,
    read_wav,
    resample,
    write_wav,
)
from noticewise.speech.data.checks import ClipCheck, ClipRules, Transcribe, check_clip
from noticewise.speech.data.corpus import (
    NoiseFile,
    Utterance,
    file_sha256,
    hash_unit,
    split_by_hash,
)
from noticewise.speech.data.scripts import Prompt
from noticewise.speech.schema import IN_RATE, Audio

SPEAKERS_FILE: Final = "speakers.yaml"
NOISE_MANIFEST: Final = "manifest.yaml"
MIN_SECONDS: Final = 0.5
MAX_SECONDS: Final = 30.0
MAX_CLIPPED: Final = 0.001
MIN_DBFS: Final = -45.0
WORDS_PER_SECOND: Final = (0.5, 6.0)


class SourceError(Exception):
    """A source folder or manifest that cannot be used."""


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Speaker(_Frozen):
    speaker_id: str = Field(pattern=r"^spk\d{2,3}$")  # anonymous: never a name
    languages: tuple[str, ...] = Field(min_length=1)
    split: Literal["val", "test"]
    consent_signed: date | None
    consent_version: int = Field(ge=1)
    withdrawn: bool = False


class SpeakerList(_Frozen):
    speakers: tuple[Speaker, ...]


def read_speakers(recordings: Path) -> list[Speaker]:
    path = recordings / SPEAKERS_FILE
    if not path.is_file():
        return []
    try:
        data = SpeakerList.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (ValidationError, yaml.YAMLError) as exc:
        raise SourceError(f"{path} is invalid: {exc}") from exc
    ids = [s.speaker_id for s in data.speakers]
    if len(ids) != len(set(ids)):
        raise SourceError(f"{path}: a speaker id is listed twice")
    return list(data.speakers)


@dataclass(frozen=True)
class Flag:
    path: str
    reason: str


def check_recording(audio: Audio, text: str) -> str | None:
    """Why a recording is unusable, or None."""
    if not MIN_SECONDS <= audio.seconds <= MAX_SECONDS:
        return f"length {audio.seconds:.1f} s outside {MIN_SECONDS}-{MAX_SECONDS} s"
    if dbfs(audio.samples) < MIN_DBFS:
        return f"too quiet ({dbfs(audio.samples):.0f} dBFS)"
    if clipped_fraction(audio.samples) > MAX_CLIPPED:
        return f"clipped ({clipped_fraction(audio.samples):.2%} of samples)"
    rate = len(text.split()) / audio.seconds
    lo, hi = WORDS_PER_SECOND
    if not lo <= rate <= hi:
        return f"{rate:.1f} words per second: not this prompt, or cut off"
    return None


def ingest_recordings(
    recordings: Path, out: Path, prompts: dict[str, Prompt]
) -> tuple[list[Utterance], list[Flag]]:
    """Checked 16 kHz copies of every consented recording, and the files skipped."""
    utterances: list[Utterance] = []
    flags: list[Flag] = []
    for spk in read_speakers(recordings):
        target = out / spk.speaker_id
        if spk.withdrawn or spk.consent_signed is None:
            shutil.rmtree(target, ignore_errors=True)
            continue
        for wav in sorted((recordings / spk.speaker_id).glob("*.wav")):
            rel = wav.relative_to(recordings).as_posix()
            prompt = prompts.get(wav.stem)
            if prompt is None:
                flags.append(Flag(rel, "no prompt with this id"))
                continue
            if prompt.split != spk.split or prompt.language not in spk.languages:
                flags.append(
                    Flag(
                        rel,
                        f"a {prompt.split}/{prompt.language} prompt for a "
                        f"{spk.split} speaker of {list(spk.languages)}",
                    )
                )
                continue
            try:
                audio = read_audio(wav)
            except AudioError as exc:
                flags.append(Flag(rel, str(exc)))
                continue
            problem = check_recording(audio, prompt.text)
            if problem is not None:
                flags.append(Flag(rel, problem))
                continue
            dest = target / f"{prompt.prompt_id}.wav"
            write_wav(dest, resample(audio, IN_RATE))
            utterances.append(
                Utterance.from_prompt(
                    prompt,
                    source="human",
                    speaker=spk.speaker_id,
                    path=dest.relative_to(out.parent).as_posix(),
                    sha256=file_sha256(dest),
                    seconds=audio.seconds,
                )
            )
    return utterances, flags


# ------------------------------------------------------------------------- synthetic


def voice_splits(
    voices: Sequence[str], counts: dict[Literal["val", "test"], int], salt: str
) -> dict[str, Literal["val", "test"]]:
    """The first ``counts["val"]`` voices by salted hash go to val, the next to test."""
    ranked = sorted(voices, key=lambda v: hash_unit(salt, v))
    need = counts["val"] + counts["test"]
    if len(ranked) < need:
        raise SourceError(f"{need} synthetic voices needed, {len(ranked)} configured")
    out: dict[str, Literal["val", "test"]] = dict.fromkeys(ranked[: counts["val"]], "val")
    out |= dict.fromkeys(ranked[counts["val"] : need], "test")
    return out


def voice_slug(voice: str) -> str:
    return "-".join(voice.lower().split())


Speak = Callable[[str, str, str], Audio]  # (text, language, voice) -> audio


def synthesize_prompts(
    prompts: Iterable[Prompt],
    speak: Speak,
    model_key: str,
    voices: dict[str, dict[str, Literal["val", "test"]]],
    out: Path,
    *,
    rules: ClipRules,
    validators: Mapping[str, Transcribe],
    rejected: Path,
    previous: Mapping[tuple[str, str], ClipCheck] | None = None,
) -> tuple[list[Utterance], list[ClipCheck]]:
    """Each prompt read by one voice of its own split (chosen by a hash of the prompt),
    checked (``checks.check_clip``) before it may become an utterance.

    A new clip is written under ``rejected`` and moves to ``out`` only once it passes, so
    no unchecked clip is ever in the dataset folder. A clip already on disk is not spoken
    again; its stored result (``previous``) is reused when made under the same rules for
    the same audio, and it is checked again otherwise (and moved if its verdict changes).
    """
    previous = previous or {}
    utterances: list[Utterance] = []
    checks: list[ClipCheck] = []
    for p in prompts:
        pool = sorted(v for v, s in voices[p.language].items() if s == p.split)
        voice = pool[int(hash_unit("voice", p.prompt_id) * len(pool))]
        speaker = f"{model_key}-{p.language}-{voice_slug(voice)}"
        dest = out / speaker / f"{p.prompt_id}.wav"
        held = rejected / speaker / f"{p.prompt_id}.wav"
        if dest.is_file():
            current = dest
        elif held.is_file():
            current = held
        else:
            write_wav(held, resample(speak(p.text, p.language, voice), IN_RATE))
            current = held
        audio = read_wav(current)
        sha = file_sha256(current)
        result = previous.get((speaker, p.prompt_id))
        if result is None or result.rules != rules.key or result.sha256 != sha:
            result = check_clip(
                p, audio, speaker=speaker, sha256=sha, rules=rules, validators=validators
            )
        checks.append(result)
        target = dest if result.passed else held
        if current != target:
            target.parent.mkdir(parents=True, exist_ok=True)
            current.replace(target)
        if result.passed:
            utterances.append(
                Utterance.from_prompt(
                    p,
                    source="synthetic",
                    speaker=speaker,
                    path=dest.relative_to(out.parent).as_posix(),
                    sha256=sha,
                    seconds=audio.seconds,
                )
            )
    return utterances, checks


# ------------------------------------------------------------------------- public sets


@dataclass(frozen=True)
class PublicItem:
    utt_id: str
    speaker: str | None
    language: str
    audio: Path
    text: str


def read_mls(folder: Path, language: str) -> list[PublicItem]:
    """An MLS split folder (``transcripts.txt``, ``audio/<spk>/<book>/<utt>.<ext>``)."""
    transcripts = folder / "transcripts.txt"
    if not transcripts.is_file():
        raise SourceError(f"{transcripts} not found: download MLS first (see the data card)")
    out = []
    for line in transcripts.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        utt, text = line.split("\t", 1)
        speaker, book, _ = utt.split("_", 2)
        matches = sorted((folder / "audio" / speaker / book).glob(f"{utt}.*"))
        if matches:
            out.append(PublicItem(utt, speaker, language, matches[0], text.strip()))
    return out


def read_fleurs(folder: Path, language: str) -> list[PublicItem]:
    """A FLEURS language folder (``test.tsv``, ``audio/test/<file>``); no speaker ids."""
    tsv = folder / "test.tsv"
    if not tsv.is_file():
        raise SourceError(f"{tsv} not found: download FLEURS first (see the data card)")
    out = []
    for line in tsv.read_text(encoding="utf-8").splitlines():
        cols = line.split("\t")
        if len(cols) < 4:
            continue
        path = folder / "audio" / "test" / cols[1]
        if path.is_file():
            out.append(
                PublicItem(
                    f"fleurs-{language}-{cols[0]}-{path.stem}",
                    None,
                    language,
                    path,
                    cols[2].strip(),
                )
            )
    return out


def select_public(
    items: Iterable[PublicItem], *, salt: str, val_fraction: float, per_split: dict[str, int]
) -> list[tuple[PublicItem, Literal["val", "test"]]]:
    """Speaker-hash splits, then the first utterances by a salted hash, up to each budget."""
    chosen: dict[str, list[tuple[float, PublicItem]]] = {"val": [], "test": []}
    for item in items:
        if item.speaker is None:
            raise SourceError("speaker-disjoint selection needs speaker ids")
        split = split_by_hash(salt, f"{item.language}:{item.speaker}", val_fraction)
        chosen[split].append((hash_unit(salt, item.utt_id), item))
    out: list[tuple[PublicItem, Literal["val", "test"]]] = []
    for split in ("val", "test"):
        ranked = sorted(chosen[split], key=lambda x: x[0])[: per_split[split]]
        out += [(item, split) for _, item in ranked]
    return out


def public_utterance(
    item: PublicItem, split: Literal["val", "test"], out: Path, *, fleurs: bool
) -> Utterance:  # pragma: no cover - reads compressed audio through miniaudio
    dest = out / item.language / f"{item.utt_id}.wav"
    if not dest.is_file():
        write_wav(dest, resample(read_audio(item.audio), IN_RATE))
    seconds = (dest.stat().st_size - 44) / (2 * IN_RATE)
    return Utterance(
        utt_id=item.utt_id if fleurs else f"mls-{item.language}-{item.utt_id}",
        set="fleurs_test" if fleurs else "public_read",
        source="fleurs" if fleurs else "public",
        speaker=item.speaker or "unknown",
        split=split,
        language=item.language,
        path=dest.relative_to(out.parent).as_posix(),
        sha256=file_sha256(dest),
        seconds=round(seconds, 3),
        text=item.text,
        speaker_overlap_unknown=fleurs,
    )


# ------------------------------------------------------------------------- noise


class NoiseEntry(_Frozen):
    path: str
    source: str
    category: str
    licence: str
    attribution: str


class NoiseManifest(_Frozen):
    files: tuple[NoiseEntry, ...]


def read_noise(
    noise_dir: Path,
    *,
    allowed: Sequence[str],
    categories: Sequence[str],
    salt: str,
    val_fraction: float,
) -> list[NoiseFile]:
    path = noise_dir / NOISE_MANIFEST
    if not path.is_file():
        return []
    try:
        manifest = NoiseManifest.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (ValidationError, yaml.YAMLError) as exc:
        raise SourceError(f"{path} is invalid: {exc}") from exc
    out = []
    for e in manifest.files:
        if e.licence not in allowed:
            raise SourceError(f"{e.path}: licence {e.licence} is not allowed ({list(allowed)})")
        if e.category not in categories:
            raise SourceError(f"{e.path}: unknown category {e.category}")
        file = noise_dir / e.path
        if not file.is_file():
            raise SourceError(f"{file} is listed but missing")
        noise_id = f"{e.source.lower()}-{Path(e.path).stem}"
        out.append(
            NoiseFile(
                noise_id=noise_id,
                path=e.path,
                source=e.source,
                category=e.category,
                licence=e.licence,
                attribution=e.attribution,
                split=split_by_hash(salt, noise_id, val_fraction),
                sha256=file_sha256(file),
            )
        )
    ids = [n.noise_id for n in out]
    if len(ids) != len(set(ids)):
        raise SourceError(f"{path}: two files share a noise id")
    return out
