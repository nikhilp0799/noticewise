"""A content-addressed JSON cache for model outputs and OCR results.

A key is the sha256 of the canonical JSON of everything that can change the output (for a
model call: pipeline, model repo and revision, runtime versions, prompt and schema hashes,
image hash and settings). A record lives at ``<dir>/<key[:2]>/<key>.json`` and is written
atomically, so an interrupted run never leaves a half-written record.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from noticewise.vision.pipeline import canonical_sha256


class JsonCache:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key(parts: dict[str, Any]) -> str:
        return canonical_sha256(parts)

    def path(self, key: str) -> Path:
        return self.directory / key[:2] / f"{key}.json"

    def get(self, key: str) -> dict[str, Any] | None:
        path = self.path(key)
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):  # pragma: no cover - only this class writes records
            return None
        return data

    def put(self, key: str, record: dict[str, Any]) -> None:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".tmp{os.getpid()}")
        tmp.write_text(json.dumps(record, sort_keys=True, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def get_or_compute(
        self, parts: dict[str, Any], compute: Callable[[], dict[str, Any]]
    ) -> tuple[str, dict[str, Any], bool]:
        """(key, record, hit). ``compute`` runs only on a miss."""
        key = self.key(parts)
        found = self.get(key)
        if found is not None:
            self.hits += 1
            return key, found, True
        self.misses += 1
        record = compute()
        self.put(key, record)
        return key, record, False
