"""``docs/results/step4_speech.md``: generated tables between GENERATED markers.

Prose is written by hand; ``noticewise speech report`` rewrites only the blocks. Synthetic
speech, recorded people and public read speech are always separate rows, never pooled
(Step 3 rule C5), and FLEURS rows say their speaker overlap is unknown.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from noticewise.evals.freeze import read_ledger
from noticewise.evals.report import BLOCK_RE, num, pct, pct_ci, table, wrap
from noticewise.speech.config import SpeechConfig
from noticewise.speech.data.build import MANIFEST_FILE
from noticewise.speech.evals.campaign import METRICS_DIR, SELECTION_FILE
from noticewise.speech.evals.freeze import LEDGER_FILE
from noticewise.speech.evals.latency import LATENCY_FILE

REPORT_FILE: Final = "step4_speech.md"
SOURCE_LABELS: Final = {
    "synthetic": "synthetic voices",
    "human": "recorded people",
    "public": "public read speech (MLS)",
    "fleurs": "FLEURS (speaker overlap unknown)",
}
BLOCKS: Final = (
    "setup",
    "end_to_end",
    "selection",
    "headline",
    "entities",
    "roundtrip",
    "latency",
    "ablations",
    "curves",
    "ledger",
)
# Checked on the Hugging Face API, 2026-12-13 (plan section 3).
E2E_CANDIDATES: Final = (
    (
        "Qwen2.5-Omni-7B",
        "Apache-2.0",
        "22 GB bf16; no MLX port with the speech head",
        "en, zh",
        "does not fit; no Spanish speech",
    ),
    (
        "Qwen2.5-Omni-3B",
        "Qwen Research (non-commercial)",
        "MLX text-out only",
        "-",
        "licence; no speech out in MLX",
    ),
    ("Qwen3-Omni-30B-A3B", "Apache-2.0", "21.8 GB at 4-bit", "multi", "does not fit 16 GB"),
    ("Nemotron-3-Nano-Omni-30B-A3B", "other", "20.7 GB at 4-bit", "-", "does not fit"),
    (
        "NemotronLabs-VoiceChat-11B",
        "OpenMDW-1.1",
        "9.2 GB at 4-bit",
        "en",
        "over budget, English only",
    ),
    ("Ming-3.0-audio-tiny", "MIT", "8.75 GB at 4-bit", "en, zh", "over budget, no Spanish"),
    ("MiMo-Audio-7B", "MIT", "16 GB bf16, no MLX 4-bit", "en, zh", "does not fit, no Spanish"),
    ("Kimi-Audio-7B", "MIT", "22.6 GB (MLX)", "en, zh", "does not fit"),
    ("Gemma 3n E2B / E4B", "Gemma terms", "10.9 / 15.7 GB", "text only", "no speech out"),
    ("Moshi (moshiko q4)", "CC-BY-4.0", "5.2 GB", "en", "takes no text context"),
    (
        "LFM2.5-Audio-1.5B",
        "LFM Open License 1.0",
        "1.8 GB at 4-bit",
        "en",
        "not permissive (free under $10M revenue), English only",
    ),
)


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def block_setup(cfg: SpeechConfig) -> str:
    rows = []
    for key, m in cfg.models.items():
        status = "used" if m.enabled else f"excluded: {m.disabled_reason}"
        rows.append(
            [
                key,
                m.role,
                f"`{m.repo}@{m.revision[:7]}`",
                m.licence,
                num(m.size_gb, 2),
                ", ".join(m.languages),
                status,
            ]
        )
    return (
        f"Languages: {', '.join(cfg.languages)}.\n\n"
        + table(["Key", "Role", "Weights", "Licence", "GB", "Languages", "Status"], rows)
        + "\n\n"
        + synthetic_checks_text(cfg)
    )


def synthetic_checks_text(cfg: SpeechConfig) -> str:
    """The synthetic clip checks, from the audio manifest: rejections by reason, each
    validator's own pass rate, and rejections per voice and language, with flags."""
    manifest = _json(cfg.paths.audio / MANIFEST_FILE)
    if manifest is None or "synthetic_checked" not in manifest:
        return "Synthetic clips: not built yet."
    checks = cfg.synthetic.checks
    checked, rejected = manifest["synthetic_checked"], manifest["synthetic_rejected"]
    lo, hi = checks.seconds_per_char
    parts = [
        f"Synthetic clips: {checked} checked, {sum(rejected.values())} rejected and never "
        f"used (length {lo:g}-{hi:g} s per spoken character plus {checks.pad_s:g} s; read "
        f"back by any of {', '.join(checks.asr)}: entities exactly, questions without one "
        f"within WER {checks.max_wer:g})."
    ]
    parts += [f"**Flag:** {flag}" for flag in manifest.get("synthetic_flags", [])]
    if rejected:
        rows = [[*key.split("/"), str(n)] for key, n in rejected.items()]
        parts.append(table(["Split", "Language", "Kind", "Reason", "Rejected"], rows))
    validators = manifest.get("synthetic_validators", {})
    if validators:
        rows = [
            [*key.split("/"), pct(v["rate"]), f"{v['read_back']} of {v['transcribed']}"]
            for key, v in validators.items()
        ]
        parts.append(
            "Each validator on its own (clips of the right length):\n\n"
            + table(["Validator", "Language", "Read back", "Clips"], rows)
        )
    voices = manifest.get("synthetic_by_voice", {})
    if voices:
        rows = [
            [
                speaker,
                v["language"],
                pct(v["rate"]),
                f"{v['rejected']} of {v['checked']}",
                "over the limit" if v["flagged"] else "",
            ]
            for speaker, v in voices.items()
        ]
        parts.append(
            f"Rejections per voice and language (flagged over "
            f"{checks.flag_rejection_rate:.0%}; rejected prompts are not synthesised "
            "again):\n\n" + table(["Voice", "Language", "Rejected", "Clips", "Flag"], rows)
        )
    return "\n\n".join(parts)


