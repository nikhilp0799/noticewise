"""``noticewise speech build-audio``: prompts, audio sources and conditions in one folder.

Steps (each a DVC stage):

1. ``script``: ``prompts.jsonl`` from the 2C notices of val and test, plus a readable
   recording script per split and language (``scripts/<split>_<lang>.md``);
2. ``sources``: synthetic voices, ingested recordings, public sets and noise, each
   optional (a source whose folder is empty adds nothing);
3. ``conditions``: ``utterances.jsonl``, ``noise.jsonl``, ``conditions.jsonl`` and
   ``audio_manifest.json`` with counts per split, source and language, and the leak check
   (no speaker and no noise file in two splits). A leak stops the build.

``load_condition`` rebuilds the audio of one condition (the clean file, mixed with its noise
at its SNR and seed), so mixed audio is never stored.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Final, Literal

from noticewise.data.dataset.build import read_splits
from noticewise.data.dataset.config import load_dataset_config
from noticewise.data.schema import Notice
from noticewise.speech.audio import mix_at_snr, read_wav, resample
from noticewise.speech.config import SpeechConfig
from noticewise.speech.data.corpus import (
    CONDITIONS_FILE,
    PROMPTS_FILE,
    UTTERANCES_FILE,
    Condition,
    NoiseFile,
    Utterance,
    conditions_for,
    leaks,
    read_jsonl,
    write_jsonl,
)
from noticewise.speech.data.scripts import Prompt, build_prompts
from noticewise.speech.data.sources import (
    Flag,
    Speak,
    ingest_recordings,
    read_noise,
    synthesize_prompts,
    voice_splits,
)
from noticewise.speech.schema import IN_RATE, Audio

NOISE_FILE: Final = "noise.jsonl"
MANIFEST_FILE: Final = "audio_manifest.json"
FLAGS_FILE: Final = "ingest_flags.jsonl"


class AudioBuildError(Exception):
    """The audio sets cannot be built (a leak, a missing step)."""


def eval_notices(cfg: SpeechConfig, root: Path) -> list[tuple[Notice, str]]:
    """(notice, 2C split) for every notice, from the dataset's splits."""
    items, sources = read_splits(cfg.paths.dataset, root)
    split_of: dict[str, str] = {}
    for item in items:
        split_of.setdefault(item.notice_id, item.split)
    return [(sources[n].notice, split_of[n]) for n in sorted(sources) if n in split_of]


def read_prompts(audio_dir: Path) -> list[Prompt]:
    return [Prompt.from_json(r) for r in read_jsonl(audio_dir / PROMPTS_FILE)]


def script_markdown(prompts: Iterable[Prompt], split: str, lang: str) -> str:
    rows = [p for p in prompts if p.split == split and p.language == lang]
    lines = [
        f"# Recording script: {split}, {lang}",
        "",
        "Read each line once, naturally, as you would ask it. Save each file as",
        "`<prompt id>.wav` in your speaker folder. Protocol: docs/recording_script.md.",
        "",
        "| Prompt id | Read this |",
        "|---|---|",
    ]
    lines += [f"| {p.prompt_id} | {p.text} |" for p in rows]
    return "\n".join(lines) + "\n"


def run_script(cfg: SpeechConfig, root: Path) -> list[Prompt]:
    ds = load_dataset_config(root=root)
    prompts = build_prompts(
        eval_notices(cfg, root),
        cfg.languages,  # type: ignore[arg-type]
        ds.questions.templates,
        cfg.question_templates_es,
    )
    audio = cfg.paths.audio
    write_jsonl(audio / PROMPTS_FILE, (p.to_json() for p in prompts))
    for split in ("val", "test"):
        for lang in cfg.languages:
            path = audio / "scripts" / f"{split}_{lang}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(script_markdown(prompts, split, lang), encoding="utf-8")
    return prompts


