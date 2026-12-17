"""No GPL dependency (Step 4, decision 2): every locked package has a reviewed licence, no
GPL-family licence enters the lock without a recorded exception, and the one AGPL package
(PyMuPDF, data tooling only) is never imported by a product package."""

from __future__ import annotations

import ast
import importlib.metadata
import re
import subprocess
import sys
import tomllib
from pathlib import Path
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


# Every lock of the project: the main environment and the Voxtral worker's own (Step 4).
LOCKS = (REPO_ROOT / "uv.lock", REPO_ROOT / "envs" / "voxtral" / "uv.lock")
OWN_PROJECTS = frozenset({"noticewise", "noticewise-voxtral-worker"})


def lock_versions(path: Path) -> dict[str, str]:
    lock = tomllib.loads(path.read_text(encoding="utf-8"))
    return {normalize(p["name"]): str(p.get("version")) for p in lock["package"]}


def locked() -> set[str]:
    names: set[str] = set()
    for path in LOCKS:
        names |= set(lock_versions(path))
    return names - OWN_PROJECTS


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
        f"new packages in a lock: add their licences to configs/licences.yaml: {missing}"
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


def test_the_voxtral_worker_environment_is_pinned_and_apart() -> None:
    """Its own Python 3.13 environment; the main lock's numpy is untouched by it."""
    project = tomllib.loads(
        (REPO_ROOT / "envs" / "voxtral" / "pyproject.toml").read_text(encoding="utf-8")
    )["project"]
    assert project["requires-python"] == "==3.13.*"
    assert all("==" in d for d in project["dependencies"])  # every direct dependency pinned
    main, worker = (lock_versions(p) for p in LOCKS)
    assert worker["mlx-audio"] == main["mlx-audio"] == "0.6.10"
    assert "mistral-common" in worker
    assert "mistral-common" not in main
    main_project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "mistral" not in str(main_project["project"]).lower()


def test_mlx_audio_is_apple_silicon_only_and_pinned() -> None:
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    models = project["optional-dependencies"]["models"]
    (audio,) = [r for r in models if r.startswith("mlx-audio")]
    assert audio.startswith("mlx-audio==0.6.10;")
    assert "sys_platform == 'darwin' and platform_machine == 'arm64'" in audio


# ------------------------------------------------------------------------- AGPL boundary
#
# PyMuPDF (AGPL-3.0) stays a reviewed exception for data tooling only (2026-12-14). No
# product package may import it, directly or through another noticewise module. The speech
# package's data and evaluation tooling is not product code: like noticewise.data and
# noticewise.evals, it builds and scores datasets from the 2C notices, and reaches PyMuPDF
# through the 2C question code. Product modules may not import that tooling either: the
# closure below follows every import into it.

# ------------------------------------------------------------------------- model weights


def test_synthetic_voice_weights_are_recorded_and_contained() -> None:
    """The voices model's weights licence is checked by hand (its tag can be wrong), and
    non-commercial weights may only make evaluation data, never serve the product."""
    from noticewise.speech.config import load_speech_config

    weights = inventory()["model_weights"]
    cfg = load_speech_config(root=REPO_ROOT)
    voices = [k for k, m in cfg.models.items() if m.role == "synth_voices"]
    assert voices
    for key in voices:
        entry, model = weights[key], cfg.model(key)
        assert (entry["repo"], entry["licence"]) == (model.repo, model.licence)
        assert {"upstream", "checked", "evidence", "use"} <= set(entry)
    non_commercial = {k for k, m in cfg.models.items() if re.search(r"\bNC\b", m.licence)}
    assert non_commercial <= set(voices), (
        f"non-commercial weights outside synth_voices: {non_commercial}"
    )
    assert cfg.model("omnivoice").licence == "CC-BY-NC"


