"""Session fixtures for the dataset and evaluation tests (a plugin, see tests/conftest.py):
one dataset built per session from the 6-notice test printset (one notice per layout) and a
few simulated photos of it.

With the repo split rules, the printset's notices land in: s0-000000 test (layout A),
s0-000001 val (B), s0-000002 and s0-000003 train (C, D), s0-000004 test_unseen_layout (E),
s0-000005 test (F).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from noticewise.config import ROOT_CONTEXT_KEY
from noticewise.data.dataset.build import BuildResult, build_dataset
from noticewise.data.dataset.config import DatasetConfig
from noticewise.data.photos.config import PhotosConfig
from noticewise.data.photos.ingest import IngestResult, ingest_photos
from noticewise.data.photos.load import save_clean_jpeg
from noticewise.data.photos.printset import PrintsetResult
from noticewise.data.photos.simulate import Distortion, photograph
from tests.conftest import REPO_ROOT
from tests.fixtures.data import SHEET_DPI

FLAT = Distortion(
    rotation_deg=3.0, perspective=0.05, blur_sigma=0.7, noise_std=2.0, jpeg_quality=92
)
CROPPED = Distortion(rotation_deg=2.0, perspective=0.03, crop=(0.0, 0.0, 0.33, 0.0))
# sheet -> (condition, distortion); sheets of the 6-notice printset
PHOTOS = {
    2: ("flat_daylight", FLAT),  # s0-000000 page 2 of 2 (test): a lone page 2
    4: ("flat_daylight", FLAT),  # s0-000002 page 1 (train): made a calibration photo
    5: ("flat_daylight", FLAT),  # s0-000002 page 2 (train)
    8: ("flat_daylight", FLAT),  # s0-000004 page 1 (test_unseen_layout)
    10: ("flat_daylight", FLAT),  # s0-000005 page 1 (test, layout F)
}
CROP_SHEET = 10


def dataset_config(
    out: Path,
    *,
    runs: list[Path] | None = None,
    printsets: list[Path] | None = None,
    curated: Path | None = None,
    audit: Path | None = None,
    statuses: tuple[str, ...] = ("accepted", "needs_review"),
    **overrides: Any,
) -> DatasetConfig:
    raw = yaml.safe_load((REPO_ROOT / "configs" / "dataset.yaml").read_text(encoding="utf-8"))
    raw["out_dir"] = str(out)
    raw["sources"] = {
        "synthetic_runs": [str(p) for p in runs or []],
        "printsets": [str(p) for p in printsets or []],
        "curated_photos": None if curated is None else str(curated),
        "audit": None if audit is None else str(audit),
        "photo_statuses": list(statuses),
    }
    for key, value in overrides.items():
        raw[key] = {**raw[key], **value}
    return DatasetConfig.model_validate(raw, context={ROOT_CONTEXT_KEY: REPO_ROOT})


def with_calibration(cfg: PhotosConfig, ids: tuple[str, ...]) -> PhotosConfig:
    return cfg.model_copy(
        update={"calibration": cfg.calibration.model_copy(update={"photo_ids": ids})}
    )


@pytest.fixture(scope="session")
def ds_ingest(
    photos_cfg: PhotosConfig,
    printset: PrintsetResult,
    sheet_image: Callable[[int], np.ndarray],
    tmp_path_factory: pytest.TempPathFactory,
) -> IngestResult:
    base = tmp_path_factory.mktemp("ds_photos")
    raw = base / "raw"
    shots = [(c, s, d) for s, (c, d) in PHOTOS.items()] + [("partial_crop", CROP_SHEET, CROPPED)]
    for condition, sheet, distortion in shots:
        folder = raw / condition
        folder.mkdir(parents=True, exist_ok=True)
        photo = photograph(sheet_image(sheet), SHEET_DPI, distortion, seed=500 + sheet)
        save_clean_jpeg(photo.image, folder / f"sheet{sheet:02d}.jpg", 92)
    return ingest_photos(
        photos_cfg, raw=raw, out=base / "curated", printsets=[printset.out], ocr=False
    )


def photo_id_of(ingest: IngestResult, sheet: int, condition: str = "flat_daylight") -> str:
    return next(
        r.photo_id for r in ingest.records if r.source_file == f"{condition}/sheet{sheet:02d}.jpg"
    )


@pytest.fixture(scope="session")
def ds_photos_cfg(photos_cfg: PhotosConfig, ds_ingest: IngestResult) -> PhotosConfig:
    return with_calibration(photos_cfg, (photo_id_of(ds_ingest, 4),))


@dataclass
class Built:
    cfg: DatasetConfig
    photos_cfg: PhotosConfig
    result: BuildResult

    @property
    def out(self) -> Path:
        return self.result.out


@pytest.fixture(scope="session")
def built(
    printset: PrintsetResult,
    ds_ingest: IngestResult,
    ds_photos_cfg: PhotosConfig,
    tmp_path_factory: pytest.TempPathFactory,
) -> Built:
    out = tmp_path_factory.mktemp("dataset") / "ds"
    cfg = dataset_config(out, printsets=[printset.out], curated=ds_ingest.out)
    return Built(cfg, ds_photos_cfg, build_dataset(cfg, ds_photos_cfg, root=REPO_ROOT))
