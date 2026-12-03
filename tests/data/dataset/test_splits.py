"""Splits: grouping by notice, the held-out layout, calibration photos, stability, leakage."""

from __future__ import annotations

import json
import shutil
from collections import defaultdict
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from noticewise.data.config import DataConfig
from noticewise.data.dataset.build import (
    ASSIGNMENTS_FILE,
    ITEMS_FILE,
    SPLITS_DIR,
    BuildError,
    build_dataset,
)
from noticewise.data.dataset.config import load_dataset_config
from noticewise.data.dataset.items import SourceError, load_notices
from noticewise.data.dataset.schema import Item
from noticewise.data.dataset.splits import (
    SplitError,
    assign_item,
    assign_notice,
    check_stability,
    hash_u,
    leakage_check,
    require_no_leaks,
)
from noticewise.data.generate import GROUND_TRUTH_FILE, RunResult
from noticewise.data.photos.ingest import IngestResult
from noticewise.data.photos.printset import NOTICES_DIR, PrintsetResult
from noticewise.data.schema import Notice
from tests.conftest import REPO_ROOT
from tests.data.dataset.conftest import Built, dataset_config, photo_id_of

GOLDEN = Path(__file__).parent / "golden" / "split_assignments_v1.json"
SETTINGS = load_dataset_config(root=REPO_ROOT).split


def _items(out: Path) -> list[Item]:
    lines = (out / SPLITS_DIR / ITEMS_FILE).read_text(encoding="utf-8").splitlines()
    return [Item.model_validate_json(x) for x in lines]


def _assignments(out: Path) -> dict[str, str]:
    lines = (out / SPLITS_DIR / ASSIGNMENTS_FILE).read_text(encoding="utf-8").splitlines()
    return {r["item_id"]: r["split"] for r in map(json.loads, lines)}


def test_golden_assignments_never_change() -> None:
    """The committed assignments for 30 notice ids: any change to the hash, the salt or the
    fractions shows up here first."""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert golden["salt"] == SETTINGS.salt
    assert golden["version"] == SETTINGS.version
    for row in golden["assignments"]:
        a = assign_notice(row["notice_id"], row["layout"], SETTINGS)
        assert (a.split, a.hash_u) == (row["split"], row["hash_u"]), row["notice_id"]


@given(
    st.text(min_size=1, max_size=20), st.sampled_from(["layout_a_letter", "layout_e_two_column"])
)
def test_assignment_is_a_pure_function_of_the_notice(notice_id: str, layout: str) -> None:
    u = hash_u(SETTINGS.salt, notice_id)
    assert 0 <= u < 1
    a = assign_notice(notice_id, layout, SETTINGS)
    assert a == assign_notice(notice_id, layout, SETTINGS)
    if layout in SETTINGS.held_out_layouts:
        assert (a.split, a.rule, a.hash_u) == ("test_unseen_layout", "held_out_layout", None)
    else:
        assert a.split in ("train", "val", "test")
        assert a.hash_u == u


def test_calibration_overrides_only_the_photo() -> None:
    a = assign_item(
        "s0-000002", "layout_c_prefilled_form", SETTINGS, photo_id="ph_1", calibration_ids=["ph_1"]
    )
    assert (a.split, a.rule) == ("calibration", "calibration_photo")
    b = assign_item(
        "s0-000002", "layout_c_prefilled_form", SETTINGS, photo_id="ph_2", calibration_ids=["ph_1"]
    )
    assert b == assign_notice("s0-000002", "layout_c_prefilled_form", SETTINGS)


def test_every_item_of_a_notice_shares_its_split(built: Built) -> None:
    items = _items(built.out)
    splits: dict[str, set[str]] = defaultdict(set)
    for it in items:
        if it.split != "calibration":
            splits[it.notice_id].add(it.split)
    assert all(len(s) == 1 for s in splits.values())
    assert {it.split for it in items if it.layout == "layout_e_two_column"} == {
        "test_unseen_layout"
    }
    assert all(
        it.split == "test_unseen_layout" for it in items if it.layout in SETTINGS.held_out_layouts
    )
    calibration = [it for it in items if it.split == "calibration"]
    assert [it.photo_id for it in calibration] == list(built.photos_cfg.calibration.photo_ids)
    # the calibration photo's notice keeps its own split for every other item
    assert {
        it.split for it in items if it.notice_id == "s0-000002" and it.split != "calibration"
    } == {"train"}
    report = built.result.manifests["splits"]["leakage"]
    assert report["passed"]
    assert report["calibration_notices_also_in_model_splits"] == ["s0-000002"]


