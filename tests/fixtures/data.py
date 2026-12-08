"""Session fixtures for the data-generation tests, registered as a plugin in tests/conftest.py
so every test package shares one build.

Rendering is the slow part (~0.2 s per notice), so one small run is generated per test
session and shared by every test that only reads it.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from pathlib import Path

import numpy as np
import pytest

from noticewise.data.config import DataConfig, load_data_config
from noticewise.data.generate import GROUND_TRUTH_FILE, RunResult, generate_run
from noticewise.data.photos.config import PhotosConfig, load_photos_config
from noticewise.data.photos.printset import PRINT_GT_FILE, PrintsetResult, build_printset
from noticewise.data.photos.schema import PrintNotice
from noticewise.data.photos.simulate import render_sheet
from noticewise.data.schema import Notice
from tests.conftest import REPO_ROOT

# Two notices per layout with the six layouts.
SESSION_RUN_N = 12
SESSION_RUN_SEED = 7
PRINTSET_N = 6  # one notice per layout: 11 sheets, page 2s included
SHEET_DPI = 300


@pytest.fixture(scope="session")
def data_cfg() -> DataConfig:
    return load_data_config(root=REPO_ROOT)


@pytest.fixture(scope="session")
def session_run(data_cfg: DataConfig, tmp_path_factory: pytest.TempPathFactory) -> RunResult:
    out = tmp_path_factory.mktemp("session_run") / "run"
    return generate_run(data_cfg, n=SESSION_RUN_N, seed=SESSION_RUN_SEED, out=out)


@pytest.fixture(scope="session")
def session_notices(session_run: RunResult) -> list[Notice]:
    lines = (session_run.out / GROUND_TRUTH_FILE).read_text(encoding="utf-8").splitlines()
    return [Notice.model_validate_json(line) for line in lines]


def read_lines(run_dir: Path) -> list[str]:
    return (run_dir / GROUND_TRUTH_FILE).read_text(encoding="utf-8").splitlines()


@pytest.fixture(scope="session")
def photos_cfg() -> PhotosConfig:
    return load_photos_config(root=REPO_ROOT)


@pytest.fixture(scope="session")
def printset(
    data_cfg: DataConfig, photos_cfg: PhotosConfig, tmp_path_factory: pytest.TempPathFactory
) -> PrintsetResult:
    out = tmp_path_factory.mktemp("printset") / "set"
    return build_printset(data_cfg, photos_cfg, n=PRINTSET_N, seed=0, out=out)


@pytest.fixture(scope="session")
def print_records(printset: PrintsetResult) -> list[PrintNotice]:
    lines = (printset.out / PRINT_GT_FILE).read_text(encoding="utf-8").splitlines()
    return [PrintNotice.model_validate_json(line) for line in lines]


@pytest.fixture(scope="session")
def sheet_image(printset: PrintsetResult) -> Callable[[int], np.ndarray]:
    @cache
    def render(sheet: int) -> np.ndarray:
        return render_sheet(printset.out / "printset.pdf", sheet, SHEET_DPI)

    return render
