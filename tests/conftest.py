"""Shared test fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from noticewise.config import CONFIG_ENV_VAR

# Session fixtures shared by several test packages. As plugins they are defined once, so a
# session builds each of them once (a fixture imported into two conftests is built twice).
pytest_plugins = [
    "tests.fixtures.data",
    "tests.fixtures.dataset",
    "tests.fixtures.evals",
    "tests.fixtures.speech",
]

REPO_ROOT = Path(__file__).resolve().parents[1]

VALID_CONFIG_YAML = """\
project: noticewise
languages: [en, es]
paths:
  data: data
  models: models
  logs: logs
logging:
  level: INFO
  redact_pii: true
privacy:
  retain_raw_inputs: false
  allow_remote_inference: false
"""


@pytest.fixture(autouse=True)
def _no_config_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep a developer's $NOTICEWISE_CONFIG from leaking into tests."""
    monkeypatch.delenv(CONFIG_ENV_VAR, raising=False)


@pytest.fixture
def fake_project(tmp_path: Path) -> Path:
    """A minimal project tree: pyproject.toml naming noticewise plus configs/base.yaml."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "noticewise"\n', encoding="utf-8")
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "base.yaml").write_text(VALID_CONFIG_YAML, encoding="utf-8")
    return tmp_path
