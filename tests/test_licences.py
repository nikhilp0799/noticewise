"""No GPL dependency (Step 4, decision 2): every locked package has a reviewed licence, and
no GPL-family licence enters the lock without a recorded exception."""

from __future__ import annotations

import importlib.metadata
import re
import tomllib
from typing import Any

import pytest
import yaml

from tests.conftest import REPO_ROOT

_GPL = re.compile(r"\bA?GPL|GNU (AFFERO )?(GENERAL PUBLIC|GPL)|GPLV\d", re.IGNORECASE)
_LESSER = re.compile(r"LGPL|LESSER|LIBRARY GENERAL", re.IGNORECASE)
_COMMERCIAL = re.compile(r"COMMERCIAL", re.IGNORECASE)


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def is_gpl(licence: str) -> bool:
    """True when every free alternative of the licence is GPL or AGPL (LGPL is not)."""
    alternatives = re.split(r"\s+OR\s+|\s+or\s+|/", licence)
    free = [a for a in alternatives if not _COMMERCIAL.search(a)]
    return bool(free) and all(_GPL.search(a) and not _LESSER.search(a) for a in free)


def inventory() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(
        (REPO_ROOT / "configs" / "licences.yaml").read_text(encoding="utf-8")
    )
    return data


def locked() -> set[str]:
    lock = tomllib.loads((REPO_ROOT / "uv.lock").read_text(encoding="utf-8"))
    return {normalize(p["name"]) for p in lock["package"]} - {"noticewise"}


@pytest.mark.parametrize(
    ("licence", "gpl"),
    [
        ("MIT", False),
        ("GPL-3.0-or-later", True),
        ("GNU General Public License v2 (GPLv2)", True),
        ("AGPL-3.0-only OR LicenseRef-Artifex-Commercial", True),
        ("Apache-2.0 OR GPL-2.0-or-later", False),
        ("GPL-2.0-or-later OR LGPL-2.1-or-later OR MPL-1.1", False),
        ("LGPL-2.1-or-later", False),
        ("GNU Library or Lesser General Public License (LGPL)", False),
    ],
)
def test_gpl_detection(licence: str, gpl: bool) -> None:
    assert is_gpl(licence) is gpl


def test_every_locked_package_has_a_reviewed_licence() -> None:
    known = {normalize(k) for k in inventory()["packages"]}
    missing = sorted(locked() - known)
    assert not missing, (
        f"new packages in uv.lock: add their licences to configs/licences.yaml: {missing}"
    )


def test_no_gpl_package_without_a_recorded_exception() -> None:
    inv = inventory()
    exceptions = {normalize(k) for k in inv["exceptions"]}
    gpl = {normalize(k) for k, lic in inv["packages"].items() if is_gpl(str(lic))}
    in_lock = gpl & locked()
    assert in_lock <= exceptions, f"GPL packages entered the lock: {sorted(in_lock - exceptions)}"
    assert exceptions <= in_lock | {normalize(k) for k in inv["packages"]}


def test_forbidden_packages_never_enter_the_lock() -> None:
    forbidden = {normalize(n) for n in inventory()["forbidden"]}
    assert not forbidden & locked()


def test_installed_metadata_agrees_with_the_inventory() -> None:
    """A package installed here may not declare a GPL licence the inventory hides."""
    packages = {normalize(k): str(v) for k, v in inventory()["packages"].items()}
    disagree = []
    for dist in importlib.metadata.distributions():
        name = normalize(dist.metadata["Name"])
        if name not in packages:
            continue
        meta = dist.metadata
        declared = " OR ".join(
            filter(
                None,
                [
                    meta.get("License-Expression") or "",
                    *(c for c in meta.get_all("Classifier") or [] if c.startswith("License ::")),
                ],
            )
        )
        if declared and is_gpl(declared) and not is_gpl(packages[name]):
            disagree.append(name)
    assert not disagree, f"installed metadata says GPL, the inventory does not: {disagree}"


def test_mlx_audio_is_apple_silicon_only_and_pinned() -> None:
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    models = project["optional-dependencies"]["models"]
    (audio,) = [r for r in models if r.startswith("mlx-audio")]
    assert audio.startswith("mlx-audio==0.6.10;")
    assert "sys_platform == 'darwin' and platform_machine == 'arm64'" in audio
