"""Determinism, stats, the shoot list, the CLI commands and the DVC pipeline file."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from noticewise.cli import app
from noticewise.data.dataset.build import (
    DATASET_MANIFEST,
    QUESTIONS_DIR,
    SPLIT_MANIFEST,
    SPLITS_DIR,
    BuildError,
    answer_overlap,
    build_dataset,
    overlap_flags,
    read_questions,
    read_splits,
    rules_version,
)
from noticewise.data.dataset.shootlist import ShootListError, shoot_list, shoot_list_markdown
from noticewise.data.dataset.stats import dataset_stats, stats_text
from noticewise.data.photos.config import PhotosConfig
from noticewise.data.photos.ingest import IngestResult
from noticewise.data.photos.printset import PrintsetResult
from tests.conftest import REPO_ROOT
from tests.data.dataset.conftest import Built, dataset_config

runner = CliRunner()
DVC_STAGES = ("generate", "printset", "ingest", "audit", "splits", "augment", "questions")


def _snapshot(out: Path) -> dict[str, bytes]:
    return {
        p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()
    }


def test_rebuilding_gives_identical_bytes(built: Built, tmp_path: Path) -> None:
    out = tmp_path / "again"
    cfg = built.cfg.model_copy(update={"out_dir": out})
    build_dataset(cfg, built.photos_cfg, root=REPO_ROOT)
    first, second = _snapshot(built.out), _snapshot(out)
    assert first.keys() == second.keys()
    # image paths inside the records name their own folder; everything else is identical
    for name, data in first.items():
        if name.endswith((".jpg", ".png")):
            assert data == second[name], name
        else:
            assert data.replace(str(built.out).encode(), b"") == second[name].replace(
                str(out).encode(), b""
            ), name


def test_manifests(built: Built) -> None:
    split = json.loads((built.out / SPLITS_DIR / SPLIT_MANIFEST).read_text(encoding="utf-8"))
    assert split["leakage"]["passed"]
    assert split["split"]["held_out_layouts"] == ["layout_e_two_column"]
    assert split["excluded_photos"] == []
    assert split["notices_by_split_layout"]["test_unseen_layout"] == {"layout_e_two_column": 1}
    dataset = json.loads((built.out / QUESTIONS_DIR / DATASET_MANIFEST).read_text(encoding="utf-8"))
    assert dataset["items_by_split_source"]["train"]["augmented"] == 12
    assert "augmented" not in dataset["items_by_split_source"]["test"]
    questions = built.result.manifests["questions"]
    assert questions["by_image_variant"]["inpainted"] > 0
    assert set(questions["answer_overlap_with_train"]) >= {"response_deadline", "office_phone"}
    # Every fixture notice is generated with the current household rules.
    assert dataset["notices_by_household_rules_version"] == {"2": 6}
    assert (
        questions["answer_overlap_with_train_current_rules"]
        == questions["answer_overlap_with_train"]
    )
    assert questions["answer_overlap_flag_above"] == built.cfg.questions.overlap_flag_above


def test_overlap_flags_and_legacy_rules(built: Built) -> None:
    overlap = {
        "premium": {"val": 0.9, "test": 0.3, "test_unseen_layout": None},
        "ssn": {"val": 0.9, "test": 0.0, "test_unseen_layout": 0.1},
    }
    assert overlap_flags(overlap, 0.25) == {"premium": {"test": 0.3}}
    assert overlap_flags(overlap, 0.5) == {}
    notice = next(iter(read_splits(built.out, REPO_ROOT)[1].values())).notice
    assert rules_version(notice) == 2
    assert rules_version(notice.model_copy(update={"household_rules": None})) == 1
    questions = read_questions(built.out)
    one = questions[0].notice_id
    limited = answer_overlap(questions, notices=[one])
    evaluated = {q.split for q in questions if q.notice_id == one and q.split != "train"}
    for by_split in limited.values():
        assert all(by_split[s] is None for s in by_split if s not in evaluated)


def test_photo_tiers(
    printset: PrintsetResult, ds_ingest: IngestResult, built: Built, tmp_path: Path
) -> None:
    # The fixture's cropped photo is in needs_review only because fields are cut off by the
    # frame (a geometry reason, boxes accurate): value_only.
    split = json.loads((built.out / SPLITS_DIR / SPLIT_MANIFEST).read_text(encoding="utf-8"))
    assert split["photo_tiers"] == {"full": 5, "value_only": 1}
    assert split["real_photos_by_split_tier"]["test"] == {"full": 2, "value_only": 1}
    items, _ = read_splits(built.out, REPO_ROOT)
    crop = next(i for i in items if i.condition == "partial_crop")
    assert (crop.status, crop.label_tier) == ("needs_review", "value_only")
    assert {q.label_tier for q in read_questions(built.out) if q.item_id == crop.item_id} == {
        "value_only"
    }
    assert {q.label_tier for q in read_questions(built.out) if q.source == "clean"} == {None}
    cfg = dataset_config(
        tmp_path / "ds", printsets=[printset.out], curated=ds_ingest.out, tiers=("full",)
    )
    result = build_dataset(cfg, built.photos_cfg, root=REPO_ROOT, steps=["splits"])
    excluded = result.manifests["splits"]["excluded_photos"]
    assert [e["tier"] for e in excluded] == ["value_only"]
    assert excluded[0]["reason"].startswith("tier value_only: geometry only: only ")


def test_build_refuses_foreign_folders_and_missing_steps(built: Built, tmp_path: Path) -> None:
    out = tmp_path / "ds"
    (out / SPLITS_DIR).mkdir(parents=True)
    (out / SPLITS_DIR / "mine.txt").write_text("keep", encoding="utf-8")
    cfg = built.cfg.model_copy(update={"out_dir": out})
    with pytest.raises(BuildError, match="was not written by build-dataset"):
        build_dataset(cfg, built.photos_cfg, root=REPO_ROOT, steps=["splits"])
    for step, message in (("augment", "no splits yet"), ("questions", "no splits yet")):
        with pytest.raises(BuildError, match=message):
            build_dataset(cfg, built.photos_cfg, root=REPO_ROOT, out=tmp_path / "x", steps=[step])
    with pytest.raises(BuildError, match="unknown steps"):
        build_dataset(cfg, built.photos_cfg, root=REPO_ROOT, steps=["shuffle"])


def test_stats(built: Built, tmp_path: Path) -> None:
    stats = dataset_stats(built.out)
    assert stats["items_by_split_source"]["train"]["augmented"] == 12
    assert stats["real_photos_by_condition_split"]["partial_crop"]["test"] == 1
    assert sum(stats["questions_by_type_answer"]["ssn"].values()) == stats["items"]
    text = stats_text(stats)
    assert "## Items: split x source" in text
    assert "| test_unseen_layout |" in text
    with pytest.raises(BuildError, match="no dataset"):
        dataset_stats(tmp_path)


def test_shoot_list(built: Built, printset: PrintsetResult, ds_ingest: IngestResult) -> None:
    sl = shoot_list(built.cfg, built.photos_cfg, printset.out, ds_ingest.out)
    # test: s0-000000 (sheets 1-2, layout A) and s0-000005 (sheets 10-11, layout F)
    assert [s.sheet for s in sl.plans["test"]] == [
        1,
        11,
        2,
        10,
    ]  # layouts in turn, fewest photos first
    assert [s.sheet for s in sl.plans["test_unseen_layout"]] == [9, 8]
    assert sl.existing["test"]["flat_daylight"] == 2  # the needs_review crop is not counted
    target = built.cfg.shoot_list.photos_per_condition
    assert sl.planned["test"]["flat_daylight"] == target - 2
    assert sl.planned["test"]["partial_crop"] == target
    assert sl.planned["test_unseen_layout"]["trifold_creases"] == target
    seconds = [c for s in sl.plans["test"] for c in s.second_copy]
    assert any(c.startswith("trifold_creases") for c in seconds)
    flat = [c for s in sl.plans["test"] for c in s.conditions]
    assert flat.count("partial_crop") == target
    text = shoot_list_markdown(sl, built.photos_cfg, target)
    assert "| 1 | 1 | s0-000000 | 1 of 2 | layout_a_letter | 0 |" in text
    assert "second printed copy" in text
    with pytest.raises(ShootListError, match="is this a printset folder"):
        shoot_list(built.cfg, built.photos_cfg, built.out, None)


def test_cli_commands(
    built: Built, printset: PrintsetResult, ds_ingest: IngestResult, tmp_path: Path
) -> None:
    cfg_file = tmp_path / "dataset.yaml"
    raw = json.loads(built.cfg.model_dump_json())
    raw["augment"]["variants_per_page"] = 1
    cfg_file.write_text(yaml.safe_dump(raw), encoding="utf-8")
    out = tmp_path / "ds"
    result = runner.invoke(app, ["data", "build-dataset", "-c", str(cfg_file), "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert "leakage check passed" in result.output
    assert "augment: 4 items from 4 pages" in result.output
    stats = runner.invoke(app, ["data", "stats", "--dataset", str(out)])
    assert stats.exit_code == 0, stats.output
    assert "Questions: type x answerability" in stats.output
    as_json = runner.invoke(app, ["data", "stats", "--dataset", str(out), "--json"])
    assert json.loads(as_json.output)["items_by_split_source"]["train"]["augmented"] == 4
    listing = tmp_path / "shoot.md"
    shoot = runner.invoke(
        app,
        [
            "data",
            "shoot-list",
            "--printset",
            str(printset.out),
            "--curated",
            str(ds_ingest.out),
            "--out",
            str(listing),
        ],
    )
    assert shoot.exit_code == 0, shoot.output
    assert listing.read_text(encoding="utf-8").startswith("# Shoot list: printset")
    bad = runner.invoke(
        app,
        [
            "data",
            "build-dataset",
            "-c",
            str(cfg_file),
            "--out",
            str(tmp_path / "n"),
            "--step",
            "augment",
        ],
    )
    assert bad.exit_code == 1
    assert "no splits yet" in bad.output
    missing = runner.invoke(app, ["data", "stats", "--dataset", str(tmp_path / "none")])
    assert missing.exit_code == 1
    assert "no dataset" in missing.output
    not_printset = runner.invoke(app, ["data", "shoot-list", "--printset", str(tmp_path)])
    assert not_printset.exit_code == 1


def test_dataset_commands_without_the_extras(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setitem(sys.modules, "cv2", None)
    for args in (
        ["data", "build-dataset", "--out", str(tmp_path)],
        ["data", "stats", "--dataset", str(tmp_path)],
        ["data", "shoot-list"],
    ):
        result = runner.invoke(app, args)
        assert result.exit_code == 1, args
        assert "uv sync --extra data --extra vision" in result.output


def test_dvc_pipeline_file(photos_cfg: PhotosConfig) -> None:
    """dvc.yaml parses, has the stages in order, and every command is a real CLI command."""
    del photos_cfg
    spec = yaml.safe_load((REPO_ROOT / "dvc.yaml").read_text(encoding="utf-8"))
    stages = {k: v for k, v in spec["stages"].items() if not k.startswith(("eval_", "speech_"))}
    assert tuple(stages) == DVC_STAGES  # eval and speech stages are tested in their packages
    assert stages["printset"]["frozen"] is True
    data_group = next(g for g in app.registered_groups if g.name == "data")
    assert data_group.typer_instance is not None
    commands = {c.name for c in data_group.typer_instance.registered_commands}
    outs: list[str] = []
    for name, stage in stages.items():
        words = stage["cmd"].split()
        assert words[:4] == ["uv", "run", "noticewise", "data"], name
        assert words[4] in commands, name
        for out in stage["outs"]:
            path = out if isinstance(out, str) else next(iter(out))
            assert not any(
                path.startswith(o + "/") or o.startswith(path + "/") or o == path for o in outs
            )
            outs.append(path)
        for dep in stage.get("deps", []):
            assert (REPO_ROOT / dep).exists() or dep in outs or dep == "data/photos/raw", (
                name,
                dep,
            )
    assert stages["splits"]["outs"] == [{"data/dataset/splits": {"persist": True}}]
    for stage, previous in (
        ("augment", "data/dataset/splits"),
        ("questions", "data/dataset/augmented"),
    ):
        assert previous in stages[stage]["deps"]


def test_rebuilding_in_place_gives_identical_bytes(
    printset: PrintsetResult, built: Built, tmp_path: Path
) -> None:
    """The stability comparison with a previous build is reported, never written."""
    out = tmp_path / "ds"
    cfg = dataset_config(out, printsets=[printset.out])
    first = build_dataset(cfg, built.photos_cfg, root=REPO_ROOT, steps=["splits"])
    before = _snapshot(out)
    second = build_dataset(cfg, built.photos_cfg, root=REPO_ROOT, steps=["splits"])
    assert _snapshot(out) == before
    assert first.manifests["splits"]["stability"]["compared"] == 0
    assert second.manifests["splits"]["stability"]["compared"] > 0
