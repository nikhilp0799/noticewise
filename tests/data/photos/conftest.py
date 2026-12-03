"""Fixtures for the photo tests: one printset per session, rasterised sheets, and a helper
that writes photos into a raw folder and runs ingest on it."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from noticewise.data.photos.config import PhotosConfig
from noticewise.data.photos.ingest import IngestResult, ingest_photos
from noticewise.data.photos.printset import PrintsetResult
from tests.data.conftest import PRINTSET_N, SHEET_DPI

__all__ = ["PRINTSET_N", "SHEET_DPI", "Ingest", "write_photo"]

Ingest = Callable[[dict[str, list[tuple[str, np.ndarray | bytes]]]], IngestResult]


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
