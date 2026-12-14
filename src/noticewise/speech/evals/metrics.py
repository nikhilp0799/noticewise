"""Speech metrics with intervals that resample speakers (decision 10).

Every metric is a ratio of sums over rows, so groups pool correctly:

- ``wer`` and ``cer``: edit errors over reference words (characters);
- ``entity_accuracy``: entity sentences heard with exactly the true value;
- ``wrong_entities_passed`` (headline): entity sentences heard with one *different* value,
  the value the cascade would act on, over all entity sentences; independent of confidence;
- ``answer_accuracy`` and ``wrong_values_spoken``: spoken questions whose answer text gives
  the true value, or a different one (both designs, same scorer);
- ``entity_unparseable`` and ``answer_unparseable``: a number phrase of the kind that
  could not be read whole, so no value was passed on (``noticewise.speech.itn``);
- ``intent_accuracy`` and ``unclear_rate``: the cascade's question routing.

Round trip (``trip_summary``): survival (both judges heard the true value, no extra words
heard by both, no fallback), wrong values heard by both judges, extra words heard by both,
TTS runaways (a first attempt over the guard's limit) and fallbacks to text, per language.
The guard is calibrated on the val round trip (``calibrate_guard``).

Intervals: 95 % percentile bootstrap resampling *speakers* with replacement (a speaker's
utterances are not independent); for the round trip, notices.

Abstention (change C1 from Step 3): an entity whose transcript confidence is below tau is
not passed on (the assistant asks again). Risk-coverage and the tau choice use the
entity sentences; a model that gives no confidence never abstains.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Final

from noticewise.evals.metrics import bootstrap_interval
from noticewise.speech.config import Selection, TtsGuardSettings
from noticewise.speech.evals.run import Row, TripRow

Parts = tuple[float, float]
RowMetric = Callable[[Row], Parts | None]


def _entity(r: Row) -> bool:
    return r.entity_outcome is not None


def _question(r: Row) -> bool:
    return r.answer_outcome is not None


METRICS: Final[dict[str, RowMetric]] = {
    "wer": lambda r: (r.word_errors, r.ref_words) if r.ref_words else None,
    "cer": lambda r: (r.char_errors, r.ref_chars) if r.ref_chars else None,
    "entity_accuracy": lambda r: (
        (float(r.entity_outcome == "correct"), 1.0) if _entity(r) else None
    ),
    "wrong_entities_passed": lambda r: (
        (float(r.entity_outcome == "wrong"), 1.0) if _entity(r) else None
    ),
    "answer_accuracy": lambda r: (
        (float(r.answer_outcome == "correct"), 1.0) if _question(r) else None
    ),
    "wrong_values_spoken": lambda r: (
        (float(r.answer_outcome == "wrong"), 1.0) if _question(r) else None
    ),
    "entity_unparseable": lambda r: (
        (float(r.entity_outcome == "unparseable"), 1.0) if _entity(r) else None
    ),
    "answer_unparseable": lambda r: (
        (float(r.answer_outcome == "unparseable"), 1.0) if _question(r) else None
    ),
    "intent_accuracy": lambda r: (
        (float(bool(r.intent_ok)), 1.0) if r.intent_ok is not None else None
    ),
    "unclear_rate": lambda r: (
        (float(r.intent_type == "unclear"), 1.0) if r.intent_type is not None else None
    ),
}
HEADLINE: Final = (
    "wrong_entities_passed",
    "entity_accuracy",
    "wer",
    "answer_accuracy",
    "wrong_values_spoken",
)


def snr_label(snr: float | None) -> str:
    return "clean" if snr is None else f"{snr:g} dB"


def parts_by(
    rows: Iterable[Row], metric: RowMetric, unit: Callable[[Row], str]
) -> dict[str, Parts]:
    out: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for r in rows:
        p = metric(r)
        if p is None:
            continue
        acc = out[unit(r)]
        acc[0] += p[0]
        acc[1] += p[1]
    return {k: (v[0], v[1]) for k, v in out.items()}


def value(rows: Sequence[Row], name: str, sel: Selection) -> dict[str, Any]:
    parts = parts_by(rows, METRICS[name], lambda r: r.speaker)
    num = sum(p[0] for p in parts.values())
    den = sum(p[1] for p in parts.values())
    lo, hi = bootstrap_interval(
        parts, resamples=sel.bootstrap_resamples, seed=sel.bootstrap_seed, level=sel.interval
    )
    return {
        "value": round(num / den, 4) if den else None,
        "lo": lo,
        "hi": hi,
        "n": int(den),
        "speakers": len(parts),
    }


def summarize(
    rows: Sequence[Row], sel: Selection, names: Sequence[str] = tuple(METRICS)
) -> dict[str, Any]:
    return {name: value(rows, name, sel) for name in names}


def group(rows: Iterable[Row], *keys: str) -> dict[tuple[str, ...], list[Row]]:
    out: dict[tuple[str, ...], list[Row]] = defaultdict(list)
    for r in rows:
        out[tuple(snr_label(r.snr_db) if k == "snr" else str(getattr(r, k)) for k in keys)].append(
            r
        )
    return dict(sorted(out.items()))


def breakdown(
    rows: Sequence[Row], sel: Selection, *keys: str, names: Sequence[str] = HEADLINE
) -> dict[str, Any]:
    return {"/".join(k): summarize(rs, sel, names) for k, rs in group(rows, *keys).items()}


# ------------------------------------------------------------------------- abstention


def with_tau(rows: Sequence[Row], tau: float) -> tuple[int, int, int]:
    """(entity sentences, passed on, wrong among passed on) at threshold ``tau``."""
    entity = [r for r in rows if _entity(r)]
    passed = [
        r
        for r in entity
        if r.entity_outcome in ("correct", "wrong")
        and (r.confidence is None or r.confidence >= tau)
    ]
    return len(entity), len(passed), sum(r.entity_outcome == "wrong" for r in passed)


def risk_coverage(rows: Sequence[Row], steps: int = 50) -> list[dict[str, float | int | None]]:
    out: list[dict[str, float | int | None]] = []
    for i in range(steps + 1):
        tau = i / steps
        total, passed, wrong = with_tau(rows, tau)
        out.append(
            {
                "tau": tau,
                "coverage": round(passed / total, 4) if total else None,
                "risk": round(wrong / passed, 4) if passed else None,
            }
        )
    return out


def choose_tau(rows: Sequence[Row], grid: Sequence[float], target: float) -> tuple[float, str]:
    best: tuple[float, float] | None = None
    for tau in grid:
        _, passed, wrong = with_tau(rows, tau)
        if not passed:
            continue
        risk = wrong / passed
        if risk <= target:
            return tau, f"selective risk {risk:.2%} <= target {target:.0%}"
        if best is None or risk < best[1]:
            best = (tau, risk)
    if best is None:
        return grid[0], "no entity passed on at any tau"
    return best[0], (
        f"no tau reaches the {target:.0%} target; lowest val risk {best[1]:.2%} at tau {best[0]}"
    )


def calibration(rows: Sequence[Row], bins: int = 10) -> dict[str, Any]:
    pairs = [
        (r.confidence, r.entity_outcome == "correct")
        for r in rows
        if _entity(r) and r.confidence is not None and r.entity_outcome != "ambiguous"
    ]
    if not pairs:
        return {"ece": None, "bins": [], "n": 0}
    out_bins = []
    ece = 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        inside = [(c, ok) for c, ok in pairs if lo <= c < hi or (b == bins - 1 and c == hi)]
        if not inside:
            continue
        conf = statistics.fmean(c for c, _ in inside)
        acc = statistics.fmean(float(ok) for _, ok in inside)
        ece += len(inside) / len(pairs) * abs(conf - acc)
        out_bins.append(
            {
                "lo": lo,
                "hi": hi,
                "n": len(inside),
                "confidence": round(conf, 4),
                "accuracy": round(acc, 4),
            }
        )
    return {"ece": round(ece, 4), "bins": out_bins, "n": len(pairs)}


# ------------------------------------------------------------------------- round trip


def trip_summary(rows: Sequence[TripRow], sel: Selection) -> dict[str, Any]:
    def metric(fn: Callable[[TripRow], bool]) -> dict[str, Any]:
        parts: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
        for r in rows:
            parts[r.notice_id][0] += float(fn(r))
            parts[r.notice_id][1] += 1.0
        tup = {k: (v[0], v[1]) for k, v in parts.items()}
        num = sum(v[0] for v in tup.values())
        den = sum(v[1] for v in tup.values())
        lo, hi = bootstrap_interval(
            tup, resamples=sel.bootstrap_resamples, seed=sel.bootstrap_seed, level=sel.interval
        )
        return {"value": round(num / den, 4) if den else None, "lo": lo, "hi": hi, "n": int(den)}

    return {
        "survival": metric(lambda r: r.survived),
        "dangerous": metric(lambda r: r.dangerous),
        "judges_agree": metric(lambda r: r.agree),
        "unparseable": metric(lambda r: "unparseable" in r.outcomes),
        "extra_words": metric(lambda r: r.extra_words_heard),
        "tts_runaway": metric(lambda r: r.runaway),
        "tts_fallback": metric(lambda r: r.tts_fallback),
    }


def trip_breakdown(rows: Sequence[TripRow], sel: Selection, *keys: str) -> dict[str, Any]:
    groups: dict[str, list[TripRow]] = defaultdict(list)
    for r in rows:
        groups["/".join(str(getattr(r, k)) for k in keys)].append(r)
    return {k: trip_summary(v, sel) for k, v in sorted(groups.items())}


# ------------------------------------------------------------------------- TTS guard


def _sentences(rows: Iterable[TripRow]) -> dict[str, list[tuple[int, float]]]:
    out: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for r in rows:
        for c in r.checks:
            if c["chars"] > 0:
                out[r.language].append((int(c["chars"]), float(c["seconds"])))
    return dict(out)


def calibrate_guard(rows: Sequence[TripRow], settings: TtsGuardSettings) -> dict[str, Any]:
    """The runaway guard's calibration from the val round trip (measured, unguarded).

    Seconds per character: per language, the median over all its val sentences (a few
    runaways do not move a median). Ratio: the smallest of the grid that rejects at most
    ``max_false_trips`` of the sentences of answers that survived both judges; for each
    ratio the table also counts the sentences of failed answers it would have caught.
    """
    every = _sentences(rows)
    if not every:
        raise ValueError("no val TTS sentence to calibrate the runaway guard on")
    per_char = {
        lang: round(statistics.median(sec / chars for chars, sec in pairs), 5)
        for lang, pairs in sorted(every.items())
    }
    good = _sentences(r for r in rows if r.survived)
    bad = _sentences(r for r in rows if not r.survived)

    def over(pairs: dict[str, list[tuple[int, float]]], ratio: float) -> tuple[int, int]:
        n = tripped = 0
        for lang, items in pairs.items():
            for chars, sec in items:
                n += 1
                tripped += sec > max(settings.min_limit_s, ratio * chars * per_char[lang])
        return tripped, n

    table = []
    chosen: float | None = None
    for ratio in settings.ratio_grid:
        false_trips, n_good = over(good, ratio)
        caught, n_bad = over(bad, ratio)
        rate = false_trips / n_good if n_good else None
        table.append(
            {
                "ratio": ratio,
                "false_trip_rate": None if rate is None else round(rate, 4),
                "good_sentences": n_good,
                "caught": caught,
                "failed_sentences": n_bad,
            }
        )
        if chosen is None and rate is not None and rate <= settings.max_false_trips:
            chosen = ratio
    missing = sorted(set(every) - set(good))
    if chosen is None:
        chosen = settings.ratio_grid[-1]
        note = (
            f"no ratio rejects at most {settings.max_false_trips:.0%} of good val sentences "
            f"(or none survived); the most lenient, {chosen}, is used"
        )
    else:
        row = next(t for t in table if t["ratio"] == chosen)
        note = (
            f"ratio {chosen}: rejects {row['false_trip_rate']:.2%} of {row['good_sentences']} "
            f"good val sentences, catches {row['caught']} of {row['failed_sentences']} "
            "sentences of answers that failed"
        )
    if missing:
        note += f"; no answer survived in {missing}, so false trips there are unmeasured"
    return {"seconds_per_char": per_char, "ratio": chosen, "note": note, "table": table}
