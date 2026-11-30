"""Tests for noticewise.config."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from noticewise.config import (
    CONFIG_ENV_VAR,
    ISO_639_1_CODES,
    AppConfig,
    ConfigError,
    find_project_root,
    load_config,
    resolve_config_path,
)
from tests.conftest import REPO_ROOT, VALID_CONFIG_YAML


def _raw() -> dict[str, Any]:
    data = yaml.safe_load(VALID_CONFIG_YAML)
    assert isinstance(data, dict)
    return data


def _write(path: Path, data: dict[str, Any]) -> Path:
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


# --------------------------------------------------------------------- the shipped file


def test_repo_base_config_is_valid() -> None:
    cfg = load_config(REPO_ROOT / "configs" / "base.yaml", root=REPO_ROOT)
    assert cfg.project == "noticewise"
    assert cfg.languages == ("en",)
    assert cfg.logging.redact_pii is True
    assert cfg.privacy.retain_raw_inputs is False
    assert cfg.privacy.allow_remote_inference is False
    assert cfg.paths.data == (REPO_ROOT / "data").resolve()


def test_iso_639_1_table_is_complete() -> None:
    # 183 registered codes; every one is two lowercase ASCII letters.
    assert len(ISO_639_1_CODES) == 183
    assert all(len(c) == 2 and c.isascii() and c.islower() for c in ISO_639_1_CODES)


# --------------------------------------------------------------------- path resolution


def test_relative_paths_resolve_against_project_root(
    fake_project: Path, monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    monkeypatch.chdir(elsewhere)  # cwd must not matter
    cfg = load_config(root=fake_project)
    assert cfg.paths.data == (fake_project / "data").resolve()
    assert cfg.paths.models == (fake_project / "models").resolve()
    assert cfg.paths.logs == (fake_project / "logs").resolve()


def test_absolute_paths_are_kept(fake_project: Path, tmp_path: Path) -> None:
    raw = _raw()
    raw["paths"]["data"] = str(tmp_path / "abs-data")
    cfg = load_config(_write(fake_project / "abs.yaml", raw), root=fake_project)
    assert cfg.paths.data == tmp_path / "abs-data"


def test_root_found_by_walking_up_from_cwd(
    fake_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nested = fake_project / "a" / "b"
    nested.mkdir(parents=True)
    monkeypatch.chdir(nested)
    assert find_project_root() == fake_project.resolve()
    cfg = load_config()
    assert cfg.paths.logs == (fake_project / "logs").resolve()


def test_model_validate_without_context_uses_discovered_root(
    fake_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(fake_project)
    cfg = AppConfig.model_validate(_raw())
    assert cfg.paths.data == (fake_project / "data").resolve()


def test_find_project_root_ignores_other_projects(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "other"\n', encoding="utf-8")
    inner = tmp_path / "inner"
    inner.mkdir()
    (inner / "pyproject.toml").write_text("not = [valid toml", encoding="utf-8")
    assert find_project_root(inner) == inner.resolve()


# --------------------------------------------------------------------- config path order


def test_explicit_path_beats_env(fake_project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(CONFIG_ENV_VAR, str(fake_project / "from-env.yaml"))
    explicit = fake_project / "explicit.yaml"
    assert resolve_config_path(explicit, root=fake_project) == explicit


def test_env_beats_default(fake_project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _raw()
    raw["project"] = "from-env"
    env_file = _write(fake_project / "env.yaml", raw)
    monkeypatch.setenv(CONFIG_ENV_VAR, str(env_file))
    assert load_config(root=fake_project).project == "from-env"


def test_blank_env_falls_back_to_default(
    fake_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(CONFIG_ENV_VAR, "   ")
    expected = fake_project / "configs" / "base.yaml"
    assert resolve_config_path(root=fake_project) == expected


# --------------------------------------------------------------------- validation


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda r: r.update(surprise=1), "Extra inputs are not permitted"),
        (lambda r: r["privacy"].update(send_to_cloud=True), "Extra inputs are not permitted"),
        (lambda r: r.update(languages=[]), "at least 1 item"),
        (lambda r: r.update(languages=["en", "en"]), "duplicate language codes: en"),
        (lambda r: r.update(languages=["english"]), "not a lowercase ISO 639-1"),
        (lambda r: r.update(languages=["EN"]), "not a lowercase ISO 639-1"),
        (lambda r: r.update(languages=["xx"]), "not a lowercase ISO 639-1"),
        (lambda r: r.update(project=""), "at least 1 character"),
        (lambda r: r["logging"].update(level="LOUD"), "Input should be 'DEBUG'"),
        (lambda r: r["logging"].update(redact_pii="yes"), "valid boolean"),
        (lambda r: r["privacy"].update(allow_remote_inference=1), "valid boolean"),
        (lambda r: r.pop("privacy"), "Field required"),
    ],
)
def test_invalid_configs_are_rejected(fake_project: Path, mutate: Any, message: str) -> None:
    raw = _raw()
    mutate(raw)
    with pytest.raises(ConfigError, match=message):
        load_config(_write(fake_project / "bad.yaml", raw), root=fake_project)


def test_config_is_frozen(fake_project: Path) -> None:
    cfg = load_config(root=fake_project)
    with pytest.raises(ValidationError, match="frozen"):
        cfg.project = "changed"  # type: ignore[misc]
    with pytest.raises(ValidationError, match="frozen"):
        cfg.privacy.allow_remote_inference = True  # type: ignore[misc]
    assert isinstance(cfg.languages, tuple)


# --------------------------------------------------------------------- file errors


def test_missing_file(fake_project: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read config file"):
        load_config(fake_project / "nope.yaml", root=fake_project)


def test_invalid_yaml(fake_project: Path) -> None:
    bad = fake_project / "bad.yaml"
    bad.write_text("project: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_config(bad, root=fake_project)


@pytest.mark.parametrize("content", ["", "- a\n- b\n", "just a string\n"])
def test_top_level_must_be_mapping(fake_project: Path, content: str) -> None:
    bad = fake_project / "bad.yaml"
    bad.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError, match="YAML mapping"):
        load_config(bad, root=fake_project)
