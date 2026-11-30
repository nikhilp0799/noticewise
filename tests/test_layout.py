"""The package layout matches the README's repository layout."""

from __future__ import annotations

import importlib

import pytest

from tests.conftest import REPO_ROOT

SUBPACKAGES = [
    "data",
    "vision",
    "speech",
    "retrieval",
    "agents",
    "tools",
    "verify",
    "evals",
    "serving",
    "training",
    "api",
    "workers",
    "observability",
]


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_exists_and_names_its_step(name: str) -> None:
    module = importlib.import_module(f"noticewise.{name}")
    assert module.__doc__ is not None
    assert "Step " in module.__doc__
    assert len(module.__doc__.strip().splitlines()) == 1


@pytest.mark.parametrize("folder", ["templates", "synthetic", "photos", "audio", "rules"])
def test_data_skeleton_is_kept(folder: str) -> None:
    assert (REPO_ROOT / "data" / folder / ".gitkeep").is_file()


def test_package_is_typed() -> None:
    assert (REPO_ROOT / "src" / "noticewise" / "py.typed").is_file()
