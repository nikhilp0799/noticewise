"""configs/speech.yaml validation, the speech CLI and the DVC speech stages."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError
from typer.testing import CliRunner

from noticewise import speech_cli
from noticewise.cli import app
from noticewise.config import ROOT_CONTEXT_KEY, ConfigError
from noticewise.speech.config import SpeechConfig, load_speech_config
from noticewise.speech.evals.toolkit import fake_toolkit
from tests.conftest import REPO_ROOT
from tests.fixtures.speech import SpeechWorkspace

runner = CliRunner()


def raw_config() -> dict[str, Any]:
    raw: dict[str, Any] = yaml.safe_load(
        (REPO_ROOT / "configs" / "speech.yaml").read_text(encoding="utf-8")
    )
    raw.pop("frozen", None)
    return raw


def validate(raw: dict[str, Any]) -> SpeechConfig:
    return SpeechConfig.model_validate(raw, context={ROOT_CONTEXT_KEY: REPO_ROOT})


def test_the_repo_config_loads() -> None:
    cfg = load_speech_config(root=REPO_ROOT)
    assert cfg.languages == ("en", "es")
    assert cfg.judge_for("whisper_turbo") == "parakeet_v3"
    assert cfg.judge_for("parakeet_v3") == "whisper_turbo"
    assert "kokoro" not in cfg.models  # dropped: GPL espeak-ng, and no shim (decision 1)
    assert all(m.enabled for m in cfg.models.values())
    assert cfg.models["qwen3_tts"].tokens_per_second == 12.5
    assert cfg.tts_guard.retries == 1
    assert cfg.models["qwen3_asr_1_7b"].generate_options("es") == {"language": "Spanish"}
    assert cfg.models["omnivoice"].generate_options("en", "male adult") == {
        "instruct": "male adult"
    }
    with pytest.raises(KeyError):
        cfg.judge_for("mystery")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda r: r.update(languages=["en", "ht"]), "no verbaliser or ITN"),
        (lambda r: r["models"]["parakeet_v3"].update(languages=["en"]), "does not cover"),
        (
            lambda r: r["models"]["qwen3_tts"].update(enabled=False, disabled_reason="test"),
            "disabled",
        ),
        (lambda r: r["cascade"].update(tts="nope"), "not declared"),
        (lambda r: r["cascade"].update(tts="whisper_turbo"), "used as tts"),
        (
            lambda r: r["cascade"]["stages"][1].update(values=["silence_500", "soon"]),
            "silence_<ms>",
        ),
        (lambda r: r["cascade"].update(base={"asr": "whisper_turbo"}), "exactly the stage knobs"),
        (lambda r: r["cascade"]["base"].update(asr="parakeet_v3"), "first value"),
        (lambda r: r["models"]["qwen3_tts"].update(enabled=False), "disabled_reason"),
        (lambda r: r["tts_guard"].update(ratio_grid=[2.0, 1.5]), "ascend"),
        (lambda r: r["tts_guard"].update(ratio_grid=[1.0, 2.0]), "above 1"),
        (lambda r: r.update(comparison_tts=["kokoro"]), "Extra inputs"),
        (lambda r: r["question_templates_es"].pop("premium"), "Spanish question templates"),
    ],
)
def test_config_errors(change: Any, message: str) -> None:
    raw = raw_config()
    change(raw)
    with pytest.raises(ValidationError, match=message):
        validate(raw)


def test_loader_errors(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_speech_config(tmp_path / "none.yaml", root=REPO_ROOT)
    bad = tmp_path / "bad.yaml"
    bad.write_text("[unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_speech_config(bad, root=REPO_ROOT)
    bad.write_text("- a list\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="mapping"):
        load_speech_config(bad, root=REPO_ROOT)
    bad.write_text("version: 1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="invalid"):
        load_speech_config(bad, root=REPO_ROOT)


def test_cli_check_say_and_errors(tmp_path: Path) -> None:
    out = runner.invoke(app, ["speech", "check"])
    assert out.exit_code == 0, out.output
    assert "qwen3_tts" in out.output
    assert "kokoro" not in out.output
    raw = raw_config()
    raw["models"]["qwen3_asr_0_6b"].update(enabled=False, disabled_reason="too slow here")
    raw["cascade"]["size_points"] = ["whisper_turbo_4bit"]
    edited = tmp_path / "speech.yaml"
    edited.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    out = runner.invoke(app, ["speech", "check", "--config", str(edited)])
    assert out.exit_code == 0, out.output
    assert "excluded (too slow here)" in out.output
    said = runner.invoke(app, ["speech", "say", "2026-07-09", "--kind", "date", "--lang", "es"])
    assert said.exit_code == 0
    assert "jueves nueve de julio" in said.output
    assert "2026-07-09" in said.output
    for kind, value in (("money", "613.63"), ("id", "WM-RN-1807"), ("phone", "2075550170")):
        assert runner.invoke(app, ["speech", "say", value, "--kind", kind]).exit_code == 0
    missing = runner.invoke(app, ["speech", "check", "-c", str(tmp_path / "none.yaml")])
    assert missing.exit_code == 1
    assert "not found" in missing.output


def test_cli_campaign_with_fakes(
    speech_ws: SpeechWorkspace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    config = tmp_path / "speech.yaml"
    shutil.copy(speech_ws.config_file, config)
    raw = yaml.safe_load(config.read_text(encoding="utf-8"))
    for key in ("cache", "runs", "results"):
        raw["paths"][key] = str(tmp_path / key)
    config.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(speech_cli, "toolkit_factory", lambda _cfg, _root: fake_toolkit())
    c = ["-c", str(config)]
    assert runner.invoke(app, ["speech", "run", "--split", "test", *c]).exit_code == 1
    val = runner.invoke(app, ["speech", "run", "--split", "val", *c])
    assert val.exit_code == 0, val.output
    froze = runner.invoke(app, ["speech", "freeze", *c])
    assert froze.exit_code == 0
    assert "frozen" in froze.output
    assert runner.invoke(app, ["speech", "freeze", *c]).exit_code == 1
    latency = runner.invoke(app, ["speech", "latency", "--asr", "whisper_turbo", *c])
    assert latency.exit_code == 0, latency.output
    test = runner.invoke(app, ["speech", "run", "--split", "test", *c])
    assert test.exit_code == 0, test.output
    report = runner.invoke(app, ["speech", "report", *c])
    assert report.exit_code == 0
    text = (tmp_path / "results" / "step4_speech.md").read_text(encoding="utf-8")
    assert "whisper_turbo+silence_500" in text


def test_cli_script_and_build_audio(speech_ws: SpeechWorkspace, tmp_path: Path) -> None:
    config = tmp_path / "speech.yaml"
    raw = yaml.safe_load(speech_ws.config_file.read_text(encoding="utf-8"))
    raw["paths"]["audio"] = str(tmp_path / "audio")
    raw["paths"]["recordings"] = str(tmp_path / "none")
    config.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    c = ["-c", str(config)]
    assert runner.invoke(app, ["speech", "build-audio", *c]).exit_code == 1  # no prompts yet
    script = runner.invoke(app, ["speech", "script", *c])
    assert script.exit_code == 0
    assert "prompts" in script.output
    built = runner.invoke(app, ["speech", "build-audio", "--fake", *c])
    assert built.exit_code == 0, built.output
    assert '"leaks": []' in built.output
    manifest = json.loads(built.output)
    assert manifest["synthetic_checked"] > 0  # every tone clip went through the checks
    assert manifest["synthetic_rejected"] == {}


def test_dvc_speech_stages() -> None:
    stages = yaml.safe_load((REPO_ROOT / "dvc.yaml").read_text(encoding="utf-8"))["stages"]
    speech = [k for k in stages if k.startswith("speech_")]
    assert speech == ["speech_script", "speech_audio", "speech_val", "speech_test"]
    group = next(g for g in app.registered_groups if g.name == "speech")
    assert group.typer_instance is not None
    commands = {c.name for c in group.typer_instance.registered_commands}
    for name in speech:
        assert stages[name]["cmd"].split(" speech ", 1)[1].split()[0] in commands
    audio = stages["speech_audio"]
    outs = {o if isinstance(o, str) else next(iter(o)) for o in audio["outs"]}
    assert {"data/audio/rejected", "data/audio/synthetic_checks.jsonl"} <= outs
    params = set(audio["params"][0]["configs/speech.yaml"])
    cfg = load_speech_config(root=REPO_ROOT)
    assert {f"models.{k}" for k in cfg.synthetic.checks.asr} <= params  # the validators
    assert "src/noticewise/speech/itn.py" in audio["deps"]