def test_adding_data_never_moves_items(
    printset: PrintsetResult,
    session_run: RunResult,
    ds_ingest: IngestResult,
    built: Built,
    tmp_path: Path,
) -> None:
    out = tmp_path / "ds"
    first = dataset_config(out, printsets=[printset.out])
    build_dataset(first, built.photos_cfg, root=REPO_ROOT, out=out, steps=["splits"])
    before = _assignments(out)
    # more notices (another run), photos and their calibration photo
    bigger = dataset_config(
        out, runs=[session_run.out], printsets=[printset.out], curated=ds_ingest.out
    )
    result = build_dataset(bigger, built.photos_cfg, root=REPO_ROOT, out=out, steps=["splits"])
    after = _assignments(out)
    assert len(after) > len(before)
    assert {i: after[i] for i in before} == before
    assert result.manifests["splits"]["stability"]["compared"] == len(before)
    # the input order changes nothing either
    reordered = dataset_config(
        out, runs=[session_run.out], printsets=[printset.out], curated=ds_ingest.out
    )
    build_dataset(reordered, built.photos_cfg, root=REPO_ROOT, out=out, steps=["splits"])
    assert _assignments(out) == after


def test_changed_rules_need_a_new_version(
    printset: PrintsetResult, built: Built, tmp_path: Path
) -> None:
    out = tmp_path / "ds"
    build_dataset(
        dataset_config(out, printsets=[printset.out]),
        built.photos_cfg,
        root=REPO_ROOT,
        out=out,
        steps=["splits"],
    )
    resalted = dataset_config(
        out, printsets=[printset.out], split={"salt": "another-salt-entirely"}
    )
    with pytest.raises(BuildError, match="would move to another split"):
        build_dataset(resalted, built.photos_cfg, root=REPO_ROOT, out=out, steps=["splits"])
    bumped = dataset_config(
        out, printsets=[printset.out], split={"salt": "another-salt-entirely", "version": 2}
    )
    result = build_dataset(bumped, built.photos_cfg, root=REPO_ROOT, out=out, steps=["splits"])
    assert result.manifests["splits"]["stability"]["resplit_from_version"] == 1


def test_removed_items_are_reported_not_refused() -> None:
    report = check_stability(
        {"a": "train", "b": "test"}, {"a": "train"}, previous_version=1, version=1
    )
    assert report == {"compared": 1, "moved": 0, "removed": ["b"]}
    with pytest.raises(SplitError, match="a \\(train -> test\\)"):
        check_stability({"a": "train"}, {"a": "test"}, previous_version=1, version=1)


def test_leakage_check_catches_each_kind_of_leak(built: Built) -> None:
    items = _items(built.out)
    clean = next(i for i in items if i.source == "clean" and i.split == "test")
    held = next(i for i in items if i.layout in SETTINGS.held_out_layouts)
    planted = [
        *items,
        Item.model_construct(**{**dict(clean), "item_id": "x1", "split": "train"}),
        Item.model_construct(**{**dict(held), "item_id": "x2", "split": "train"}),
        Item.model_construct(**{**dict(clean), "item_id": "x3", "source": "augmented"}),
        Item.model_construct(**{**dict(clean), "item_id": "x4", "split": "calibration"}),
    ]
    report = leakage_check(planted, SETTINGS, built.photos_cfg.calibration.photo_ids)
    assert not report["passed"]
    assert report["notices_in_more_than_one_split"]["count"] >= 2
    assert report["held_out_layout_in_train_or_val"]["examples"] == ["x2"]
    assert report["augmented_outside_train"]["examples"] == ["x3"]
    assert report["calibration_mismatch"]["examples"] == ["x4"]
    with pytest.raises(SplitError, match="augmented_outside_train: 1 \\(x3\\)"):
        require_no_leaks(report)


def test_augmented_items_outside_train_are_rejected(built: Built) -> None:
    items = _items(built.out)
    clean = next(i for i in items if i.split == "test" and i.source == "clean")
    aug = next(
        Item.model_validate_json(x)
        for x in (built.out / "augmented" / ITEMS_FILE).read_text(encoding="utf-8").splitlines()
    )
    with pytest.raises(ValueError, match="train only"):
        Item.model_validate({**aug.model_dump(), "split": "test"})
    assert clean.augmentation is None


def test_one_notice_id_must_mean_one_notice(printset: PrintsetResult, tmp_path: Path) -> None:
    run = printset.out / NOTICES_DIR
    copy = tmp_path / "copy"
    shutil.copytree(run, copy)
    lines = (copy / GROUND_TRUTH_FILE).read_text(encoding="utf-8").splitlines()
    first = Notice.model_validate_json(lines[0])
    lines[0] = first.model_copy(update={"seed": first.seed + 1}).model_dump_json()
    (copy / GROUND_TRUTH_FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert load_notices([run, run])  # the same notices twice are fine
    with pytest.raises(SourceError, match=f"notice {first.notice_id} differs between"):
        load_notices([run, copy])


def test_missing_sources_are_clear(data_cfg: DataConfig, built: Built, tmp_path: Path) -> None:
    del data_cfg
    with pytest.raises(BuildError, match="run noticewise data generate first"):
        build_dataset(
            dataset_config(tmp_path, runs=[tmp_path / "nope"]), built.photos_cfg, root=REPO_ROOT
        )
    with pytest.raises(BuildError, match="contain no notices"):
        build_dataset(dataset_config(tmp_path), built.photos_cfg, root=REPO_ROOT)


def test_calibration_photo_fixture(ds_ingest: IngestResult, built: Built) -> None:
    assert built.photos_cfg.calibration.photo_ids == (photo_id_of(ds_ingest, 4),)
