"""The Step 4 campaign end to end with fakes: val selection, freeze, the test run, the
ledger, the report, and the refusals that protect the test set."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from noticewise.speech.config import TtsGuardCalibration, load_speech_config
from noticewise.speech.evals.campaign import read_selection, run_test, run_val
from noticewise.speech.evals.freeze import (
    LEDGER_FILE,
    SCORER_FILES,
    FreezeError,
    freeze,
    require_frozen,
    scorer_sha256,
)
from noticewise.speech.evals.latency import measure
from noticewise.speech.evals.metrics import calibration, choose_tau, risk_coverage, with_tau
from noticewise.speech.evals.report import BLOCKS, REPORT_FILE, render_blocks, update_report
from noticewise.speech.evals.run import Row, TripRow
from noticewise.speech.evals.select import choose
from noticewise.speech.evals.toolkit import fake_toolkit
from tests.conftest import REPO_ROOT
from tests.fixtures.dataset import Built
from tests.fixtures.speech import SpeechWorkspace, make_speech_ws


@pytest.fixture(scope="module")
def campaign(built: Built, tmp_path_factory: pytest.TempPathFactory) -> SpeechWorkspace:
    """A fresh workspace taken through val, freeze and test (the module's tests read it)."""
    ws = make_speech_ws(tmp_path_factory.mktemp("speech_campaign"), built)
    selection = run_val(ws.cfg, fake_toolkit(), REPO_ROOT)
    guard = selection["tts_guard"]
    freeze(
        ws.config_file,
        selection["winners"],
        selection["tau"],
        selection["tau_note"],
        tts_guard=TtsGuardCalibration(
            seconds_per_char=guard["seconds_per_char"], ratio=guard["ratio"], note=guard["note"]
        ),
        root=REPO_ROOT,
        frozen_at="2026-12-13T00:00:00+00:00",
    )
    ws.cfg = load_speech_config(ws.config_file, root=REPO_ROOT)
    run_test(ws.cfg, fake_toolkit(), REPO_ROOT)
    return ws


def test_val_selection_follows_the_stages(campaign: SpeechWorkspace) -> None:
    sel = read_selection(campaign.cfg)
    assert [s["knob"] for s in sel["stages"]] == ["asr", "end_of_turn"]
    asr = sel["stages"][0]
    assert asr["order"] == ["whisper_turbo", "parakeet_v3", "qwen3_asr_1_7b", "voxtral_realtime"]
    assert asr["winner"] in asr["order"]
    assert sel["winners"] == {"asr": asr["winner"], "end_of_turn": sel["stages"][1]["winner"]}
    assert 0 <= sel["tau"] < 1
    assert sel["tau_note"]
    assert set(sel["headline"]) == {
        "wrong_entities_passed",
        "entity_accuracy",
        "wer",
        "answer_accuracy",
        "wrong_values_spoken",
    }
    val_metrics = json.loads(
        (campaign.cfg.paths.results / "step4_metrics" / "val.json").read_text()
    )
    assert val_metrics["winners"] == sel["winners"]
    # The val round trip is measured without limits and calibrates the runaway guard.
    guard = sel["tts_guard"]
    assert set(guard["seconds_per_char"]) == {"en", "es"}
    assert guard["ratio"] in campaign.cfg.tts_guard.ratio_grid
    assert [t["ratio"] for t in guard["table"]] == list(campaign.cfg.tts_guard.ratio_grid)
    val_trips = [
        TripRow.from_json(json.loads(x))
        for x in (campaign.cfg.paths.runs / "val" / "roundtrip.jsonl").read_text().splitlines()
    ]
    assert val_trips
    assert all(t.split == "val" for t in val_trips)
    assert all(c["limit_s"] is None for t in val_trips for c in t.checks)


def test_the_frozen_block_and_its_refusals(campaign: SpeechWorkspace, tmp_path: Path) -> None:
    frozen = require_frozen(campaign.cfg, REPO_ROOT)
    assert frozen.cascade == read_selection(campaign.cfg)["winners"]
    with pytest.raises(FreezeError, match="already frozen"):
        freeze(
            campaign.config_file,
            frozen.cascade,
            frozen.tau,
            "",
            tts_guard=frozen.tts_guard,
            root=REPO_ROOT,
        )
    # A changed config is refused.
    changed = tmp_path / "speech.yaml"
    changed.write_text(
        campaign.config_file.read_text(encoding="utf-8").replace("cooldown_s: 0", "cooldown_s: 1"),
        encoding="utf-8",
    )
    with pytest.raises(FreezeError, match="changed after it was frozen"):
        require_frozen(load_speech_config(changed, root=REPO_ROOT), REPO_ROOT)
    # A changed scorer is refused.
    fake_root = tmp_path / "root"
    for name in SCORER_FILES:
        (fake_root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / name, fake_root / name)
    assert scorer_sha256(fake_root) == frozen.scorer_sha256
    (fake_root / SCORER_FILES[-1]).write_text("# changed\n", encoding="utf-8")
    with pytest.raises(FreezeError, match="scoring code changed"):
        require_frozen(campaign.cfg, fake_root)


def test_test_runs_are_refused_before_freezing(speech_ws: SpeechWorkspace) -> None:
    with pytest.raises(FreezeError, match="need frozen settings"):
        run_test(speech_ws.cfg, fake_toolkit(), REPO_ROOT)


def test_the_test_run_and_its_ledger(campaign: SpeechWorkspace) -> None:
    runs = campaign.cfg.paths.runs / "test"
    for name in ("cascade", "e2e", "ablation_language_auto", "ablation_whisper_4bit"):
        assert (runs / name / "rows.jsonl").is_file(), name
    rows = [
        Row.from_json(json.loads(x))
        for x in (runs / "cascade" / "rows.jsonl").read_text().splitlines()
    ]
    sources = {r.source for r in rows}
    assert sources == {"synthetic", "human"}
    assert all(r.split == "test" for r in rows)
    trips = [
        TripRow.from_json(json.loads(x))
        for x in (runs / "roundtrip.jsonl").read_text().splitlines()
    ]
    designs = {(t.design, t.verbalized) for t in trips}
    assert designs == {("cascade", True), ("cascade", False), ("e2e", False)}
    kinds = {t.kind for t in trips if t.design == "cascade"}
    assert {"deadline", "money", "id", "phone", "documents"} <= kinds
    assert {t.language for t in trips} == {"en", "es"}
    # Test round trips run behind the frozen guard, and the TTS defects are counted.
    frozen = require_frozen(campaign.cfg, REPO_ROOT)
    assert all(c["limit_s"] is not None for t in trips for c in t.checks)
    assert all((t.extra_words is not None) == (t.verbalized and not t.tts_fallback) for t in trips)
    metrics = json.loads((runs / "roundtrip_metrics.json").read_text())
    for summary in metrics["by_language"].values():
        assert {"extra_words", "tts_runaway", "tts_fallback", "unparseable"} <= set(summary)
    assert frozen.tts_guard.ratio in campaign.cfg.tts_guard.ratio_grid
    ledger = [
        json.loads(x) for x in (campaign.cfg.paths.results / LEDGER_FILE).read_text().splitlines()
    ]
    assert [e["event"] for e in ledger] == ["started", "finished"]
    with pytest.raises(FreezeError, match="needs --rerun-reason"):
        run_test(campaign.cfg, fake_toolkit(), REPO_ROOT)


def test_reruns_are_byte_identical_from_the_cache(campaign: SpeechWorkspace) -> None:
    rows = campaign.cfg.paths.runs / "test" / "cascade" / "rows.jsonl"
    before = rows.read_bytes()
    run_test(campaign.cfg, fake_toolkit(), REPO_ROOT, rerun_reason="determinism check in tests")
    assert rows.read_bytes() == before
    ledger = (campaign.cfg.paths.results / LEDGER_FILE).read_text().splitlines()
    assert json.loads(ledger[-2])["rerun_reason"] == "determinism check in tests"


def test_the_report(campaign: SpeechWorkspace) -> None:
    path = campaign.cfg.paths.results / REPORT_FILE
    blocks = render_blocks(campaign.cfg)
    assert set(blocks) == set(BLOCKS)
    text = update_report(path, blocks)
    for name in BLOCKS:
        assert f"<!-- BEGIN GENERATED: {name} -->" in text
    assert "Not run yet" not in text.split("## Latency")[0]
    assert "synthetic voices" in text
    assert "recorded people" in text
    assert "LFM2.5-Audio-1.5B" in text
    assert "TTS runaway guard" in text
    assert "Fallback to text" in text
    assert "Unparseable (no value)" in text
    assert "kokoro" not in text.lower()
    assert "Synthetic clips: " in text
    # Headlines are real recordings only; synthetic rows follow, marked secondary.
    headline = text.split("## Headline")[1].split("## Entities")[0]
    assert "Headline: real recordings only" in headline
    cascade = headline.split("**End to end")[0]
    real, secondary = cascade.split("synthetic voices (secondary, not a headline result)")
    assert "recorded people" in real
    assert "synthetic voices |" not in real.replace("Synthetic voices are secondary", "")
    assert "recorded people" not in secondary
    assert "By spoken form, synthetic voices (secondary" in text
    assert "0 rejected and never used" in text
    assert update_report(path, blocks) == text  # stable


def test_latency_from_a_short_run(campaign: SpeechWorkspace) -> None:
    from noticewise.speech.evals.campaign import Workspace

    slept: list[float] = []
    result = measure(
        Workspace(campaign.cfg, REPO_ROOT),
        fake_toolkit(),
        asr="whisper_turbo",
        end_of_turn="silence_500",
        n=2,
        cooldown_s=5,
        sleep=slept.append,
    )
    assert slept == [5]
    assert len(result["turns"]) == 2  # the warm-up turn is not timed
    assert result["first_audio_median_s"] is not None
    assert result["conditions_before"]["time"]


def row(outcome: str | None, confidence: float | None, speaker: str = "s1") -> Row:
    return Row(
        design="cascade",
        system="x",
        cond_id="c",
        utt_id="u",
        set="entities",
        source="synthetic",
        speaker=speaker,
        split="val",
        language="en",
        category="clean",
        snr_db=None,
        measured_snr_db=None,
        hypothesis="",
        confidence=confidence,
        word_errors=1,
        ref_words=4,
        char_errors=0,
        ref_chars=0,
        asr_s=None,
        audio_s=1.0,
        entity_outcome=outcome,
    )


def test_abstention_policy_and_calibration() -> None:
    rows = [row("correct", 0.95), row("correct", 0.9), row("wrong", 0.4), row("missed", None)]
    assert with_tau(rows, 0.0) == (4, 3, 1)
    assert with_tau(rows, 0.5) == (4, 2, 0)
    assert choose_tau(rows, [0.0, 0.5], 0.02)[0] == 0.5
    tau, note = choose_tau([row("wrong", 0.99)], [0.0, 0.5], 0.02)
    assert tau == 0.0
    assert "no tau" in note
    assert choose_tau([row("missed", None)], [0.0], 0.02)[1] == "no entity passed on at any tau"
    curve = risk_coverage(rows, steps=2)
    assert curve[0] == {"tau": 0.0, "coverage": 0.75, "risk": 0.3333}
    cal = calibration(rows)
    assert cal["n"] == 3
    assert cal["ece"] is not None
    assert calibration([]) == {"ece": None, "bins": [], "n": 0}


def test_selection_ties_go_to_the_base_value() -> None:
    from noticewise.speech.config import Selection

    sel = Selection(
        bootstrap_resamples=100,
        bootstrap_seed=0,
        interval=0.95,
        tau_grid=(0.0,),
        target_selective_risk=0.02,
        sources=("synthetic",),
    )
    same = [row("correct", 0.9, f"s{i}") for i in range(4)]
    result = choose({"base": same, "other": same}, sel, latency={"base": 1.0})
    assert result["winner"] == "base"
    assert result["steps"][-1]["note"] == "not measured for all"
    better = choose({"base": [row("wrong", 0.9, f"s{i}") for i in range(4)], "other": same}, sel)
    assert better["winner"] == "other"
    with pytest.raises(ValueError, match="no candidates"):
        choose({}, sel)
