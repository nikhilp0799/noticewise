"""Fixtures for the data-generation tests.

Rendering is the slow part (~0.2 s per notice), so one small run is generated per test
session and shared by every test that only reads it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from noticewise.data.config import DataConfig, load_data_config
from noticewise.data.generate import GROUND_TRUTH_FILE, RunResult, generate_run
from noticewise.data.schema import Notice
from tests.conftest import REPO_ROOT

# Two notices per layout with the five starter layouts.
SESSION_RUN_N = 10
SESSION_RUN_SEED = 7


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
