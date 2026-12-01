"""configs/data.yaml and layout.yaml validation."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from noticewise.config import ConfigError
from noticewise.data.config import (
    DataConfig,
    discover_layouts,
    hash_tree,
    load_data_config,
    load_layout_config,
)
from tests.conftest import REPO_ROOT

DATA_YAML = REPO_ROOT / "configs" / "data.yaml"
CRR = "coverage_renewal_request"


def _raw() -> dict[str, Any]:
    data = yaml.safe_load(DATA_YAML.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_repo_data_config_is_valid(data_cfg: DataConfig) -> None:
    assert list(data_cfg.notice_types) == [CRR]
    assert data_cfg.templates_dir == REPO_ROOT / "data" / "templates"
    assert data_cfg.render.cross_machine_box_tolerance_pt == 0.5
    assert len(data_cfg.sha256()) == 64


def test_config_hash_is_stable_and_sensitive(data_cfg: DataConfig) -> None:
    assert load_data_config(root=REPO_ROOT).sha256() == data_cfg.sha256()
    changed = data_cfg.model_copy(
        update={"render": data_cfg.render.model_copy(update={"dpi": 300})}
    )
    assert changed.sha256() != data_cfg.sha256()


def _type(path: str) -> str:
    return f"notice_types.{CRR}.{path}"


def _set(path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def mutate(d: dict[str, Any]) -> None:
        *parents, last = path.split(".")
        node: Any = d
        for part in parents:
            node = node[part]
        node[last] = value

    return mutate


def _rename_type(name: str) -> Callable[[dict[str, Any]], None]:
    def mutate(d: dict[str, Any]) -> None:
        d["notice_types"] = {name: d["notice_types"][CRR]}

    return mutate


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (_set("surprise", 1), "Extra inputs are not permitted"),
        (_set(_type("hearing_request_days"), 30), "could coincide"),
        (_set(_type("response_deadline_days"), {"min": 0, "max": 5}), "at least 1"),
        (_set(_type("response_deadline_days"), {"min": 9, "max": 5}), "must not exceed"),
        (
            _set(_type("printed_date_days_before_notice"), {"min": -1, "max": 2}),
            "cannot be negative",
        ),
        (_set(_type("coverage_end_months_after_deadline"), {"min": 0, "max": 1}), "at least 1"),
        (_set(_type("requested_documents.count"), {"min": 1, "max": 99}), "exceeds the number"),
        (_set(_type("requested_documents.count"), {"min": 0, "max": 1}), "at least one document"),
        (_set(_type("requested_documents.kinds"), {"proof_of_income": []}), "at least one wording"),
        (_set(_type("languages"), ["english"]), "ISO 639-1"),
        (_set(_type("required_fields"), ["deadline"]), "Input should be"),
        (_set("jurisdiction.zip_range", {"min": 100, "max": 600}), "unassigned range"),
        (_set("jurisdiction.area_codes", [123]), "area codes must be 200-999"),
        (_set("jurisdiction.state_code", "Westmark"), "should match pattern"),
        (_set("dates.notice_date_min", "2028-01-01"), "must not be after"),
        (_set("render.dpi", 20), "greater than or equal to 72"),
        (_rename_type("Bad-Type"), "lowercase slugs"),
        (
            _set(
                _type("amounts"),
                [
                    {
                        "role": "monthly_rent",
                        "label": "x",
                        "range": {"min": 1, "max": 2, "whole_dollars": True},
                    }
                ],
            ),
            "Input should be",
        ),
        (
            _set(
                _type("amounts"),
                [
                    {
                        "role": "monthly_premium",
                        "label": "x",
                        "range": {"min": 5, "max": 2, "whole_dollars": True},
                    }
                ],
            ),
            "must not exceed",
        ),
    ],
)
def test_invalid_data_configs(
    tmp_path: Path, mutate: Callable[[dict[str, Any]], None], message: str
) -> None:
    raw = copy.deepcopy(_raw())
    mutate(raw)
    bad = tmp_path / "data.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ConfigError, match=message):
        load_data_config(bad, root=REPO_ROOT)


def test_every_starter_layout_config_is_valid(data_cfg: DataConfig) -> None:
    layouts = discover_layouts(data_cfg.templates_dir, CRR)
    assert len(layouts) >= 5
    for layout_id in layouts:
        cfg = load_layout_config(data_cfg.templates_dir / CRR / layout_id)
        assert cfg.pages >= 1


def test_invalid_layout_config(tmp_path: Path) -> None:
    (tmp_path / "layout.yaml").write_text(
        "description: x\npages: 1\ndate_format: iso\nphone_format: dash\nssn_display: none\n"
        "inspired_by: A\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="date_format"):
        load_layout_config(tmp_path)


def test_discover_layouts_errors(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="no template folder"):
        discover_layouts(tmp_path, CRR)
    (tmp_path / CRR / "not_a_layout").mkdir(parents=True)
    with pytest.raises(ConfigError, match="no layouts"):
        discover_layouts(tmp_path, CRR)


def test_hash_tree_tracks_content_and_names(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.txt").write_text("one", encoding="utf-8")
    first = hash_tree(tmp_path / "a")
    assert hash_tree(tmp_path / "a") == first
    (tmp_path / "a" / "x.txt").write_text("two", encoding="utf-8")
    assert hash_tree(tmp_path / "a") != first
