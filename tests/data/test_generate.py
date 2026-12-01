"""Run generation: determinism, output directory rules, manifest, and loud failures."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from noticewise.config import ConfigError
from noticewise.data.config import DataConfig
from noticewise.data.generate import (
    GROUND_TRUTH_FILE,
    MANIFEST_FILE,
    GenerationError,
    RunResult,
    default_run_id,
    generate_run,
)
from tests.data.conftest import SESSION_RUN_SEED, read_lines

CRR = "coverage_renewal_request"


def _files(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_same_seed_gives_byte_identical_output(data_cfg: DataConfig, tmp_path: Path) -> None:
    first = generate_run(data_cfg, n=5, seed=3, out=tmp_path / "a")
    second = generate_run(data_cfg, n=5, seed=3, out=tmp_path / "b")
    a, b = _files(first.out), _files(second.out)
    assert a.keys() == b.keys()
    assert a[GROUND_TRUTH_FILE] == b[GROUND_TRUTH_FILE]
    differing = sorted(name for name in a if a[name] != b[name])
    assert differing == []  # PDFs, PNGs and the manifest too


def test_different_seed_gives_different_output(data_cfg: DataConfig, tmp_path: Path) -> None:
    a = generate_run(data_cfg, n=2, seed=1, out=tmp_path / "a")
    b = generate_run(data_cfg, n=2, seed=2, out=tmp_path / "b")
    assert read_lines(a.out) != read_lines(b.out)


def test_first_notices_do_not_depend_on_n(
    data_cfg: DataConfig, session_run: RunResult, tmp_path: Path
) -> None:
    small = generate_run(data_cfg, n=3, seed=SESSION_RUN_SEED, out=tmp_path / "small")
    assert read_lines(small.out) == read_lines(session_run.out)[:3]


def test_manifest(data_cfg: DataConfig, session_run: RunResult) -> None:
    manifest = json.loads((session_run.out / MANIFEST_FILE).read_text(encoding="utf-8"))
    assert manifest == session_run.manifest
    assert manifest["seed"] == SESSION_RUN_SEED
    assert manifest["config_sha256"] == data_cfg.sha256()
    assert manifest["counts"]["notices"] == len(read_lines(session_run.out))
    assert sum(t["count"] for t in manifest["templates"].values()) == manifest["counts"]["notices"]
    assert set(manifest["libraries"]) >= {"python", "weasyprint", "pymupdf", "faker", "jinja2"}
    assert manifest["libraries"]["weasyprint"] == "70.0"
    assert manifest["tagline_translations"] == data_cfg.tagline_translations.model_dump(mode="json")
    assert manifest["tagline_translations"]["source"] == "machine-written"
    assert manifest["tagline_translations"]["reviewed_by_native_speakers"] is False
    assert len(manifest["fonts_sha256"]) == 9  # 4 families x 2 weights + CJK subset
    assert all(len(t["version"]) == 64 for t in manifest["templates"].values())


def test_refuses_non_empty_output_unless_overwriting_a_run(
    data_cfg: DataConfig, tmp_path: Path
) -> None:
    out = tmp_path / "run"
    generate_run(data_cfg, n=1, seed=0, out=out)
    with pytest.raises(GenerationError, match="not empty"):
        generate_run(data_cfg, n=1, seed=0, out=out)
    generate_run(data_cfg, n=1, seed=1, out=out, overwrite=True)
    assert len(read_lines(out)) == 1

    stranger = tmp_path / "stranger"
    stranger.mkdir()
    (stranger / "notes.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(GenerationError, match="does not look like a previous generator run"):
        generate_run(data_cfg, n=1, seed=0, out=stranger, overwrite=True)
    assert (stranger / "notes.txt").read_text(encoding="utf-8") == "mine"


def test_argument_errors(data_cfg: DataConfig, tmp_path: Path) -> None:
    with pytest.raises(GenerationError, match="at least 1"):
        generate_run(data_cfg, n=0, seed=0, out=tmp_path / "x")
    with pytest.raises(ConfigError, match="unknown notice type"):
        generate_run(data_cfg, n=1, seed=0, out=tmp_path / "y", notice_types=["eviction_notice"])


def test_default_run_id() -> None:
    assert default_run_id([CRR], 0, 200, "abcdef0123") == f"{CRR}-s0-n200-abcdef01"


def _templates_with(
    data_cfg: DataConfig, tmp_path: Path, layout: str, html: str, pages: int
) -> DataConfig:
    """A copy of the templates where ``layout`` is the only layout of the notice type."""
    root = tmp_path / "templates"
    shutil.copytree(data_cfg.templates_dir / "_shared", root / "_shared")
    shutil.copytree(data_cfg.templates_dir / "_fonts", root / "_fonts")
    layout_dir = root / CRR / layout
    layout_dir.mkdir(parents=True)
    (layout_dir / "layout.yaml").write_text(
        f"description: test\npages: {pages}\ndate_format: long\nphone_format: dash\n"
        "ssn_display: none\ninspired_by: test\n",
        encoding="utf-8",
    )
    (layout_dir / "notice.html.j2").write_text(html, encoding="utf-8")
    (layout_dir / "style.css").write_text("", encoding="utf-8")
    return data_cfg.model_copy(update={"templates_dir": root})


MINIMAL_BODY = """{% extends "_shared/base.html.j2" %}{% block content %}
<p>{{ f("recipient_name") }}</p>{% for k in address_lines %}<p>{{ f(k) }}</p>{% endfor %}
<p>{{ f("notice_date") }} {{ f("case_number") }} {{ f("office_name") }} {{ f("office_phone") }}</p>
{% for k in requested_documents %}<p>{{ f(k) }}</p>{% endfor %}
DEADLINE {{ page_label(1) }}{% endblock %}"""


def test_layout_missing_a_required_field_fails(data_cfg: DataConfig, tmp_path: Path) -> None:
    cfg = _templates_with(
        data_cfg, tmp_path, "no_deadline", MINIMAL_BODY.replace("DEADLINE", ""), 1
    )
    with pytest.raises(
        GenerationError, match=r"required fields not printed: \['response_deadline'\]"
    ):
        generate_run(cfg, n=1, seed=0, out=tmp_path / "out")


def test_minimal_layout_with_all_required_fields_works(
    data_cfg: DataConfig, tmp_path: Path
) -> None:
    body = MINIMAL_BODY.replace("DEADLINE", '{{ f("response_deadline") }}')
    cfg = _templates_with(data_cfg, tmp_path, "minimal", body, 1)
    result = generate_run(cfg, n=2, seed=0, out=tmp_path / "out")
    assert result.notices == 2


def test_page_count_mismatch_fails(data_cfg: DataConfig, tmp_path: Path) -> None:
    body = MINIMAL_BODY.replace("DEADLINE", '{{ f("response_deadline") }} {{ page_label(2) }}')
    cfg = _templates_with(data_cfg, tmp_path, "says_two_pages", body, 2)
    with pytest.raises(GenerationError, match=r"rendered 1 page\(s\), layout declares 2"):
        generate_run(cfg, n=1, seed=0, out=tmp_path / "out")
