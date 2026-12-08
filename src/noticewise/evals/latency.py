"""Latency from short dedicated runs that start cool (plan change C4).

This Mac is a fanless MacBook Air: in long runs it heats up and throttles, so latency
recorded there says more about the room than the pipeline and is never reported. A
latency run instead:

1. records the conditions (time, power source, Low Power Mode, thermal warning level);
2. waits a cool-down with no model loaded;
3. loads the model (timed separately) and runs one untimed warm-up page;
4. times a fixed set of val clean pages end to end, every cache bypassed (OCR included);
5. records the conditions again.
"""

from __future__ import annotations

import platform
import shutil
import statistics
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

from noticewise.evals.config import EvalConfig
from noticewise.evals.freeze import now
from noticewise.evals.run import EvalSet, ModelPool, Progress, image_of, make_extractor
from noticewise.vision.pipeline import Settings
from noticewise.vision.runtime import GenOutput

LATENCY_FILE: Final = "step3_latency.json"
P90: Final = 0.9


def _pmset(*args: str) -> str | None:
    exe = shutil.which("pmset")
    if exe is None:
        return None
    try:
        done = subprocess.run(  # noqa: S603 - fixed arguments, no shell
            [exe, *args], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip()


def conditions() -> dict[str, Any]:
    batt = _pmset("-g", "batt")
    settings = _pmset("-g") or ""
    low_power = next(
        (line.split()[-1] for line in settings.splitlines() if "lowpowermode" in line), None
    )
    return {
        "time": now(),
        "machine": platform.machine(),
        "system": f"{platform.system()} {platform.release()}",
        "power_source": None if batt is None else batt.splitlines()[0],
        "low_power_mode": low_power,
        "thermal": _pmset("-g", "therm"),
    }


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 3)


def measure(
    cfg: EvalConfig,
    settings: Settings,
    eval_set: EvalSet,
    root: Path,
    pool: ModelPool,
    *,
    pages: int,
    cooldown_s: int,
    sleep: Callable[[float], None] = time.sleep,
    progress: Progress | None = None,
) -> dict[str, Any]:
    clean = [i for i in eval_set.items if i.source == "clean"]
    if len(clean) < pages:
        raise ValueError(f"need {pages} clean val pages, found {len(clean)}")
    # The warm-up page is timed again only when there is no other page to time.
    warmup, timed = clean[0], (clean[1:] or clean)[:pages]
    before = conditions()
    pool.release()
    if progress is not None and cooldown_s:
        progress(f"cooling down for {cooldown_s} s with no model loaded")
    sleep(cooldown_s)
    with tempfile.TemporaryDirectory() as tmp:
        live = cfg.model_copy(update={"paths": cfg.paths.model_copy(update={"cache": Path(tmp)})})
        extractor = make_extractor(live, settings, root, eval_set.notices)
        started = time.perf_counter()
        generator = pool.get(extractor.spec)
        load_s = round(time.perf_counter() - started, 3)
        generator.generate(extractor.prepare(warmup, image_of(warmup, "default")).request)
        per_page: list[dict[str, Any]] = []
        for item in timed:
            t0 = time.perf_counter()
            prepared = extractor.prepare(item, image_of(item, "default"))
            t1 = time.perf_counter()
            output: GenOutput = generator.generate(prepared.request)
            t2 = time.perf_counter()
            extractor.parse(item, prepared, output, "latency")
            t3 = time.perf_counter()
            per_page.append(
                {
                    "item_id": item.item_id,
                    "total_s": round(t3 - t0, 3),
                    "prepare_s": round(t1 - t0, 3),
                    "generate_s": round(t2 - t1, 3),
                    "prompt_tokens": output.prompt_tokens,
                    "generation_tokens": output.generation_tokens,
                }
            )
            if progress is not None:
                progress(f"latency {item.item_id}: {t3 - t0:.1f}s")
    totals = [p["total_s"] for p in per_page]
    return {
        "settings": settings.model_dump(mode="json"),
        "run": settings.slug(),
        "pages": len(per_page),
        "cooldown_s": cooldown_s,
        "model_load_s": load_s,
        "median_s": round(statistics.median(totals), 3),
        "p90_s": _quantile(totals, P90),
        "median_prepare_s": round(statistics.median(p["prepare_s"] for p in per_page), 3),
        "median_generate_s": round(statistics.median(p["generate_s"] for p in per_page), 3),
        "conditions_before": before,
        "conditions_after": conditions(),
        "per_page": per_page,
    }
