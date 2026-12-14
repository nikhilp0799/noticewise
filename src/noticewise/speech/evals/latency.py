"""Time to first audio, real-time factors and peak memory from short cool-start runs.

As in Step 3 (change C4), latency is never taken from long runs on this fanless Mac. A
latency run records the machine's conditions, waits a cool-down with no model loaded,
loads every cascade model (timed), runs one untimed warm-up turn, then times ``n`` val
question turns end to end with the caches bypassed, and records the conditions again.

Per turn: the end-of-turn wait (audio time), ASR, intent and the first TTS chunk (compute
time), their sum (time to first audio), and the real-time factors of ASR (compute over
input audio) and TTS (compute over output audio). Peak memory is MLX's peak with every
model loaded, and the process's maximum resident set size.
"""

from __future__ import annotations

import resource
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Final

from noticewise.evals.latency import conditions
from noticewise.speech.cascade import Cascade, run_turn
from noticewise.speech.data.build import load_condition
from noticewise.speech.data.truth import documents_of, notice_questions
from noticewise.speech.evals.campaign import Workspace
from noticewise.speech.evals.run import Toolkit
from noticewise.speech.numbers import as_lang
from noticewise.speech.vad import TurnDetector

LATENCY_FILE: Final = "step4_latency.json"
P90: Final = 0.9


def _quantile(values: Sequence[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))], 3)


def _peak_mlx_gb() -> float | None:  # pragma: no cover - MLX only
    try:
        import mlx.core as mx
    except ImportError:
        return None
    return round(float(mx.get_peak_memory()) / 1e9, 3)


def _max_rss_gb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(rss / (1e9 if sys.platform == "darwin" else 1e6), 3)


def measure(
    ws: Workspace,
    toolkit: Toolkit,
    *,
    asr: str,
    end_of_turn: str,
    n: int,
    cooldown_s: int,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    cfg = ws.cfg
    before = conditions()
    sleep(cooldown_s)
    t0 = time.perf_counter()
    cascade = Cascade(
        turns=TurnDetector(toolkit.detector(), end_of_turn, toolkit.turn_model()),
        recognizer=toolkit.recognizer(asr, False),
        intent=toolkit.intent(cfg.cascade.intent),
        synthesizer=toolkit.synthesizer(cfg.cascade.tts),
    )
    load_s = time.perf_counter() - t0
    utts, conds = ws.split("val", ("questions",))
    by_id = {u.utt_id: u for u in utts}
    clean = [c for c in conds if c.noise_id is None][: n + 1]
    turns: list[dict[str, Any]] = []
    for i, cond in enumerate(clean):
        u = by_id[cond.utt_id]
        if u.notice_id is None:
            continue
        notice = ws.notices[u.notice_id]
        audio, _ = load_condition(cfg, u, cond, ws.noise)
        result = run_turn(
            cascade, audio, notice_questions(notice), documents_of(notice), as_lang(u.language)
        )
        if i == 0:
            continue  # the warm-up turn is not timed
        t = result.timings
        turns.append(
            {
                "utt_id": u.utt_id,
                **t.to_json(),
                "asr_rtf": round(t.asr_s / max(audio.seconds, 1e-6), 4),
                "tts_rtf": round(t.tts_total_s / max(t.output_s, 1e-6), 4),
                "tts_fallback": result.tts_fallback,
            }
        )
    first = [t["first_audio_s"] for t in turns if t["first_audio_s"] is not None]
    return {
        "system": f"{asr}+{end_of_turn}",
        "load_s": round(load_s, 3),
        "turns": turns,
        "first_audio_median_s": round(statistics.median(first), 3) if first else None,
        "first_audio_p90_s": _quantile(first, P90),
        "asr_rtf_median": _quantile([t["asr_rtf"] for t in turns], 0.5),
        "tts_rtf_median": _quantile([t["tts_rtf"] for t in turns], 0.5),
        "peak_mlx_gb": _peak_mlx_gb(),
        "max_rss_gb": _max_rss_gb(),
        "conditions_before": before,
        "conditions_after": conditions(),
    }


def latency_file(results: Path) -> Path:
    return results / LATENCY_FILE
