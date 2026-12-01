"""Fixtures for the photo tests: one printset per session, rasterised sheets, and a helper
that writes photos into a raw folder and runs ingest on it."""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from noticewise.data.config import DataConfig
from noticewise.data.photos.config import PhotosConfig, load_photos_config
from noticewise.data.photos.ingest import IngestResult, ingest_photos
from noticewise.data.photos.printset import PRINT_GT_FILE, PrintsetResult, build_printset
from noticewise.data.photos.schema import PrintNotice
from noticewise.data.photos.simulate import render_sheet
from tests.conftest import REPO_ROOT

PRINTSET_N = 6  # one notice per layout: 11 sheets, page 2s included
SHEET_DPI = 300

Ingest = Callable[[dict[str, list[tuple[str, np.ndarray | bytes]]]], IngestResult]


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


def write_photo(path: Path, content: np.ndarray | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        Image.fromarray(content).save(path, "JPEG", quality=95)


@pytest.fixture
def run_ingest(photos_cfg: PhotosConfig, printset: PrintsetResult, tmp_path: Path) -> Ingest:
    """Write ``{condition: [(filename, image or bytes)]}`` to a raw folder and ingest it."""

    def run(
        photos: dict[str, list[tuple[str, np.ndarray | bytes]]], *, ocr: bool = False
    ) -> IngestResult:
        raw = tmp_path / "raw"
        for condition, items in photos.items():
            for name, content in items:
                write_photo(raw / condition / name, content)
        return ingest_photos(
            photos_cfg, raw=raw, out=tmp_path / "curated", printsets=[printset.out], ocr=ocr
        )

    return run
