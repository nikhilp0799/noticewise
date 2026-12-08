"""Session fixtures for the Step 3 tests (a plugin, see tests/conftest.py).

``eval_ws`` is an evaluation workspace on the 6-notice test dataset: the repo's
configs/eval.yaml with every path moved into a temporary folder, the simulated set built,
and a fake model (``FakeGenerator``) behind every model key. No model is ever loaded.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml

from noticewise.config import ROOT_CONTEXT_KEY
from noticewise.data.dataset.build import read_splits
from noticewise.data.dataset.items import NoticeSource
from noticewise.data.dataset.schema import Item
from noticewise.data.schema import Notice
from noticewise.evals.config import EvalConfig, config_sha256
from noticewise.evals.run import (
    SIMULATED_ITEMS,
    GeneratorFactory,
    load_eval_set,
)
from noticewise.evals.simulated import build_simulated
from noticewise.vision.fake import FakeGenerator
from noticewise.vision.runtime import Generator, ModelSpec
from tests.conftest import REPO_ROOT
from tests.fixtures.dataset import Built


def eval_config_raw(base: Path, dataset: Path, curated: Path | None) -> dict[str, Any]:
    raw = yaml.safe_load((REPO_ROOT / "configs" / "eval.yaml").read_text(encoding="utf-8"))
    raw["paths"] = {
        "dataset": str(dataset),
        "simulated": str(base / "simulated"),
        "cache": str(base / "cache"),
        "runs": str(base / "runs"),
        "results": str(base / "results"),
        "tracking_uri": f"sqlite:///{base / 'mlflow.db'}",
        "curated_photos": None if curated is None else str(curated),
    }
    raw["latency"] = {"pages": 1, "cooldown_s": 0}
    raw.pop("frozen", None)
    return raw


def write_config(path: Path, raw: dict[str, Any]) -> Path:
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return path


def config_from(raw: dict[str, Any], text: str = "") -> EvalConfig:
    data = {**raw, "config_sha256": config_sha256(text or yaml.safe_dump(raw))}
    return EvalConfig.model_validate(data, context={ROOT_CONTEXT_KEY: REPO_ROOT})


@dataclass
class EvalWorkspace:
    base: Path
    raw: dict[str, Any]
    cfg: EvalConfig
    built: Built
    items: dict[str, Item]
    notices: dict[str, Notice]
    sources: dict[str, NoticeSource]

    def built_source(self, notice_id: str) -> NoticeSource:
        return self.sources[notice_id]

    def factory(self, *, corrupt: float = 0.2, seed: int = 0) -> GeneratorFactory:
        def make(spec: ModelSpec) -> Generator:
            return FakeGenerator(self.items, self.notices, seed=seed, corrupt=corrupt, spec=spec)

        return make


@pytest.fixture(scope="session")
def eval_ws(built: Built, tmp_path_factory: pytest.TempPathFactory) -> EvalWorkspace:
    base = tmp_path_factory.mktemp("eval_ws")
    raw = eval_config_raw(base, built.out, built.cfg.sources.curated_photos)
    cfg = config_from(raw)
    build_simulated(cfg, built.cfg, REPO_ROOT)
    items, sources = read_splits(built.out, REPO_ROOT)
    simulated = [
        Item.model_validate_json(x)
        for x in (cfg.paths.simulated / SIMULATED_ITEMS).read_text(encoding="utf-8").splitlines()
    ]
    by_id = {i.item_id: i for i in [*items, *simulated]}
    notices = {k: v.notice for k, v in sources.items()}
    assert load_eval_set(cfg, "val", REPO_ROOT).items
    return EvalWorkspace(base, raw, cfg, built, by_id, notices, sources)
