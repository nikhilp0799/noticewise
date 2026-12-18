"""Synthetic question audio is checked before it enters the dataset (decision 3 of the
2026-12-15 review): its length must fit its text and a round trip must recover its
entities exactly; a failing clip is rejected with its reason, counted, and never listed in
any split."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from noticewise.config import ConfigError
from noticewise.speech.config import load_speech_config
from noticewise.speech.data.build import (
    MANIFEST_FILE,
    REJECTED_DIR,
    SYNTH_CHECKS_FILE,
    AudioBuildError,
    Sources,
    Synth,
    clip_rules,
    read_checks,
    read_prompts,
    run_conditions,
    run_script,
    run_sources,
)
from noticewise.speech.data.checks import (
    TONE_SECONDS_PER_CHAR,
    ClipCheck,
    ClipRules,
    Transcribe,
    check_clip,
    lost_entities,
    prompt_entities,
    rejection_counts,
    validator_rates,
    voice_rates,
)
from noticewise.speech.data.corpus import read_jsonl, read_utterances
from noticewise.speech.data.scripts import Prompt
from noticewise.speech.data.sources import synthesize_prompts
from noticewise.speech.evals.report import synthetic_checks_text
from noticewise.speech.fake import encode
from noticewise.speech.schema import IN_RATE, Audio
from tests.conftest import REPO_ROOT
from tests.fixtures.speech import TONE_VOICES, SpeechWorkspace, tone_heard, tone_speak

RULES = ClipRules(TONE_SECONDS_PER_CHAR, 0.2, ("whisper_turbo", "parakeet_v3"))


def prompt(**kw: object) -> Prompt:
    fields: dict[str, object] = {
        "prompt_id": "sp_test",
        "split": "val",
        "language": "en",
        "kind": "entity",
        "notice_id": "n1",
        "text": "My deadline is December fourth, twenty twenty-six.",
        "style": "date:month_day_year",
        "entity_kind": "date",
        "entity_value": "2026-12-04",
    }
    return Prompt(**{**fields, **kw})  # type: ignore[arg-type]


def says(text: str) -> Transcribe:
    return lambda _audio, _lang: text


def never(_audio: Audio, _lang: str) -> str:
    raise AssertionError("no round trip for a clip of the wrong length")


def check(p: Prompt, audio: Audio, validators: dict[str, Transcribe]) -> ClipCheck:
    return check_clip(
        p, audio, speaker="tone-en-a", sha256="0" * 64, rules=RULES, validators=validators
    )


# ------------------------------------------------------------------------- the rules


def test_the_length_range_follows_the_spoken_text() -> None:
    lo, hi = RULES.range_for("Twelve chars")  # 11 characters spoken, the space is not
    assert lo == pytest.approx(11 * 0.015)
    assert hi == pytest.approx(11 * 0.045 + 0.2)
    assert ClipRules((0.03, 0.1), 0.5, ("a",)).key != ClipRules((0.03, 0.1), 0.6, ("a",)).key
    assert ClipRules((0.03, 0.1), 0.5, ("a",)).key != ClipRules((0.03, 0.1), 0.5, ("b",)).key
    for bad in [((0.1, 0.03), 0.5, ("a",)), ((0.0, 0.1), 0.5, ("a",))]:
        with pytest.raises(ValueError, match="seconds_per_char"):
            ClipRules(*bad)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="validator"):
        ClipRules((0.03, 0.1), 0.5, ())
    with pytest.raises(ValueError, match="pad_s"):
        ClipRules((0.03, 0.1), -1.0, ("a",))


def test_a_runaway_or_cut_clip_is_rejected_for_its_length() -> None:
    p = prompt()
    runaway = encode(" ".join([p.text] * 6), IN_RATE)
    result = check(p, runaway, {"whisper_turbo": never, "parakeet_v3": never})
    assert result.reason == "duration"
    assert "expected" in result.detail
    assert "spoken characters" in result.detail
    assert result.heard == ()
    cut = check(p, encode(p.text[:15], IN_RATE), {"whisper_turbo": never, "parakeet_v3": never})
    assert cut.reason == "duration"
    assert not cut.passed


@pytest.mark.parametrize(
    ("heard", "lost"),
    [
        ("My deadline is December 4th, 2026.", None),
        ("my deadline is december fourth twenty twenty six", None),
        ("My deadline is December 14, 2026.", "wrong ['2026-12-14']"),
        ("My deadline is December 4, 2026 or December 5, 2026.", "ambiguous"),
        ("My deadline is soon.", "missed"),
        ("My deadline is December 4.", "wrong ['--12-04']"),  # the year was said, not heard
    ],
)
def test_the_round_trip_must_recover_the_entity_exactly(heard: str, lost: str | None) -> None:
    got = lost_entities(prompt(), heard)
    if lost is None:
        assert got is None
    else:
        assert got is not None
        assert lost in got


def test_a_partial_reading_is_never_a_recovered_value() -> None:
    money = prompt(
        language="es",
        text="La prima es de seiscientos trece dólares con sesenta y tres centavos al mes.",
        entity_kind="money",
        entity_value="613.63",
    )
    assert lost_entities(money, "La prima es de 613 dólares con 63 centavos al mes.") is None
    lost = lost_entities(money, "La prima es de 613 dólares y es con 63 centavos al mes.")
    assert lost is not None
    assert "unparseable" in lost
    yearless = prompt(text="My deadline is December fourth.", year_said=False)
    assert lost_entities(yearless, "My deadline is December 4th.") is None
    assert prompt_entities(yearless) == ("date:2026-12-04 (no year)",)


def test_any_validator_may_recover_the_entities() -> None:
    p = prompt()
    audio = encode(p.text, IN_RATE)
    right, wrong = says("My deadline is December 4, 2026."), says("My deadline is May 4, 2026.")
    second = check(p, audio, {"whisper_turbo": wrong, "parakeet_v3": right})
    assert second.passed
    assert [(h.asr, h.lost is None) for h in second.heard] == [
        ("whisper_turbo", False),
        ("parakeet_v3", True),
    ]
    both = check(p, audio, {"whisper_turbo": right, "parakeet_v3": wrong})
    assert both.passed
    assert [h.asr for h in both.heard] == ["whisper_turbo", "parakeet_v3"]  # all of them run
    assert both.heard[0].wer == 0.0
    assert both.heard[1].wer is not None
    assert both.heard[1].wer > 0
    neither = check(p, audio, {"whisper_turbo": wrong, "parakeet_v3": says("")})
    assert neither.reason == "round_trip"
    assert "whisper_turbo: date 2026-12-04: wrong" in neither.detail
    assert "parakeet_v3: date 2026-12-04: missed" in neither.detail
    assert ClipCheck.from_json(neither.to_json()) == neither
    assert neither.to_json()["passed"] is False


def test_a_question_must_keep_its_document_whole() -> None:
    q = prompt(
        kind="question",
        text="When do I have to send this: pay stubs (last thirty days)?",
        style="template",
        qtype="item_deadline",
        document="Pay stubs (last 30 days)",
        entity_kind=None,
        entity_value=None,
    )
    assert prompt_entities(q) == ("document:Pay stubs (last 30 days)",)
    assert lost_entities(q, "When do I have to send this pay stubs last 30 days?") is None
    assert lost_entities(q, "When do I have to send this, pay stubs, last thirty days?") is None
    lost = lost_entities(q, "When do I have to send this pay stubs?")
    assert lost is not None
    assert "not heard whole" in lost
    plain = prompt(kind="question", text="What is my case number?", qtype="case_number")
    plain = Prompt(**{**plain.to_json(), "entity_kind": None, "entity_value": None})
    assert prompt_entities(plain) == ()


def test_a_question_without_entities_needs_a_loose_transcript() -> None:
    plain = prompt(kind="question", text="What is my case number?", qtype="case_number")
    plain = Prompt(**{**plain.to_json(), "entity_kind": None, "entity_value": None})
    assert prompt_entities(plain) == ()
    assert lost_entities(plain, "What is my case number?") is None
    assert lost_entities(plain, "what is the case number") is None  # WER 0.4: a slip
    assert lost_entities(plain, "What is my case number?", max_wer=0.5) is None
    assert lost_entities(plain, "what") == "WER 0.80 over 0.5"  # garbled or cut off
    assert lost_entities(plain, "") == "WER 1.00 over 0.5"  # silence: every word missed
    assert lost_entities(plain, "what", max_wer=0.9) is None
    audio = encode(plain.text, IN_RATE)
    one = check(
        plain, audio, {"whisper_turbo": says("what"), "parakeet_v3": says("what is my case number")}
    )
    assert one.passed
    neither = check(plain, audio, {"whisper_turbo": says("what"), "parakeet_v3": says("cheese")})
    assert neither.reason == "wer"
    assert "whisper_turbo: WER 0.80 over 0.5" in neither.detail
    assert [h.wer for h in neither.heard] == [0.8, 1.0]


# ------------------------------------------------------------------------- the dataset


def _misheard(bad: set[str]) -> Callable[[Audio, str], str]:
    """A validator that loses the value of the prompts whose text is in ``bad``."""

    def run(audio: Audio, lang: str) -> str:
        text = tone_heard(audio, lang)
        return "nothing useful" if text in bad else text

    return run


def test_rejected_clips_are_kept_apart_and_reused(
    speech_ws: SpeechWorkspace, tmp_path: Path
) -> None:
    prompts = [p for p in read_prompts(speech_ws.cfg.paths.audio) if p.kind == "entity"][:8]
    runaway_id, lost = prompts[0], prompts[1]
    spoken: list[str] = []

    def speak(text: str, lang: str, voice: str) -> Audio:
        spoken.append(text)
        repeats = 6 if text == runaway_id.text else 1
        return tone_speak(" ".join([text] * repeats), lang, voice)

    validators = dict.fromkeys(RULES.validators, _misheard({lost.text}))
    out, rejected = tmp_path / "audio" / "synthetic", tmp_path / "audio" / REJECTED_DIR

    def run(
        rules: ClipRules = RULES, previous: dict[tuple[str, str], ClipCheck] | None = None
    ) -> tuple[list[str], list[ClipCheck]]:
        utts, checks = synthesize_prompts(
            prompts,
            speak,
            "tone",
            TONE_VOICES,  # type: ignore[arg-type]
            out,
            rules=rules,
            validators=validators,
            rejected=rejected,
            previous=previous,
        )
        return [u.prompt_id or "" for u in utts], checks

    kept, checks = run()
    reasons = {c.prompt_id: c.reason for c in checks}
    assert reasons[runaway_id.prompt_id] == "duration"
    assert reasons[lost.prompt_id] == "round_trip"
    assert runaway_id.prompt_id not in kept
    assert lost.prompt_id not in kept
    assert len(kept) == len(prompts) - 2
    on_disk = {p.stem for p in out.rglob("*.wav")}
    apart = {p.stem for p in rejected.rglob("*.wav")}
    assert on_disk == set(kept)
    assert apart == {runaway_id.prompt_id, lost.prompt_id}
    assert len(spoken) == len(prompts)
    # A rebuild under the same rules reuses every verdict and speaks nothing.
    again, checks2 = run(previous={(c.speaker, c.prompt_id): c for c in checks})
    assert (again, checks2) == (kept, checks)
    assert len(spoken) == len(prompts)
    # New rules check the stored clips again, without speaking them again; a rejected clip
    # that now passes moves into the dataset folder. The runaway still fails with all the
    # time it wants: it says the value six times, which never reads as one value.
    validators.update(dict.fromkeys(RULES.validators, tone_heard))
    looser = ClipRules(RULES.seconds_per_char, 30.0, RULES.validators)
    now, checks3 = run(looser, {(c.speaker, c.prompt_id): c for c in checks})
    assert len(spoken) == len(prompts)
    assert sorted(now) == sorted(p.prompt_id for p in prompts[1:])
    assert all(c.rules == looser.key for c in checks3)
    (still,) = [c for c in checks3 if not c.passed]
    assert still.prompt_id == runaway_id.prompt_id
    assert still.reason == "round_trip"
    assert "ambiguous" in still.detail or "unparseable" in still.detail
    assert {p.stem for p in rejected.rglob("*.wav")} == {runaway_id.prompt_id}
    assert lost.prompt_id in {p.stem for p in out.rglob("*.wav")}


def _fresh(speech_ws: SpeechWorkspace, tmp_path: Path) -> Path:
    raw = yaml.safe_load(speech_ws.config_file.read_text(encoding="utf-8"))
    raw["paths"]["audio"] = str(tmp_path / "audio")
    raw["paths"]["recordings"] = str(tmp_path / "none")
    config = tmp_path / "speech.yaml"
    config.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return config


def test_the_build_counts_rejections_and_lists_none(
    speech_ws: SpeechWorkspace, tmp_path: Path
) -> None:
    cfg = load_speech_config(_fresh(speech_ws, tmp_path), root=REPO_ROOT)
    run_script(cfg, REPO_ROOT)
    prompts = read_prompts(cfg.paths.audio)
    bad = {p.text for p in prompts if p.kind == "entity"}
    # Parakeet also garbles a few questions that Whisper reads: they pass (either may),
    # and the two validators get different pass rates.
    garbled = {p.text for p in prompts if p.kind == "question"}
    garbled = set(sorted(garbled)[:5])
    rules = clip_rules(cfg)
    synth = Synth(
        "tone",
        tone_speak,
        TONE_VOICES,  # type: ignore[arg-type]
        rules,
        {"whisper_turbo": _misheard(bad), "parakeet_v3": _misheard(bad | garbled)},
    )
    sources = run_sources(cfg, synth=synth)
    manifest = run_conditions(cfg, sources)
    rejected = {(c.speaker, c.prompt_id) for c in sources.checks if not c.passed}
    assert len(rejected) == len([p for p in prompts if p.kind == "entity"])
    assert manifest["synthetic_checked"] == len(prompts)
    assert manifest["synthetic_rejected"] == rejection_counts(sources.checks)
    assert sum(manifest["synthetic_rejected"].values()) == len(rejected)
    assert all(k.endswith("/entity/round_trip") for k in manifest["synthetic_rejected"])
    listed = read_utterances(cfg.paths.audio)
    assert not {(u.speaker, u.prompt_id) for u in listed} & rejected
    assert {u.set for u in listed if u.source == "synthetic"} == {"questions"}
    stored = read_checks(cfg.paths.audio)
    assert sorted(stored, key=lambda c: c.prompt_id) == sorted(
        sources.checks, key=lambda c: c.prompt_id
    )
    assert len(read_jsonl(cfg.paths.audio / SYNTH_CHECKS_FILE)) == len(prompts)
    assert (cfg.paths.audio / MANIFEST_FILE).is_file()
    # Each validator's own pass rate, over every clip it transcribed.
    rates = manifest["synthetic_validators"]
    assert rates == validator_rates(sources.checks)
    for lang in ("en", "es"):
        whisper, parakeet = rates[f"whisper_turbo/{lang}"], rates[f"parakeet_v3/{lang}"]
        n = len([p for p in prompts if p.language == lang])
        assert whisper["transcribed"] == parakeet["transcribed"] == n
        assert whisper["read_back"] == len(
            [p for p in prompts if p.language == lang and p.kind == "question"]
        )
    assert sum(rates[f"parakeet_v3/{x}"]["read_back"] for x in ("en", "es")) == sum(
        rates[f"whisper_turbo/{x}"]["read_back"] for x in ("en", "es")
    ) - len([p for p in prompts if p.text in garbled])
    # Every voice x language lost its entity prompts: well over 10 %, so all are flagged.
    by_voice, flags = manifest["synthetic_by_voice"], manifest["synthetic_flags"]
    assert set(by_voice) == {c.speaker for c in sources.checks}
    assert all(v["flagged"] and v["rate"] > 0.10 for v in by_voice.values())
    assert len(flags) == len(by_voice)
    assert "over the 10% limit" in flags[0]
    shown = synthetic_checks_text(cfg)
    assert f"{len(prompts)} checked, {len(rejected)} rejected and never used" in shown
    assert "| round_trip |" in shown
    assert "whisper_turbo, parakeet_v3" in shown
    assert shown.count("**Flag:**") == len(flags)
    assert "Each validator on its own" in shown
    assert "over the limit" in shown
    # A rejected clip slipped into the list stops the build, as does an unchecked one.
    clip = next(c for c in sources.checks if not c.passed)
    forged = next(u for u in listed if u.source == "synthetic")
    smuggled = type(forged)(
        **{
            **forged.to_json(),
            "speaker": clip.speaker,
            "split": clip.split,
            "prompt_id": clip.prompt_id,
            "sha256": clip.sha256,
            "utt_id": "smuggled",
        }
    )
    for checks in (sources.checks, []):
        with pytest.raises(AudioBuildError, match="without a passing check"):
            run_conditions(cfg, Sources([*listed, smuggled], sources.noise, [], checks))
    # The validators the rules name must all be loaded.
    with pytest.raises(AudioBuildError, match="no validator ASR"):
        run_sources(cfg, synth=Synth("tone", tone_speak, TONE_VOICES, rules, {}))  # type: ignore[arg-type]


def test_voice_flags_follow_the_limit() -> None:
    def clip(speaker: str, passed: bool) -> ClipCheck:
        return ClipCheck(
            "p",
            speaker,
            "val",
            "en",
            "question",
            "0",
            1.0,
            (0.5, 2.0),
            (),
            "k",
            reason=None if passed else "wer",
        )

    checks = (
        [clip("a", True)] * 9 + [clip("a", False)] + [clip("b", True)] * 8 + [clip("b", False)] * 2
    )
    rates, flags = voice_rates(checks, 0.10)
    assert rates["a"] == {
        "language": "en",
        "checked": 10,
        "rejected": 1,
        "rate": 0.1,
        "flagged": False,
    }
    assert rates["b"]["flagged"] is True  # 20 %
    assert flags == ["b (en): 2 of 10 clips rejected (20.0%), over the 10% limit"]


def test_the_session_workspace_passed_every_clip(speech_ws: SpeechWorkspace) -> None:
    assert speech_ws.manifest["synthetic_rejected"] == {}
    assert speech_ws.manifest["synthetic_flags"] == []
    assert all(v["rate"] == 1.0 for v in speech_ws.manifest["synthetic_validators"].values())
    synthetic = [u for u in read_utterances(speech_ws.cfg.paths.audio) if u.source == "synthetic"]
    assert speech_ws.manifest["synthetic_checked"] == len(synthetic) > 0


def test_the_report_before_any_build(speech_ws: SpeechWorkspace, tmp_path: Path) -> None:
    cfg = load_speech_config(_fresh(speech_ws, tmp_path), root=REPO_ROOT)
    assert synthetic_checks_text(cfg) == "Synthetic clips: not built yet."


def test_the_checks_config(speech_ws: SpeechWorkspace, tmp_path: Path) -> None:
    repo = load_speech_config(root=REPO_ROOT).synthetic.checks
    assert repo.asr == ("whisper_turbo", "parakeet_v3")
    assert repo.seconds_per_char == (0.035, 0.15)
    assert (repo.max_wer, repo.flag_rejection_rate) == (0.5, 0.10)
    base = yaml.safe_load(speech_ws.config_file.read_text(encoding="utf-8"))
    for change, message in [
        ({"asr": ["qwen3_tts"]}, "qwen3_tts: used as asr but declared tts"),
        ({"asr": ["nope"]}, "nope: not declared"),
        ({"seconds_per_char": [0.2, 0.1]}, "seconds_per_char"),
        ({"asr": []}, "at least 1"),
        ({"max_wer": 0}, "max_wer"),
        ({"flag_rejection_rate": 1.0}, "flag_rejection_rate"),
    ]:
        raw = yaml.safe_load(yaml.safe_dump(base))
        raw["synthetic"]["checks"].update(change)
        path = tmp_path / "bad.yaml"
        path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
        with pytest.raises(ConfigError, match=message):
            load_speech_config(path, root=REPO_ROOT)


def test_synthetic_rows_never_make_a_headline() -> None:
    from noticewise.speech.evals.report import NO_REAL, _two_tables, split_sources

    cell = {"entity_accuracy": {"value": 0.9, "lo": 0.8, "hi": 0.95, "n": 10}}
    by = {"en/clean/synthetic": cell, "en/clean/human": cell, "en/date:numeric/public": cell}
    real, synthetic = split_sources(by)
    assert set(real) == {"en/clean/human", "en/date:numeric/public"}
    assert set(synthetic) == {"en/clean/synthetic"}
    only = _two_tables(
        "Cascade", {"en/clean/synthetic": cell}, ["Group", "Acc", "n"], ("entity_accuracy",)
    )
    head, secondary = only.split("*Cascade, synthetic voices (secondary, not a headline result)*")
    assert NO_REAL in head
    assert "synthetic voices" in secondary
