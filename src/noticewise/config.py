"""Typed, validated run configuration loaded from YAML.

Resolution order for the config file:

1. an explicit path passed by the caller (e.g. ``--config``),
2. the ``NOTICEWISE_CONFIG`` environment variable,
3. ``configs/base.yaml`` under the project root.

Every model is frozen and forbids unknown keys, so a typo in a YAML file is an error
instead of a silently ignored setting. Relative entries under ``paths`` are resolved
against the project root, not the current working directory.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    ValidationInfo,
    field_validator,
)

CONFIG_ENV_VAR = "NOTICEWISE_CONFIG"
DEFAULT_CONFIG_RELPATH = Path("configs") / "base.yaml"
PROJECT_NAME = "noticewise"
ROOT_CONTEXT_KEY = "project_root"

# ISO 639-1 two-letter language codes (the full registered set).
# fmt: off
ISO_639_1_CODES: frozenset[str] = frozenset({
    "aa", "ab", "ae", "af", "ak", "am", "an", "ar", "as", "av", "ay", "az", "ba", "be", "bg", "bi",
    "bm", "bn", "bo", "br", "bs", "ca", "ce", "ch", "co", "cr", "cs", "cu", "cv", "cy", "da", "de",
    "dv", "dz", "ee", "el", "en", "eo", "es", "et", "eu", "fa", "ff", "fi", "fj", "fo", "fr", "fy",
    "ga", "gd", "gl", "gn", "gu", "gv", "ha", "he", "hi", "ho", "hr", "ht", "hu", "hy", "hz", "ia",
    "id", "ie", "ig", "ii", "ik", "io", "is", "it", "iu", "ja", "jv", "ka", "kg", "ki", "kj", "kk",
    "kl", "km", "kn", "ko", "kr", "ks", "ku", "kv", "kw", "ky", "la", "lb", "lg", "li", "ln", "lo",
    "lt", "lu", "lv", "mg", "mh", "mi", "mk", "ml", "mn", "mr", "ms", "mt", "my", "na", "nb", "nd",
    "ne", "ng", "nl", "nn", "no", "nr", "nv", "ny", "oc", "oj", "om", "or", "os", "pa", "pi", "pl",
    "ps", "pt", "qu", "rm", "rn", "ro", "ru", "rw", "sa", "sc", "sd", "se", "sg", "si", "sk", "sl",
    "sm", "sn", "so", "sq", "sr", "ss", "st", "su", "sv", "sw", "ta", "te", "tg", "th", "ti", "tk",
    "tl", "tn", "to", "tr", "ts", "tt", "tw", "ty", "ug", "uk", "ur", "uz", "ve", "vi", "vo", "wa",
    "wo", "xh", "yi", "yo", "za", "zh", "zu",
})
# fmt: on


class ConfigError(Exception):
    """The configuration file is missing, unreadable or invalid."""


def _check_iso639_1(code: str) -> str:
    if code not in ISO_639_1_CODES:
        raise ValueError(f"{code!r} is not a lowercase ISO 639-1 language code (e.g. 'en', 'es')")
    return code


LanguageCode = Annotated[str, AfterValidator(_check_iso639_1)]


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def resolve_against_root(value: Path, info: ValidationInfo) -> Path:
    """Field-validator helper: make ``value`` absolute against the project root.

    The root comes from the validation context (``ROOT_CONTEXT_KEY``) when the loader
    supplies it, otherwise from :func:`find_project_root`.
    """
    value = value.expanduser()
    if value.is_absolute():
        return value
    context = info.context if isinstance(info.context, dict) else {}
    root = context.get(ROOT_CONTEXT_KEY)
    base = Path(root) if root is not None else find_project_root()
    return (base / value).resolve()


class PathsSettings(_Section):
    """Where data, model weights and logs live. Relative paths are taken from the project root."""

    data: Path
    models: Path
    logs: Path

    @field_validator("data", "models", "logs", mode="after")
    @classmethod
    def _resolve_against_root(cls, value: Path, info: ValidationInfo) -> Path:
        return resolve_against_root(value, info)


class LoggingSettings(_Section):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
    redact_pii: StrictBool


class PrivacySettings(_Section):
    retain_raw_inputs: StrictBool
    allow_remote_inference: StrictBool


class AppConfig(_Section):
    """Top-level configuration (``configs/base.yaml``)."""

    project: str = Field(min_length=1)
    languages: tuple[LanguageCode, ...] = Field(min_length=1)
    paths: PathsSettings
    logging: LoggingSettings
    privacy: PrivacySettings

    @field_validator("languages", mode="after")
    @classmethod
    def _languages_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        duplicates = sorted({code for code in value if value.count(code) > 1})
        if duplicates:
            raise ValueError(f"duplicate language codes: {', '.join(duplicates)}")
        return value


def _is_project_root(directory: Path) -> bool:
    pyproject = directory / "pyproject.toml"
    if not pyproject.is_file():
        return False
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return False
    project = data.get("project")
    return isinstance(project, dict) and project.get("name") == PROJECT_NAME


def find_project_root(start: Path | None = None) -> Path:
    """Walk up from ``start`` (default: cwd) to the directory holding noticewise's pyproject.toml.

    Falls back to ``start`` itself when no such directory exists.
    """
    origin = (start if start is not None else Path.cwd()).resolve()
    for directory in (origin, *origin.parents):
        if _is_project_root(directory):
            return directory
    return origin


def resolve_config_path(explicit: Path | None = None, *, root: Path | None = None) -> Path:
    """Pick the config file: explicit argument, then $NOTICEWISE_CONFIG, then configs/base.yaml."""
    if explicit is not None:
        return explicit
    from_env = os.environ.get(CONFIG_ENV_VAR, "").strip()
    if from_env:
        return Path(from_env)
    base = root if root is not None else find_project_root()
    return base / DEFAULT_CONFIG_RELPATH


def read_yaml_mapping(path: Path) -> dict[str, Any]:
    """Read a YAML file whose top level must be a mapping.

    Raises:
        ConfigError: if the file cannot be read, is not valid YAML, or is not a mapping.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read config file {path}: {exc.strerror}") from exc
    try:
        raw: Any = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path} is not valid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must contain a YAML mapping at the top level")
    return raw


def load_config(path: Path | None = None, *, root: Path | None = None) -> AppConfig:
    """Load, validate and return the configuration.

    Raises:
        ConfigError: if the file cannot be read, is not a YAML mapping, or fails validation.
    """
    project_root = root if root is not None else find_project_root()
    config_path = resolve_config_path(path, root=project_root)
    raw = read_yaml_mapping(config_path)
    try:
        return AppConfig.model_validate(raw, context={ROOT_CONTEXT_KEY: project_root})
    except ValidationError as exc:
        raise ConfigError(f"{config_path} is invalid:\n{exc}") from exc
