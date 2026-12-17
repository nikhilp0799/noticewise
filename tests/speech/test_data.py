"""Prompts, splits, recordings ingest, noise, conditions and the audio manifest."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np
import pytest
import yaml

from noticewise.speech.audio import write_wav
from noticewise.speech.data.build import (
    FLAGS_FILE,
    AudioBuildError,
    Sources,
    load_condition,
    read_prompts,
    run_conditions,
    script_markdown,
    synthetic_voices,
)
from noticewise.speech.data.corpus import (
    NoiseFile,
    Utterance,
    conditions_for,
    hash_unit,
    leaks,
    read_conditions,
    read_jsonl,
    read_utterances,
    split_by_hash,
    with_split,
)
from noticewise.speech.data.scripts import (
    SPEECH_SPLIT_OF,
    Prompt,
    date_forms,
    digits_check,
    dumps,
    money_forms,
    phone_forms,
)
from noticewise.speech.data.sources import (
    PublicItem,
    SourceError,
    check_recording,
    read_fleurs,
    read_mls,
    read_noise,
    read_speakers,
    select_public,
    voice_splits,
)
from noticewise.speech.fake import encode
from noticewise.speech.itn import extract
from noticewise.speech.schema import IN_RATE, Audio
from tests.fixtures.speech import SpeechWorkspace


def test_prompts_come_from_eval_notices_of_their_own_split(speech_ws: SpeechWorkspace) -> None:
    from noticewise.speech.data.build import eval_notices
    from tests.conftest import REPO_ROOT

    prompts = read_prompts(speech_ws.cfg.paths.audio)
    split_of = {
        n.notice_id: SPEECH_SPLIT_OF.get(s) for n, s in eval_notices(speech_ws.cfg, REPO_ROOT)
    }
    assert prompts
    assert all(split_of[p.notice_id] == p.split for p in prompts)  # test values stay in test
    assert {p.split for p in prompts} == {"val", "test"}
    assert digits_check(prompts) == []  # every value is written in words
    assert all(p.machine_translated == (p.language == "es") for p in prompts)
    assert len({p.prompt_id for p in prompts}) == len(prompts)
    entities = [p for p in prompts if p.kind == "entity"]
    for p in entities:
        assert p.entity_kind is not None
        assert p.entity_value is not None
        heard = extract(p.entity_kind, p.text, p.language)  # type: ignore[arg-type]
        assert not heard.unparseable, p.text  # every prompt is read whole
        assert len(heard.values) == 1, p.text
    assert Prompt.from_json(prompts[0].to_json()) == prompts[0]
    assert dumps(prompts[:2]).count("\n") == 2


def test_scripts_are_readable_markdown(speech_ws: SpeechWorkspace) -> None:
    prompts = read_prompts(speech_ws.cfg.paths.audio)
    text = script_markdown(prompts, "val", "es")
    assert text.startswith("# Recording script: val, es")
    assert (speech_ws.cfg.paths.audio / "scripts" / "test_en.md").is_file()


def test_spoken_forms() -> None:
    assert set(date_forms("2026-12-04", "en")) == {
        "month_day_year",
        "day_of_month_year",
        "numeric",
        "month_day",
    }
    assert date_forms("2026-12-04", "es")["day_month"] == ("cuatro de diciembre", False)
    assert "hundreds" in money_forms("1600.00", "en")
    assert "hundreds" not in money_forms("1650.00", "en")
    assert phone_forms("+12075550170", "en")["oh"][0].startswith("two oh seven")
    for style, (text, year_said) in date_forms("2026-12-04", "en").items():
        want = "2026-12-04" if year_said else "--12-04"
        assert extract("date", text, "en").values == (want,), style


def test_the_manifest_has_no_leaks_and_counts(speech_ws: SpeechWorkspace) -> None:
    m = speech_ws.manifest
    assert m["leaks"] == []
    assert m["speakers"] == {
        "test/human": 1,
        "test/synthetic": 2,
        "val/human": 1,
        "val/synthetic": 2,
    }
    utts = read_utterances(speech_ws.cfg.paths.audio)
    assert leaks(utts) == []
    by_speaker = Counter((u.source, u.speaker, u.split) for u in utts)
    assert len({(s, sp) for s, sp, _ in by_speaker}) == len(by_speaker)
    human = [u for u in utts if u.source == "human"]
    assert {u.speaker for u in human} == {"spk01", "spk02"}  # spk03 withdrew
    assert not (speech_ws.cfg.paths.audio / "human" / "spk03").exists()
    flags = read_jsonl(speech_ws.cfg.paths.audio / FLAGS_FILE)
    reasons = " ".join(f["reason"] for f in flags)
    assert "for a val speaker" in reasons
    assert "too quiet" in reasons


def test_conditions_draw_noise_from_their_own_split(speech_ws: SpeechWorkspace) -> None:
    cfg = speech_ws.cfg
    utts = {u.utt_id: u for u in read_utterances(cfg.paths.audio)}
    noise = {n["noise_id"]: NoiseFile(**n) for n in read_jsonl(cfg.paths.audio / "noise.jsonl")}
    conds = read_conditions(cfg.paths.audio)
    assert {c.snr_db for c in conds} == {None, 10.0, 0.0}
    for c in conds:
        if c.noise_id is not None:
            assert noise[c.noise_id].split == utts[c.utt_id].split
    noisy = next(c for c in conds if c.snr_db == 0.0)
    _, measured = load_condition(cfg, utts[noisy.utt_id], noisy, noise)
    assert measured is not None
    assert abs(measured) < 0.1
    clean = next(c for c in conds if c.noise_id is None)
    _, none = load_condition(cfg, utts[clean.utt_id], clean, noise)
    assert none is None


def test_a_leak_stops_the_build(speech_ws: SpeechWorkspace) -> None:
    u = read_utterances(speech_ws.cfg.paths.audio)[0]
    other = with_split(u, "test" if u.split == "val" else "val")
    with pytest.raises(AudioBuildError, match="two splits"):
        run_conditions(
            speech_ws.cfg,
            Sources([u, Utterance.from_json({**other.to_json(), "utt_id": "x"})], [], [], []),
        )


def test_hash_splits_and_voices() -> None:
    assert 0 <= hash_unit("s", "k") < 1
    assert split_by_hash("s", "k", 0.0) == "test"
    assert split_by_hash("s", "k", 0.99999) == "val"
    voices = voice_splits(["a", "b", "c", "d"], {"val": 2, "test": 2}, "salt")
    assert Counter(voices.values()) == {"val": 2, "test": 2}
    with pytest.raises(SourceError, match="needed"):
        voice_splits(["a"], {"val": 1, "test": 1}, "salt")


def test_synthetic_voices_from_the_config(speech_ws: SpeechWorkspace) -> None:
    voices = synthetic_voices(speech_ws.cfg, "omnivoice")
    assert set(voices) == {"en", "es"}
    assert all(Counter(v.values()) == {"val": 2, "test": 2} for v in voices.values())


def test_recording_checks() -> None:
    speech = Audio.silence(0.2).concat(encode("one two three four", IN_RATE))
    assert check_recording(speech.concat(Audio.silence(0.5)), "one two three four") is None
    assert "length" in (check_recording(Audio.silence(0.1), "x") or "")
    assert "quiet" in (check_recording(Audio.silence(2), "x") or "")
    loud = Audio(np.ones(IN_RATE, dtype=np.float32), IN_RATE)
    assert "clipped" in (check_recording(loud, "x") or "")
    long_text = " ".join(["word"] * 200)
    assert "words per second" in (check_recording(speech, long_text) or "")


def test_speaker_lists_are_validated(tmp_path: Path) -> None:
    assert read_speakers(tmp_path) == []
    (tmp_path / "speakers.yaml").write_text(
        "speakers:\n  - {speaker_id: Maria, languages: [es], split: val, consent_signed: null,"
        " consent_version: 1}\n",
        encoding="utf-8",
    )
    with pytest.raises(SourceError, match="invalid"):
        read_speakers(tmp_path)
    row = (
        "{speaker_id: spk01, languages: [es], split: val, consent_signed: null, consent_version: 1}"
    )
    (tmp_path / "speakers.yaml").write_text(f"speakers:\n  - {row}\n  - {row}\n", encoding="utf-8")
    with pytest.raises(SourceError, match="twice"):
        read_speakers(tmp_path)


def test_noise_licences_are_enforced(tmp_path: Path) -> None:
    write_wav(tmp_path / "a.wav", Audio(np.full(100, 0.1, np.float32), IN_RATE))
    kwargs = {"allowed": ["CC0-1.0"], "categories": ["tv"], "salt": "s", "val_fraction": 0.5}
    assert read_noise(tmp_path, **kwargs) == []  # type: ignore[arg-type]

    def manifest(**entry: str) -> None:
        base = {
            "path": "a.wav",
            "source": "X",
            "category": "tv",
            "licence": "CC0-1.0",
            "attribution": "x",
        }
        (tmp_path / "manifest.yaml").write_text(yaml.safe_dump({"files": [{**base, **entry}]}))

    manifest(licence="CC-BY-NC-4.0")
    with pytest.raises(SourceError, match="not allowed"):
        read_noise(tmp_path, **kwargs)  # type: ignore[arg-type]
    manifest(category="kitchen")
    with pytest.raises(SourceError, match="unknown category"):
        read_noise(tmp_path, **kwargs)  # type: ignore[arg-type]
    manifest(path="missing.wav")
    with pytest.raises(SourceError, match="missing"):
        read_noise(tmp_path, **kwargs)  # type: ignore[arg-type]
    manifest()
    (noise,) = read_noise(tmp_path, **kwargs)  # type: ignore[arg-type]
    assert noise.noise_id == "x-a"
    assert noise.sha256
    (tmp_path / "manifest.yaml").write_text("files: 3")
    with pytest.raises(SourceError, match="invalid"):
        read_noise(tmp_path, **kwargs)  # type: ignore[arg-type]


def test_public_set_readers_and_speaker_selection(tmp_path: Path) -> None:
    mls = tmp_path / "mls"
    (mls / "audio" / "12" / "34").mkdir(parents=True)
    (mls / "audio" / "12" / "34" / "12_34_000001.flac").write_bytes(b"")
    (mls / "transcripts.txt").write_text("12_34_000001\thola mundo\n12_34_000002\tmissing\n\n")
    items = read_mls(mls, "es")
    assert [(i.speaker, i.text) for i in items] == [("12", "hola mundo")]
    fleurs = tmp_path / "fleurs"
    (fleurs / "audio" / "test").mkdir(parents=True)
    (fleurs / "audio" / "test" / "a.wav").write_bytes(b"")
    (fleurs / "test.tsv").write_text("7\ta.wav\tHello there.\thello there\n8\tb.wav\tx\tx\nshort\n")
    (f,) = read_fleurs(fleurs, "en")
    assert f.speaker is None
    assert f.text == "Hello there."
    with pytest.raises(SourceError, match="download MLS"):
        read_mls(tmp_path, "es")
    with pytest.raises(SourceError, match="download FLEURS"):
        read_fleurs(tmp_path, "es")
    with pytest.raises(SourceError, match="speaker ids"):
        select_public([f], salt="s", val_fraction=0.5, per_split={"val": 1, "test": 1})
    many = [PublicItem(f"u{i}", f"spk{i % 7}", "en", Path("x"), "t") for i in range(70)]
    chosen = select_public(many, salt="s", val_fraction=0.4, per_split={"val": 5, "test": 8})
    splits = Counter(s for _, s in chosen)
    assert splits["val"] <= 5
    assert splits["test"] <= 8
    by_speaker: dict[str, set[str]] = {}
    for item, split in chosen:
        by_speaker.setdefault(item.speaker or "", set()).add(split)
    assert all(len(s) == 1 for s in by_speaker.values())


def test_conditions_without_noise_are_clean_only() -> None:
    u = Utterance("u1", "questions", "synthetic", "v", "val", "en", "p.wav", "0" * 64, 1.0, "hi")
    conds = conditions_for([u], [], [10.0], ["tv"])
    assert [c.category for c in conds] == ["clean"]