def block_end_to_end() -> str:
    return (
        "No small speech-in, speech-out model fits 16 GB with a permissive licence and "
        "Spanish speech output (checked 2026-12-13). The comparison design is therefore "
        "Voxtral-Mini-3B (audio in, text out) followed by the cascade's TTS.\n\n"
        + table(
            ["Model", "Licence", "Size", "Speech out", "Verdict"], [list(r) for r in E2E_CANDIDATES]
        )
    )


def block_selection(cfg: SpeechConfig) -> str:
    sel = _json(cfg.paths.runs / "val" / SELECTION_FILE)
    if sel is None:
        return "Not run yet."
    parts = []
    for stage in sel["stages"]:
        rows = [
            [
                name,
                pct_ci(t.get("wrong_entities_passed")),
                pct_ci(t.get("entity_accuracy")),
                pct_ci(t.get("wer")),
                num(t.get("first_audio_median_s", {}).get("value"), 2),
            ]
            for name, t in stage["table"].items()
        ]
        parts.append(
            f"**{stage['knob']}** (winner: {stage['winner']})\n\n"
            + table(
                ["Candidate", "Wrong entities passed", "Entity accuracy", "WER", "First audio (s)"],
                rows,
            )
        )
    parts.append(f"Tau: {sel['tau']} ({sel['tau_note']}).")
    guard = sel.get("tts_guard")
    if guard is not None:
        rate = ", ".join(f"{k} {v * 1000:.0f} ms" for k, v in guard["seconds_per_char"].items())
        parts.append(
            f"**TTS runaway guard** (val round trip): median per character {rate}; "
            f"{guard['note']}.\n\n"
            + table(
                ["Ratio", "Good sentences rejected", "Failed-answer sentences caught"],
                [
                    [
                        num(t["ratio"], 2),
                        pct(t["false_trip_rate"]),
                        f"{t['caught']} of {t['failed_sentences']}",
                    ]
                    for t in guard["table"]
                ],
            )
        )
    return "\n\n".join(parts)


REAL_ONLY: Final = (
    "Headline: real recordings only (recorded people, public read speech, FLEURS). "
    "Synthetic voices are secondary: they add volume for intent and entities, and are "
    "never pooled with real speech or used as a headline result."
)
NO_REAL: Final = "No real recordings in this run yet."


