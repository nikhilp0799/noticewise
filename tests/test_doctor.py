"""Tests for noticewise.doctor."""

from __future__ import annotations

import subprocess
from typing import Any

import pytest

from noticewise import doctor


def _fake_run(stdout: str) -> Any:
    def run(*_args: Any, **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout)

    return run


def test_not_apple_silicon_off_darwin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor.platform, "system", lambda: "Linux")
    assert doctor.is_apple_silicon() is False


def test_apple_silicon_native(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(doctor.platform, "machine", lambda: "arm64")
    assert doctor.is_apple_silicon() is True


@pytest.mark.parametrize(("sysctl_out", "expected"), [("1\n", True), ("0\n", False), ("", False)])
def test_apple_silicon_under_rosetta(
    monkeypatch: pytest.MonkeyPatch, sysctl_out: str, expected: bool
) -> None:
    monkeypatch.setattr(doctor.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(doctor.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(doctor.subprocess, "run", _fake_run(sysctl_out))
    assert doctor.is_apple_silicon() is expected


def test_apple_silicon_sysctl_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: Any, **_kwargs: Any) -> None:
        raise FileNotFoundError("sysctl")

    monkeypatch.setattr(doctor.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(doctor.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(doctor.subprocess, "run", boom)
    assert doctor.is_apple_silicon() is False


def test_run_checks_reports_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    present = {"docker": "/usr/local/bin/docker"}
    monkeypatch.setattr(doctor.shutil, "which", present.get)
    monkeypatch.setattr(doctor, "is_apple_silicon", lambda: True)
    checks = {c.name: c for c in doctor.run_checks()}
    assert list(checks) == [
        "python",
        "os / arch",
        "apple silicon",
        "nvidia-smi",
        "ffmpeg",
        "docker",
    ]
    assert checks["python"].ok is True
    assert checks["apple silicon"].value == "yes"
    assert checks["docker"].value == "yes (/usr/local/bin/docker)"
    assert checks["ffmpeg"].value == "no"
    assert checks["nvidia-smi"].value == "no"
