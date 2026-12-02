"""Tests for the noticewise CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from noticewise import __version__
from noticewise.cli import app
from noticewise.config import CONFIG_ENV_VAR

runner = CliRunner()


def test_help_lists_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in ("version", "config", "doctor"):
        assert command in result.output


def test_no_args_shows_help() -> None:
    result = runner.invoke(app, [])
    assert "Usage" in result.output


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.output.strip() == f"noticewise {__version__}"


def test_config_show_prints_validated_json(
    fake_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(fake_project)
    result = runner.invoke(app, ["config", "show"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["languages"] == ["en", "es"]
    assert data["paths"]["data"] == str((fake_project / "data").resolve())
    assert data["privacy"] == {"retain_raw_inputs": False, "allow_remote_inference": False}


def test_config_show_explicit_and_env(fake_project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(fake_project)
    other = fake_project / "other.yaml"
    other.write_text(
        (fake_project / "configs" / "base.yaml")
        .read_text(encoding="utf-8")
        .replace("project: noticewise", "project: other"),
        encoding="utf-8",
    )
    result = runner.invoke(app, ["config", "show", "--config", str(other)])
    assert json.loads(result.output)["project"] == "other"

    monkeypatch.setenv(CONFIG_ENV_VAR, str(other))
    result = runner.invoke(app, ["config", "show"])
    assert json.loads(result.output)["project"] == "other"


def test_config_show_invalid_exits_nonzero(fake_project: Path) -> None:
    bad = fake_project / "bad.yaml"
    bad.write_text("project: noticewise\nunknown: 1\n", encoding="utf-8")
    result = runner.invoke(app, ["config", "show", "-c", str(bad)])
    assert result.exit_code == 1
    assert "error:" in result.output
    assert "unknown" in result.output


def test_doctor_reports_every_check() -> None:
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0, result.output
    for name in ("python", "os / arch", "apple silicon", "nvidia-smi", "ffmpeg", "docker"):
        assert name in result.output


def test_python_dash_m_entrypoint() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "noticewise", "version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == f"noticewise {__version__}"


# --------------------------------------------------------------------- data generate


def test_data_generate_end_to_end(tmp_path: Path) -> None:
    out = tmp_path / "run"
    result = runner.invoke(app, ["data", "generate", "--n", "2", "--seed", "4", "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert "wrote 2 notices" in result.output
    lines = (out / "ground_truth.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert (out / "manifest.json").is_file()

    again = runner.invoke(app, ["data", "generate", "--n", "2", "--out", str(out)])
    assert again.exit_code == 1
    assert "not empty" in again.output


def test_data_generate_default_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("noticewise.cli.find_project_root", lambda: tmp_path)
    result = runner.invoke(app, ["data", "generate", "--n", "1", "--seed", "9"])
    assert result.exit_code == 0, result.output
    runs = list((tmp_path / "data" / "synthetic").iterdir())
    assert len(runs) == 1
    assert runs[0].name.startswith("coverage_renewal_request-s9-n1-")


def test_data_generate_bad_config(tmp_path: Path) -> None:
    bad = tmp_path / "data.yaml"
    bad.write_text("templates_dir: x\n", encoding="utf-8")
    result = runner.invoke(
        app, ["data", "generate", "--config", str(bad), "--out", str(tmp_path / "o")]
    )
    assert result.exit_code == 1
    assert "is invalid" in result.output


def test_data_generate_without_extra(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for module in ("noticewise.data.generate", "noticewise.data.render", "noticewise.data.locate"):
        monkeypatch.delitem(sys.modules, module, raising=False)
    monkeypatch.setitem(sys.modules, "weasyprint", None)
    result = runner.invoke(app, ["data", "generate", "--out", str(tmp_path / "o")])
    assert result.exit_code == 1
    assert "weasyprint is not installed" in result.output
    assert "uv sync --extra data" in result.output


# --------------------------------------------------------------------- photos (Step 2B)


def test_printset_simulate_and_ingest_commands(tmp_path: Path) -> None:
    ps = tmp_path / "ps"
    result = runner.invoke(app, ["data", "printset", "--n", "1", "--seed", "3", "--out", str(ps)])
    assert result.exit_code == 0, result.output
    assert "printset.pdf" in result.output
    assert "checklist.md" in result.output
    raw = tmp_path / "raw"
    result = runner.invoke(
        app,
        [
            "data",
            "simulate-photos",
            "--printset",
            str(ps),
            "--out",
            str(raw),
            "--variants",
            "mild_tilt",
        ],
    )
    assert result.exit_code == 0, result.output
    assert list((raw / "tilted_30deg").glob("*.jpg"))
    out = tmp_path / "curated"
    result = runner.invoke(
        app,
        [
            "data",
            "ingest-photos",
            "--raw",
            str(raw),
            "--out",
            str(out),
            "--printset",
            str(ps),
            "--no-ocr",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "ingested 1 photos (accepted 1" in result.output
    assert (out / "review.md").is_file()
    audit = tmp_path / "audit"
    result = runner.invoke(
        app,
        [
            "data",
            "audit-photos",
            "--curated",
            str(out),
            "--printset",
            str(ps),
            "--out",
            str(audit),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "audited 1 photos" in result.output
    assert "audit noise (simulated flat photos)" in result.output
    assert (audit / "audit.md").is_file()
    no_ingest = runner.invoke(
        app,
        ["data", "audit-photos", "--curated", str(tmp_path / "nothing"), "--printset", str(ps)],
    )
    assert no_ingest.exit_code == 1
    assert "run data ingest-photos first" in no_ingest.output

    again = runner.invoke(app, ["data", "printset", "--n", "1", "--seed", "3", "--out", str(ps)])
    assert again.exit_code == 1
    assert "not empty" in again.output
    bad = runner.invoke(
        app, ["data", "simulate-photos", "--printset", str(ps), "--variants", "nope"]
    )
    assert bad.exit_code == 1
    assert "unknown variants" in bad.output
    missing = runner.invoke(
        app,
        [
            "data",
            "ingest-photos",
            "--raw",
            str(raw),
            "--out",
            str(tmp_path / "o"),
            "--printset",
            str(tmp_path),
        ],
    )
    assert missing.exit_code == 1
    assert "no printsets found" in missing.output


def test_photo_commands_without_the_vision_extra(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for module in [m for m in sys.modules if m.startswith("noticewise.data.photos")]:
        monkeypatch.delitem(sys.modules, module, raising=False)
    monkeypatch.setitem(sys.modules, "cv2", None)
    for args in (
        ["data", "printset", "--out", str(tmp_path / "p")],
        ["data", "ingest-photos", "--out", str(tmp_path / "c")],
        ["data", "simulate-photos", "--printset", str(tmp_path)],
        ["data", "audit-photos", "--out", str(tmp_path / "a")],
    ):
        result = runner.invoke(app, args)
        assert result.exit_code == 1, args
        assert "uv sync --extra data --extra vision" in result.output