PRODUCT_PACKAGES = ("api", "workers", "agents", "tools", "speech", "serving")
TOOLING = {
    "noticewise.speech.data": "builds the speech datasets from the 2C notices",
    "noticewise.speech.evals": "scores the speech designs against 2C ground truth",
}
AGPL_MODULES = frozenset({"pymupdf", "fitz", "pymupdf4llm", "pymupdf_layout"})
SRC = REPO_ROOT / "src"


def module_files() -> dict[str, Path]:
    out = {}
    for path in (SRC / "noticewise").rglob("*.py"):
        parts = path.relative_to(SRC).with_suffix("").parts
        name = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        out[name] = path
    return out


def imports_of(name: str, path: Path) -> set[str]:
    """Every module an import statement in the file names, at any depth (imports inside
    functions count: they run when the function does)."""
    package = name if path.name == "__init__.py" else name.rpartition(".")[0]
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parent = package.split(".")[: len(package.split(".")) - (node.level - 1)]
                base = ".".join([*parent, *([node.module] if node.module else [])])
            out.add(base)
            out |= {f"{base}.{a.name}" for a in node.names}
    return out


def is_product(name: str) -> bool:
    inside = any(
        name == f"noticewise.{p}" or name.startswith(f"noticewise.{p}.") for p in PRODUCT_PACKAGES
    )
    tooling = any(name == t or name.startswith(f"{t}.") for t in TOOLING)
    return inside and not tooling


def agpl_chain(start: str, graph: dict[str, set[str]]) -> list[str] | None:
    """The import chain from ``start`` to an AGPL module, or None."""
    parent: dict[str, str | None] = {start: None}
    queue = [start]
    while queue:
        current = queue.pop(0)
        for imported in sorted(graph.get(current, ())):
            if imported.split(".")[0] in AGPL_MODULES:
                chain = [imported, current]
                while (up := parent[chain[-1]]) is not None:
                    chain.append(up)
                return list(reversed(chain))
            if imported in graph and imported not in parent:
                parent[imported] = current
                queue.append(imported)
    return None


def import_graph() -> dict[str, set[str]]:
    return {name: imports_of(name, path) for name, path in module_files().items()}


def test_no_product_package_imports_pymupdf() -> None:
    graph = import_graph()
    product = sorted(m for m in graph if is_product(m))
    assert {m.split(".")[1] for m in product} == set(PRODUCT_PACKAGES)
    chains = {m: agpl_chain(m, graph) for m in product}
    bad = {m: " -> ".join(c) for m, c in chains.items() if c is not None}
    assert not bad, f"product modules reach PyMuPDF (AGPL): {bad}"


def test_the_boundary_check_finds_a_chain() -> None:
    """The check is live: the data tooling does reach PyMuPDF, through noticewise modules."""
    graph = import_graph()
    chain = agpl_chain("noticewise.speech.data.truth", graph)
    assert chain is not None
    assert chain[0] == "noticewise.speech.data.truth"
    assert chain[-1].split(".")[0] in AGPL_MODULES
    assert len(chain) > 2  # found through other noticewise modules, not a direct import
    fake = {"noticewise.speech.x": {"noticewise.speech.y"}, "noticewise.speech.y": {"fitz"}}
    assert agpl_chain("noticewise.speech.x", fake) == [
        "noticewise.speech.x",
        "noticewise.speech.y",
        "fitz",
    ]
    assert is_product("noticewise.speech.cascade")
    assert not is_product("noticewise.speech.evals.run")
    assert not is_product("noticewise.data.pdfops")


def test_importing_the_product_packages_loads_no_pymupdf() -> None:
    """The same at run time, in a clean interpreter: every product module imported."""
    modules = sorted(m for m in module_files() if is_product(m))
    code = (
        "import importlib, sys\n"
        f"for m in {modules!r}:\n"
        "    importlib.import_module(m)\n"
        f"print(sorted(m for m in sys.modules if m.split('.')[0] in {sorted(AGPL_MODULES)!r}))\n"
    )
    out = subprocess.run(  # noqa: S603 - our own interpreter and module names
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=REPO_ROOT
    )
    assert out.stdout.strip() == "[]", out.stdout
