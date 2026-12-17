"""``noticewise speech``: Step 4 speech commands.

Heavy imports (numpy audio, MLX) happen inside the commands. ``toolkit_factory`` is the one
place real models are loaded; tests replace it with the fakes.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

import typer

from noticewise.config import ConfigError, find_project_root

if TYPE_CHECKING:
    from noticewise.speech.asr import Recognizer
    from noticewise.speech.config import SpeechConfig
    from noticewise.speech.data.checks import Transcribe
    from noticewise.speech.data.sources import Speak
    from noticewise.speech.evals.run import Toolkit
    from noticewise.speech.schema import Audio
    from noticewise.speech.tts import Synthesizer

speech_app = typer.Typer(help="Speech in and out (Step 4).", no_args_is_help=True)

ConfigOpt = Annotated[
    Path | None,
    typer.Option("--config", "-c", dir_okay=False, help="Defaults to configs/speech.yaml."),
]


def toolkit_factory(cfg: SpeechConfig, root: Path) -> Toolkit:  # pragma: no cover - real models
    from noticewise.speech.evals.toolkit import RealToolkit

    return RealToolkit(cfg, root).toolkit()


def _fail(exc: Exception) -> typer.Exit:
    typer.echo(f"error: {exc}", err=True)
    return typer.Exit(code=1)


def _load(config: Path | None) -> tuple[SpeechConfig, Path]:
    from noticewise.speech.config import load_speech_config

    root = find_project_root()
    return load_speech_config(config, root=root), root


@speech_app.command("check")
def check_cmd(config: ConfigOpt = None) -> None:
    """Validate the config: models declared, licences, languages covered."""
    try:
        cfg, _ = _load(config)
    except ConfigError as exc:
        raise _fail(exc) from exc
    for key, m in cfg.models.items():
        state = "ok" if m.enabled else f"excluded ({m.disabled_reason})"
        typer.echo(f"{key:20} {m.role:12} {m.licence:14} {','.join(m.languages):10} {state}")
    typer.echo(f"languages: {', '.join(cfg.languages)}; config {cfg.config_sha256[:12]}")


@speech_app.command("script")
def script_cmd(config: ConfigOpt = None) -> None:
    """Write prompts.jsonl and the readable recording scripts from the 2C notices."""
    from noticewise.data.dataset.build import BuildError
    from noticewise.speech.data.build import run_script

    try:
        cfg, root = _load(config)
        prompts = run_script(cfg, root)
    except (ConfigError, BuildError) as exc:
        raise _fail(exc) from exc
    typer.echo(f"{len(prompts)} prompts -> {cfg.paths.audio}")


@speech_app.command("build-audio")
def build_audio_cmd(
    config: ConfigOpt = None,
    synthetic: Annotated[
        bool, typer.Option("--synthetic", help="Synthesise the prompts with the voices model.")
    ] = False,
    fake: Annotated[
        bool, typer.Option("--fake", help="Synthesise with tone voices (no model; tests).")
    ] = False,
) -> None:
    """Ingest recordings, synthesise and check prompts, read noise; write the manifest."""
    from noticewise.speech.data.build import (
        AudioBuildError,
        Synth,
        clip_rules,
        run_conditions,
        run_sources,
        synthetic_voices,
    )
    from noticewise.speech.data.checks import TONE_SECONDS_PER_CHAR
    from noticewise.speech.data.sources import SourceError
    from noticewise.speech.fake import ToneRecognizer

    try:
        cfg, root = _load(config)
        synth = None
        rules = clip_rules(cfg)
        if fake:
            voices = {lang: {"tone-a": "val", "tone-b": "test"} for lang in cfg.languages}
            tone = _transcriber(ToneRecognizer())
            synth = Synth(
                "tone",
                _speaker(None),
                voices,  # type: ignore[arg-type]
                replace(rules, seconds_per_char=TONE_SECONDS_PER_CHAR),
                dict.fromkeys(rules.validators, tone),
            )
        elif synthetic:  # pragma: no cover - real models
            kit = toolkit_factory(cfg, root)
            key = next(k for k, m in cfg.models.items() if m.role == "synth_voices")
            synth = Synth(
                key,
                _speaker(kit.synthesizer(key)),
                synthetic_voices(cfg, key),
                rules,
                {k: _transcriber(kit.recognizer(k, False)) for k in rules.validators},
            )
        manifest = run_conditions(cfg, run_sources(cfg, synth=synth))
    except (ConfigError, AudioBuildError, SourceError) as exc:
        raise _fail(exc) from exc
    typer.echo(json.dumps(manifest, indent=2, sort_keys=True))


def _transcriber(recognizer: Recognizer) -> Transcribe:
    from noticewise.speech.numbers import as_lang

    def run(audio: Audio, lang: str) -> str:
        return recognizer.transcribe(audio, as_lang(lang)).text

    return run


def _speaker(synthesizer: Synthesizer | None) -> Speak:
    from noticewise.speech.cascade import speak
    from noticewise.speech.fake import ToneSynthesizer
    from noticewise.speech.numbers import as_lang

    synth = synthesizer if synthesizer is not None else ToneSynthesizer()

    def run(text: str, lang: str, voice: str) -> Audio:
        return speak(synth, text, as_lang(lang), voice).audio

    return run


SplitOpt = Literal["val", "test"]


@speech_app.command("run")
def run_cmd(
    split: Annotated[SplitOpt, typer.Option("--split", help="val (selection) or test.")],
    config: ConfigOpt = None,
    rerun_reason: Annotated[str | None, typer.Option("--rerun-reason")] = None,
) -> None:
    """Val selection, or the single frozen test run (recorded in the ledger)."""
    from noticewise.speech.evals.campaign import run_test, run_val
    from noticewise.speech.evals.freeze import FreezeError
    from noticewise.speech.evals.latency import latency_file

    try:
        cfg, root = _load(config)
        toolkit = toolkit_factory(cfg, root)
        progress = lambda msg: typer.echo(msg, err=True)  # noqa: E731
        if split == "val":
            lat_path = latency_file(cfg.paths.results)
            lat = json.loads(lat_path.read_text(encoding="utf-8")) if lat_path.is_file() else {}
            latency = {
                name.split("+")[0] if "+" in name else name: r["first_audio_median_s"]
                for name, r in lat.items()
                if r.get("first_audio_median_s") is not None
            }
            out = run_val(cfg, toolkit, root, latency=latency, progress=progress)
        else:
            out = run_test(cfg, toolkit, root, rerun_reason=rerun_reason, progress=progress)
    except (ConfigError, FreezeError, FileNotFoundError) as exc:
        raise _fail(exc) from exc
    typer.echo(json.dumps(out.get("winners", out.get("cascade")), indent=2, sort_keys=True))


@speech_app.command("freeze")
def freeze_cmd(config: ConfigOpt = None) -> None:
    """Freeze the val winners, tau and the TTS guard into configs/speech.yaml."""
    from noticewise.speech.config import DEFAULT_SPEECH_CONFIG, TtsGuardCalibration
    from noticewise.speech.evals.campaign import read_selection
    from noticewise.speech.evals.freeze import FreezeError, freeze

    try:
        cfg, root = _load(config)
        sel = read_selection(cfg)
        block = freeze(
            config or root / DEFAULT_SPEECH_CONFIG,
            sel["winners"],
            sel["tau"],
            sel["tau_note"],
            tts_guard=TtsGuardCalibration(
                seconds_per_char=sel["tts_guard"]["seconds_per_char"],
                ratio=sel["tts_guard"]["ratio"],
                note=sel["tts_guard"]["note"],
            ),
            root=root,
        )
    except (ConfigError, FreezeError, FileNotFoundError) as exc:
        raise _fail(exc) from exc
    typer.echo(f"frozen: {block.cascade}, tau {block.tau}, TTS guard {block.tts_guard.ratio}")


@speech_app.command("latency")
def latency_cmd(
    asr: Annotated[str, typer.Option("--asr")],
    end_of_turn: Annotated[str, typer.Option("--end-of-turn")] = "silence_500",
    config: ConfigOpt = None,
) -> None:
    """A short cool-start latency run of one cascade setting (val questions)."""
    from noticewise.speech.evals.campaign import Workspace
    from noticewise.speech.evals.latency import latency_file, measure

    try:
        cfg, root = _load(config)
        result = measure(
            Workspace(cfg, root),
            toolkit_factory(cfg, root),
            asr=asr,
            end_of_turn=end_of_turn,
            n=cfg.latency.utterances,
            cooldown_s=cfg.latency.cooldown_s,
        )
    except ConfigError as exc:
        raise _fail(exc) from exc
    path = latency_file(cfg.paths.results)
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    data[result["system"]] = result
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    typer.echo(f"{result['system']}: first audio median {result['first_audio_median_s']} s")


@speech_app.command("report")
def report_cmd(config: ConfigOpt = None) -> None:
    """Rewrite the generated blocks of docs/results/step4_speech.md."""
    from noticewise.speech.evals.report import REPORT_FILE, render_blocks, update_report

    try:
        cfg, _ = _load(config)
    except ConfigError as exc:
        raise _fail(exc) from exc
    path = cfg.paths.results / REPORT_FILE
    update_report(path, render_blocks(cfg))
    typer.echo(f"report -> {path}")


@speech_app.command("say")
def say_cmd(
    text: Annotated[str, typer.Argument(help="An ISO date, an amount, an id or a phone.")],
    kind: Annotated[Literal["date", "money", "id", "phone"], typer.Option("--kind")],
    lang: Annotated[Literal["en", "es"], typer.Option("--lang")] = "en",
) -> None:
    """Show what the verbaliser hands the TTS, and what ITN reads back."""
    from noticewise.speech.itn import extract
    from noticewise.speech.verbalize import say_date, say_id, say_money, say_phone

    if kind == "date":
        spoken = say_date(text, lang)
    elif kind == "money":
        spoken = say_money(text, lang)
    elif kind == "id":
        spoken = say_id(text, lang)
    else:
        spoken = say_phone(text, lang)
    typer.echo(spoken)
    reading = extract(kind, spoken, lang)
    if reading.unparseable:
        typer.echo(f"read back: unparseable {list(reading.unparseable)}")
    else:
        typer.echo(f"read back: {list(reading.values)}")
