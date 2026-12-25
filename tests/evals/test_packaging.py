"""Packaging and pipeline wiring for Step 3: the macOS-only models extra, one OpenCV, the
DVC eval stages."""

from __future__ import annotations

import importlib.metadata
import json
import tomllib

import yaml

from noticewise.cli import app
from tests.conftest import REPO_ROOT

MAC_MARKER = "sys_platform == 'darwin' and platform_machine == 'arm64'"
EVAL_STAGES = (
    "eval_simulated",
    "eval_val_ocr_llm",
    "eval_val_vlm",
    "eval_test_ocr_llm",
    "eval_test_vlm",
)


def _pyproject() -> dict[str, object]:
    return tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_models_extra_is_apple_silicon_only() -> None:
    project = _pyproject()["project"]
    assert isinstance(project, dict)
    models = project["optional-dependencies"]["models"]
    assert models
    for requirement in models:
        name, marker = requirement.split(";", 1)
        assert "==" in name, requirement  # pinned exactly: outputs are cached by version
        assert marker.strip() == MAC_MARKER, requirement
    assert project["optional-dependencies"]["tracking"] == ["mlflow==3.18.0"]


def test_exactly_one_opencv_is_installed() -> None:
    """mlx-vlm's opencv-python is overridden away; the pinned headless build provides cv2."""
    tool = _pyproject()["tool"]
    assert isinstance(tool, dict)
    assert tool["uv"]["override-dependencies"] == ["opencv-python; sys_platform == 'never'"]
    names = {d.metadata["Name"].lower() for d in importlib.metadata.distributions()}
    opencv = {n for n in names if n.startswith("opencv")}
    assert opencv == {"opencv-python-headless"}


def test_dvc_eval_stages() -> None:
    stages = yaml.safe_load((REPO_ROOT / "dvc.yaml").read_text(encoding="utf-8"))["stages"]
    assert tuple(k for k in stages if k.startswith("eval_")) == EVAL_STAGES
    outputs = {
        out if isinstance(out, str) else next(iter(out))
        for stage in stages.values()
        for out in stage.get("outs", [])
    }
    group = next(g for g in app.registered_groups if g.name == "eval")
    assert group.typer_instance is not None
    commands = {c.name for c in group.typer_instance.registered_commands}
    assert {"run", "report", "freeze", "build-simulated", "latency"} <= commands
    for name in EVAL_STAGES:
        stage = stages[name]
        cmds = stage["cmd"] if isinstance(stage["cmd"], list) else [stage["cmd"]]
        for cmd in cmds:
            words = cmd.split()
            assert words[0:2] == ["uv", "run"]
            at = words.index("noticewise")
            assert words[at + 1] == "eval", cmd
            assert words[at + 2] in commands, cmd
        for dep in stage["deps"]:
            # A dependency is either in the repository or built by another stage; DVC
            # outputs are not in a fresh checkout (CI), so existence alone can't be required.
            assert (REPO_ROOT / dep).exists() or dep in outputs, (name, dep)
    ledger = REPO_ROOT / "docs" / "results" / "step3_test_runs.jsonl"
    finished = {
        json.loads(line)["pipeline"]
        for line in ledger.read_text().splitlines()
        if json.loads(line)["event"] == "finished"
    }
    for name in ("eval_test_ocr_llm", "eval_test_vlm"):
        assert "frozen" in stages[name]["params"][0]["configs/eval.yaml"]
        # Once a pipeline's test run has finished, dvc repro must never rerun it.
        if name.removeprefix("eval_test_") in finished:
            assert stages[name].get("frozen") is True, name
        for metric in stages[name]["metrics"]:
            assert next(iter(metric.values())) == {"cache": False}
