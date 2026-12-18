"""The Step 4 campaign: val selection, then one frozen test run (the Step 3 discipline).

Val (``run_val``):

1. ASR stage: each candidate with the base end-of-turn rule on every val condition;
2. end-of-turn stage: each rule with the ASR winner, on the question and entity sentences;
3. tau for the abstention policy on the winner's entity sentences;
4. the val TTS round trip, measured without limits, and the runaway guard calibrated on it;
5. ``selection.json`` and the val metrics. Freezing is a separate command.

Test (``run_test``), refused unless frozen and recorded in the ledger:

- the frozen cascade on every test condition (FLEURS included, labelled), with answers;
- the end-to-end design on every test question condition;
- the TTS round trip for every answerable question in both languages, verbalised, and the
  end-to-end answers' round trip, behind the frozen runaway guard;
- the declared ablations and size points, each once.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Final

from noticewise.data.schema import Notice
from noticewise.evals.cache import JsonCache
from noticewise.speech.config import SpeechConfig
from noticewise.speech.data.build import NOISE_FILE, eval_notices
from noticewise.speech.data.corpus import (
    Condition,
    NoiseFile,
    Utterance,
    read_conditions,
    read_jsonl,
    read_utterances,
)
from noticewise.speech.data.scripts import SPEECH_SPLIT_OF
from noticewise.speech.evals.freeze import (
    LEDGER_FILE,
    finish_test_run,
    require_frozen,
    start_test_run,
)
from noticewise.speech.evals.metrics import (
    HEADLINE,
    breakdown,
    calibrate_guard,
    calibration,
    choose_tau,
    risk_coverage,
    summarize,
    trip_breakdown,
)
from noticewise.speech.evals.run import (
    TURN_SETS,
    Row,
    Toolkit,
    TripRow,
    add_cascade_answers,
    answer_texts,
    e2e_answer_items,
    run_asr,
    run_e2e,
    run_roundtrip,
    write_rows,
)
from noticewise.speech.evals.select import choose, pooled
from noticewise.speech.tts import RunawayLimits, guard_limits

SELECTION_FILE: Final = "selection.json"
ENTITY_METRICS: Final = ("entity_accuracy", "wrong_entities_passed", "entity_unparseable")
METRICS_DIR: Final = "step4_metrics"
Progress = Callable[[str], None]


class Workspace:
    """Everything a run reads: utterances, conditions, noise, notices and their splits."""

    def __init__(self, cfg: SpeechConfig, root: Path) -> None:
        self.cfg = cfg
        self.root = root
        self.utterances = read_utterances(cfg.paths.audio)
        self.conditions = read_conditions(cfg.paths.audio)
        self.noise = {
            n["noise_id"]: NoiseFile(**n) for n in read_jsonl(cfg.paths.audio / NOISE_FILE)
        }
        pairs = eval_notices(cfg, root)
        self.notices: dict[str, Notice] = {n.notice_id: n for n, _ in pairs}
        self.notice_split = {
            n.notice_id: SPEECH_SPLIT_OF[s] for n, s in pairs if s in SPEECH_SPLIT_OF
        }
        self.cache = JsonCache(cfg.paths.cache)

    def split(
        self, split: str, sets: Sequence[str] | None = None
    ) -> tuple[list[Utterance], list[Condition]]:
        utts = [u for u in self.utterances if u.split == split and (sets is None or u.set in sets)]
        ids = {u.utt_id for u in utts}
        return utts, [c for c in self.conditions if c.utt_id in ids]


def _cascade_rows(
    ws: Workspace,
    toolkit: Toolkit,
    split: str,
    asr: str,
    end_of_turn: str,
    *,
    sets: Sequence[str] | None = None,
    detect_language: bool = False,
) -> list[Row]:
    utts, conds = ws.split(split, sets)
    rows = run_asr(
        ws.cfg,
        toolkit,
        ws.cache,
        asr_key=asr,
        end_of_turn=end_of_turn,
        utterances=utts,
        conditions=conds,
        noise=ws.noise,
        detect_language=detect_language,
    )
    return add_cascade_answers(
        rows, toolkit, ws.cache, intent_key=ws.cfg.cascade.intent, notices=ws.notices
    )


def run_metrics(rows: Sequence[Row], cfg: SpeechConfig) -> dict[str, Any]:
    sel = cfg.selection
    human_like = [r for r in rows if not r.speaker_overlap_unknown]
    return {
        "overall_by_source": breakdown(human_like, sel, "source"),
        "by_language_snr_source": breakdown(rows, sel, "language", "snr", "source"),
        "by_language_set_source": breakdown(rows, sel, "language", "set", "source"),
        "by_category": breakdown(rows, sel, "category", "source"),
        "entities_by_kind": breakdown(
            [r for r in rows if r.entity_outcome],
            sel,
            "language",
            "entity_kind",
            "source",
            names=ENTITY_METRICS,
        ),
        "entities_by_style": breakdown(
            [r for r in rows if r.entity_outcome],
            sel,
            "language",
            "style",
            "source",  # never pooled across sources (synthetic is secondary)
            names=ENTITY_METRICS,
        ),
        "intent": breakdown(
            [r for r in rows if r.intent_type],
            sel,
            "language",
            "source",
            names=("intent_accuracy", "unclear_rate"),
        ),
        "risk_coverage": risk_coverage(pooled(rows, sel)),
        "calibration": calibration(pooled(rows, sel)),
    }


def _dump(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def _save(ws: Workspace, folder: Path, rows: Sequence[Row]) -> dict[str, Any]:
    write_rows(folder / "rows.jsonl", rows)
    metrics = run_metrics(rows, ws.cfg)
    _dump(folder / "metrics.json", metrics)
    return metrics


def run_val(
    cfg: SpeechConfig,
    toolkit: Toolkit,
    root: Path,
    *,
    latency: dict[str, float] | None = None,
    progress: Progress = lambda _: None,
) -> dict[str, Any]:
    ws = Workspace(cfg, root)
    runs = cfg.paths.runs / "val"
    stages: list[dict[str, Any]] = []
    winners = dict(cfg.cascade.base)
    for stage in cfg.cascade.stages:
        candidates: dict[str, list[Row]] = {}
        for v in stage.values:
            settings = {**winners, stage.knob: v}
            name = f"{settings['asr']}+{settings['end_of_turn']}"
            progress(f"val {stage.knob}={v}")
            sets = None if stage.knob == "asr" else tuple(TURN_SETS)
            rows = _cascade_rows(
                ws, toolkit, "val", settings["asr"], settings["end_of_turn"], sets=sets
            )
            _save(ws, runs / name, rows)
            candidates[v] = rows
        result = choose(candidates, cfg.selection, latency)
        winners[stage.knob] = result["winner"]
        stages.append({"knob": stage.knob, **result})
    final = _cascade_rows(ws, toolkit, "val", winners["asr"], winners["end_of_turn"])
    tau, note = choose_tau(
        pooled(final, cfg.selection), cfg.selection.tau_grid, cfg.selection.target_selective_risk
    )
    progress("val round trip (TTS guard calibration)")
    judges = (winners["asr"], cfg.judge_for(winners["asr"]))
    trips = _trips(ws, toolkit, judges, verbalize=True, split="val", limits=None)
    write_rows(runs / "roundtrip.jsonl", trips)
    guard = calibrate_guard(trips, cfg.tts_guard)
    selection = {
        "winners": winners,
        "stages": stages,
        "tau": tau,
        "tau_note": note,
        "tts_guard": guard,
        "roundtrip": trip_breakdown(trips, cfg.selection, "language"),
        "headline": summarize(pooled(final, cfg.selection), cfg.selection, HEADLINE),
    }
    _dump(runs / SELECTION_FILE, selection)
    _dump(
        cfg.paths.results / METRICS_DIR / "val.json",
        {
            "winners": winners,
            "tau": tau,
            "tts_guard": guard,
            "roundtrip": selection["roundtrip"],
            "headline": selection["headline"],
        },
    )
    return selection


def read_selection(cfg: SpeechConfig) -> dict[str, Any]:
    path = cfg.paths.runs / "val" / SELECTION_FILE
    if not path.is_file():
        raise FileNotFoundError(f"{path}: run val selection first")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _trips(
    ws: Workspace,
    toolkit: Toolkit,
    judges: tuple[str, str],
    *,
    verbalize: bool,
    limits: RunawayLimits | None,
    split: str = "test",
) -> list[TripRow]:
    items = answer_texts(ws.notices, ws.notice_split, split, ws.cfg.languages, verbalize=verbalize)
    return run_roundtrip(
        toolkit,
        ws.cache,
        design="cascade",
        tts_key=ws.cfg.cascade.tts,
        judges=judges,
        items=items,
        split=split,
        verbalized=verbalize,
        limits=limits,
    )


def run_test(
    cfg: SpeechConfig,
    toolkit: Toolkit,
    root: Path,
    *,
    rerun_reason: str | None = None,
    progress: Progress = lambda _: None,
) -> dict[str, Any]:
    frozen = require_frozen(cfg, root)
    limits = guard_limits(cfg.tts_guard, frozen.tts_guard)
    ws = Workspace(cfg, root)
    asr, eot = frozen.cascade["asr"], frozen.cascade["end_of_turn"]
    judges = (asr, cfg.judge_for(asr))
    ledger = cfg.paths.results / LEDGER_FILE
    models = {
        k: toolkit.model_ids(k)
        for k in {asr, *judges, cfg.cascade.intent, cfg.cascade.tts, cfg.e2e.model}
    }
    started = start_test_run(
        ledger,
        design="all",
        settings=dict(frozen.cascade),
        cfg=cfg,
        root=root,
        models=models,
        rerun_reason=rerun_reason,
    )
    runs = cfg.paths.runs / "test"
    progress("test cascade")
    cascade = _cascade_rows(ws, toolkit, "test", asr, eot)
    out: dict[str, Any] = {
        "cascade": summarize(pooled(cascade, cfg.selection), cfg.selection, HEADLINE)
    }
    _save(ws, runs / "cascade", cascade)
    progress("test end to end")
    utts, conds = ws.split("test", ("questions",))
    e2e = run_e2e(
        cfg,
        toolkit,
        ws.cache,
        utterances=utts,
        conditions=conds,
        noise=ws.noise,
        notices=ws.notices,
    )
    _save(ws, runs / "e2e", e2e)
    out["e2e"] = summarize(
        pooled(e2e, cfg.selection), cfg.selection, ("answer_accuracy", "wrong_values_spoken")
    )
    progress("test round trip")
    trips = _trips(ws, toolkit, judges, verbalize=True, limits=limits)
    trips += run_roundtrip(
        toolkit,
        ws.cache,
        design="e2e",
        tts_key=cfg.e2e.tts,
        judges=judges,
        items=e2e_answer_items(e2e, ws.notices),
        split="test",
        verbalized=False,
        limits=limits,
    )
    ablations: dict[str, Any] = {}
    for ablation in cfg.ablations:
        progress(f"ablation {ablation}")
        if ablation == "verbalizer_off":
            trips += _trips(ws, toolkit, judges, verbalize=False, limits=limits)
        elif ablation == "language_auto":
            rows = _cascade_rows(ws, toolkit, "test", asr, eot, detect_language=True)
            _save(ws, runs / "ablation_language_auto", rows)
            ablations[ablation] = summarize(pooled(rows, cfg.selection), cfg.selection, HEADLINE)
        elif ablation == "silence_timeout" and eot == "smart_turn":
            rows = _cascade_rows(ws, toolkit, "test", asr, "silence_500", sets=tuple(TURN_SETS))
            _save(ws, runs / "ablation_silence_timeout", rows)
            ablations[ablation] = summarize(pooled(rows, cfg.selection), cfg.selection, HEADLINE)
        elif ablation == "whisper_4bit" and asr == "whisper_turbo":
            rows = _cascade_rows(ws, toolkit, "test", "whisper_turbo_4bit", eot)
            _save(ws, runs / "ablation_whisper_4bit", rows)
            ablations[ablation] = summarize(pooled(rows, cfg.selection), cfg.selection, HEADLINE)
    for size in cfg.cascade.size_points:
        if size == asr or (size == "whisper_turbo_4bit" and "whisper_4bit" in ablations):
            continue
        progress(f"size point {size}")
        rows = _cascade_rows(ws, toolkit, "test", size, eot)
        _save(ws, runs / f"size_{size}", rows)
        ablations[f"size_{size}"] = summarize(pooled(rows, cfg.selection), cfg.selection, HEADLINE)
    write_rows(runs / "roundtrip.jsonl", trips)
    trip_metrics = {
        "overall": trip_breakdown(trips, cfg.selection, "design", "verbalized"),
        "by_language_kind": trip_breakdown(
            trips, cfg.selection, "design", "verbalized", "language", "kind"
        ),
        "by_language": trip_breakdown(trips, cfg.selection, "design", "verbalized", "language"),
    }
    _dump(runs / "roundtrip_metrics.json", trip_metrics)
    out["roundtrip"] = trip_metrics["overall"]
    out["ablations"] = ablations
    _dump(runs / "summary.json", out)
    _dump(cfg.paths.results / METRICS_DIR / "test.json", out)
    finish_test_run(ledger, started, {"cascade": out["cascade"], "e2e": out["e2e"]})
    return out