def synthetic_voices(cfg: SpeechConfig, key: str) -> dict[str, dict[str, Literal["val", "test"]]]:
    """Per language, each configured voice of ``key`` with its split."""
    model = cfg.model(key)
    return {
        lang: voice_splits(
            model.voices.get(lang, ()), cfg.synthetic.voices_per_split, cfg.splits.salt
        )
        for lang in cfg.languages
    }


@dataclass(frozen=True)
class Synth:
    key: str
    speak: Speak
    voices: dict[str, dict[str, Literal["val", "test"]]]


def run_sources(
    cfg: SpeechConfig,
    *,
    synth: Synth | None = None,
    public: Callable[[], list[Utterance]] | None = None,
) -> tuple[list[Utterance], list[NoiseFile], list[Flag]]:
    audio = cfg.paths.audio
    prompts = read_prompts(audio)
    if not prompts:
        raise AudioBuildError("no prompts: run the script step first")
    by_id = {p.prompt_id: p for p in prompts}
    utterances, flags = ingest_recordings(cfg.paths.recordings, audio / "human", by_id)
    if synth is not None:
        utterances += synthesize_prompts(
            prompts, synth.speak, synth.key, synth.voices, audio / "synthetic"
        )
    if public is not None:
        utterances += public()
    noise = read_noise(
        cfg.paths.noise,
        allowed=cfg.noise.allowed_licences,
        categories=cfg.noise.categories,
        salt=cfg.noise.salt,
        val_fraction=cfg.noise.val_fraction,
    )
    return utterances, noise, flags


def run_conditions(
    cfg: SpeechConfig, utterances: list[Utterance], noise: list[NoiseFile], flags: list[Flag]
) -> dict[str, Any]:
    audio = cfg.paths.audio
    leaked = leaks(utterances, noise)
    if leaked:
        raise AudioBuildError(f"speakers or noise files in two splits: {leaked[:10]}")
    utterances = sorted(utterances, key=lambda u: u.utt_id)
    conditions = conditions_for(utterances, noise, cfg.noise.snr_db, cfg.noise.categories)
    write_jsonl(audio / UTTERANCES_FILE, (u.to_json() for u in utterances))
    write_jsonl(audio / NOISE_FILE, (asdict(n) for n in noise))
    write_jsonl(audio / CONDITIONS_FILE, (c.to_json() for c in conditions))
    write_jsonl(audio / FLAGS_FILE, (asdict(f) for f in flags))
    counts = Counter(f"{u.split}/{u.source}/{u.language}/{u.set}" for u in utterances)
    manifest = {
        "utterances": dict(sorted(counts.items())),
        "speakers": dict(
            sorted(
                Counter(
                    f"{u.split}/{u.source}"
                    for u in {(u.source, u.speaker, u.split): u for u in utterances}.values()
                ).items()
            )
        ),
        "noise_files": dict(sorted(Counter(f"{n.split}/{n.category}" for n in noise).items())),
        "conditions": len(conditions),
        "flagged_recordings": len(flags),
        "leaks": leaked,
    }
    (audio / MANIFEST_FILE).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def load_noise_audio(cfg: SpeechConfig, noise: NoiseFile) -> Audio:
    from noticewise.speech.audio import read_audio

    audio = read_audio(cfg.paths.noise / noise.path)
    return resample(audio, IN_RATE) if audio.rate != IN_RATE else audio


def load_condition(
    cfg: SpeechConfig,
    utterance: Utterance,
    condition: Condition,
    noise: dict[str, NoiseFile],
    cache: dict[str, Audio] | None = None,
) -> tuple[Audio, float | None]:
    """(audio of the condition at 16 kHz, measured SNR or None when clean)."""
    clean = read_wav(cfg.paths.audio / utterance.path)
    if clean.rate != IN_RATE:
        clean = resample(clean, IN_RATE)
    if condition.noise_id is None or condition.snr_db is None:
        return clean, None
    cache = {} if cache is None else cache
    if condition.noise_id not in cache:
        cache[condition.noise_id] = load_noise_audio(cfg, noise[condition.noise_id])
    return mix_at_snr(clean, cache[condition.noise_id], condition.snr_db, condition.seed)