def split_sources(by: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """(real, synthetic) groups of a breakdown keyed ``.../source``."""
    real = {k: v for k, v in by.items() if k.rsplit("/", 1)[-1] != "synthetic"}
    synthetic = {k: v for k, v in by.items() if k.rsplit("/", 1)[-1] == "synthetic"}
    return real, synthetic


def _two_tables(title: str, by: Mapping[str, Any], heads: list[str], names: tuple[str, ...]) -> str:
    """The real rows under ``title``, then the synthetic rows, marked secondary."""
    real, synthetic = split_sources(by)
    out = f"**{title}**\n\n" + (table(heads, _metric_rows(real, names)) if real else NO_REAL)
    if synthetic:
        out += f"\n\n*{title}, synthetic voices (secondary, not a headline result)*\n\n" + table(
            heads, _metric_rows(synthetic, names)
        )
    return out


def _metric_rows(by: Mapping[str, Any], names: tuple[str, ...]) -> list[list[str]]:
    out = []
    for key, m in by.items():
        label = "/".join(SOURCE_LABELS.get(p, p) for p in key.split("/"))
        n = max((m[k].get("n") or 0) for k in names)
        out.append([label, *(pct_ci(m.get(k)) for k in names), num(n)])
    return out


def block_headline(cfg: SpeechConfig) -> str:
    cascade = _json(cfg.paths.runs / "test" / "cascade" / "metrics.json")
    e2e = _json(cfg.paths.runs / "test" / "e2e" / "metrics.json")
    if cascade is None:
        return "Not run yet."
    names = (
        "wrong_values_spoken",
        "answer_accuracy",
        "wrong_entities_passed",
        "entity_accuracy",
        "wer",
    )
    parts = [
        REAL_ONLY,
        _two_tables(
            "Cascade (language / noise / source)",
            cascade["by_language_snr_source"],
            [
                "Group",
                "Wrong values spoken",
                "Answer accuracy",
                "Wrong entities passed",
                "Entity accuracy",
                "WER",
                "n",
            ],
            names,
        ),
    ]
    if e2e is not None:
        parts.append(
            _two_tables(
                "End to end (Voxtral-Mini-3B + TTS)",
                e2e["by_language_snr_source"],
                ["Group", "Wrong values spoken", "Answer accuracy", "n"],
                ("wrong_values_spoken", "answer_accuracy"),
            )
        )
    return "\n\n".join(parts)


def block_entities(cfg: SpeechConfig) -> str:
    cascade = _json(cfg.paths.runs / "test" / "cascade" / "metrics.json")
    if cascade is None:
        return "Not run yet."
    names = ("entity_accuracy", "wrong_entities_passed", "entity_unparseable")
    heads = ["Entity accuracy", "Wrong entities passed", "Unparseable (no value)", "n"]
    return "\n\n".join(
        [
            REAL_ONLY,
            _two_tables(
                "By kind", cascade["entities_by_kind"], ["Language / kind / source", *heads], names
            ),
            _two_tables(
                "By spoken form",
                cascade["entities_by_style"],
                ["Language / form / source", *heads],
                names,
            ),
        ]
    )


def block_roundtrip(cfg: SpeechConfig) -> str:
    trips = _json(cfg.paths.runs / "test" / "roundtrip_metrics.json")
    if trips is None:
        return "Not run yet."

    def label(key: str) -> str:
        return key.replace("True", "verbaliser on").replace("False", "verbaliser off")

    rows = [
        [
            label(k),
            pct_ci(v["survival"]),
            pct_ci(v["dangerous"]),
            pct_ci(v.get("unparseable")),
            pct_ci(v["judges_agree"]),
            num(v["survival"]["n"]),
        ]
        for k, v in trips["by_language_kind"].items()
    ]
    tts_rows = [
        [
            label(k),
            pct_ci(v.get("extra_words")),
            pct_ci(v.get("tts_runaway")),
            pct_ci(v.get("tts_fallback")),
            num(v["survival"]["n"]),
        ]
        for k, v in trips.get("by_language", {}).items()
    ]
    return (
        table(
            [
                "Design / verbaliser / language / kind",
                "Survived both judges",
                "Wrong value (both judges)",
                "Unparseable value",
                "Judges agree",
                "n",
            ],
            rows,
        )
        + "\n\n**TTS defects by language** (extra words: heard by both judges, verbalised "
        "answers only; runaway: a first attempt over the guard's limit; fallback: shown as "
        "text after the retry ran away too)\n\n"
        + table(
            [
                "Design / verbaliser / language",
                "Extra words",
                "TTS runaway",
                "Fallback to text",
                "n",
            ],
            tts_rows,
        )
    )


def block_latency(cfg: SpeechConfig) -> str:
    data = _json(cfg.paths.results / LATENCY_FILE)
    if not data:
        return "Not measured yet."
    rows = [
        [
            name,
            num(r.get("first_audio_median_s"), 2),
            num(r.get("first_audio_p90_s"), 2),
            num(r.get("asr_rtf_median"), 3),
            num(r.get("tts_rtf_median"), 3),
            num(r.get("peak_mlx_gb"), 2),
            num(r.get("max_rss_gb"), 2),
            str(len(r.get("turns", []))),
        ]
        for name, r in sorted(data.items())
    ]
    return table(
        [
            "System",
            "First audio median (s)",
            "p90 (s)",
            "ASR RTF",
            "TTS RTF",
            "MLX peak (GB)",
            "Max RSS (GB)",
            "Turns",
        ],
        rows,
    )


def block_ablations(cfg: SpeechConfig) -> str:
    summary = _json(cfg.paths.runs / "test" / "summary.json")
    if summary is None or not summary.get("ablations"):
        return "Not run yet."
    rows = [
        [
            name,
            pct_ci(m.get("wrong_entities_passed")),
            pct_ci(m.get("entity_accuracy")),
            pct_ci(m.get("wer")),
            pct_ci(m.get("answer_accuracy")),
        ]
        for name, m in summary["ablations"].items()
    ]
    return table(
        ["Ablation", "Wrong entities passed", "Entity accuracy", "WER", "Answer accuracy"], rows
    )


def block_curves(cfg: SpeechConfig) -> str:
    cascade = _json(cfg.paths.runs / "test" / "cascade" / "metrics.json")
    if cascade is None:
        return "Not run yet."
    rc = [r for r in cascade["risk_coverage"] if round(r["tau"] * 10) == r["tau"] * 10]
    rows = [[f"{r['tau']:.1f}", pct(r["coverage"]), pct(r["risk"])] for r in rc]
    cal = cascade["calibration"]
    return (
        table(["Tau", "Coverage", "Selective risk"], rows)
        + "\n\nCalibration of transcript confidence on entity sentences: ECE "
        + (f"{cal['ece']:.3f}" if cal["ece"] is not None else "-")
        + f" over {cal['n']} sentences."
    )


def block_ledger(cfg: SpeechConfig) -> str:
    entries = read_ledger(cfg.paths.results / LEDGER_FILE)
    if not entries:
        return "No test runs yet."
    rows = [
        [e["time"], e["event"], str(e.get("design")), str(e.get("rerun_reason") or "")]
        for e in entries
    ]
    return table(["Time", "Event", "Design", "Rerun reason"], rows)


def render_blocks(cfg: SpeechConfig) -> dict[str, str]:
    return {
        "setup": block_setup(cfg),
        "end_to_end": block_end_to_end(),
        "selection": block_selection(cfg),
        "headline": block_headline(cfg),
        "entities": block_entities(cfg),
        "roundtrip": block_roundtrip(cfg),
        "latency": block_latency(cfg),
        "ablations": block_ablations(cfg),
        "curves": block_curves(cfg),
        "ledger": block_ledger(cfg),
    }


def skeleton() -> str:
    parts = ["# Step 4: speech in and out, results\n"]
    for name in BLOCKS:
        parts.append(f"## {name.replace('_', ' ').capitalize()}\n\n{wrap(name, 'Not run yet.')}\n")
    return "\n".join(parts)


def update_report(path: Path, blocks: dict[str, str]) -> str:
    text = path.read_text(encoding="utf-8") if path.is_file() else skeleton()

    def replace(match: re.Match[str]) -> str:
        name = match["name"]
        return wrap(name, blocks[name]) if name in blocks else match[0]

    updated = BLOCK_RE.sub(replace, text)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(updated, encoding="utf-8")
    return updated


__all__ = ["METRICS_DIR", "REPORT_FILE", "render_blocks", "update_report"]
