"""The whole Step 3 path with a fake model: val selection, freeze, test runs with the
declared ablations, the ledger, the report and the CLI. No model is ever loaded."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from noticewise import eval_cli
from noticewise.cli import app
from noticewise.evals.campaign import (
    frozen_winners,
    planned_test_runs,
    read_selection,
    run_test,
    run_val,
    val_metrics_file,
)
from noticewise.evals.config import EvalConfig, load_eval_config
from noticewise.evals.errors import crop
from noticewise.evals.freeze import LEDGER_FILE, FreezeError, freeze, read_ledger
from noticewise.evals.report import (
    REPORT_FILE,
    block_latency,
    build_failures,
    line_chart,
    render_blocks,
    update_report,
)
from noticewise.evals.run import EvalError, ModelPool, RunSpec, execute, load_eval_set, run_dir
from noticewise.evals.tracking import MlflowTracker, NullTracker, flat_metrics
from noticewise.vision.pipeline import VlmSettings
from tests.conftest import REPO_ROOT
from tests.fixtures.evals import EvalWorkspace, write_config

runner = CliRunner()
VAL_ONE = ("eval", "run", "--pipeline", "vlm", "--split", "val", "--limit", "1")


@dataclass
class Campaign:
    file: Path
    cfg: EvalConfig
    base: Path
    ws: EvalWorkspace
    tracker: NullTracker
    selections: dict[str, dict[str, Any]]
    summaries: dict[str, dict[str, Any]]


def fresh_raw(ws: EvalWorkspace, base: Path) -> dict[str, Any]:
    raw = copy.deepcopy(ws.raw)
    for key in ("cache", "runs", "results"):
        raw["paths"][key] = str(base / key)
    raw["paths"]["tracking_uri"] = f"sqlite:///{base / 'mlflow.db'}"
    return raw


@pytest.fixture(scope="module")
def campaign(eval_ws: EvalWorkspace, tmp_path_factory: pytest.TempPathFactory) -> Campaign:
    base = tmp_path_factory.mktemp("campaign")
    file = write_config(base / "eval.yaml", fresh_raw(eval_ws, base))
    cfg = load_eval_config(file, root=REPO_ROOT)
    pool = ModelPool(eval_ws.factory())
    tracker = NullTracker()
    selections = {p: run_val(cfg, p, REPO_ROOT, pool, tracker) for p in ("ocr_llm", "vlm")}
    for p, sel in selections.items():
        val_metrics_file(cfg, p, sel)  # type: ignore[arg-type]
    freeze(file, frozen_winners(cfg, ("ocr_llm", "vlm")), root=REPO_ROOT)
    cfg = load_eval_config(file, root=REPO_ROOT)
    summaries = {
        "vlm/test": run_test(cfg, "vlm", "test", REPO_ROOT, pool, tracker),
        "ocr_llm/test": run_test(cfg, "ocr_llm", "test", REPO_ROOT, pool, tracker),
        "vlm/unseen": run_test(
            cfg, "vlm", "test_unseen_layout", REPO_ROOT, pool, tracker, only_main=True
        ),
    }
    return Campaign(file, cfg, base, eval_ws, tracker, selections, summaries)


def test_val_selection_runs_every_stage(campaign: Campaign) -> None:
    vlm = campaign.selections["vlm"]
    assert [s["knob"] for s in vlm["stages"]] == ["model", "prompt", "image_tokens"]
    for stage in vlm["stages"]:
        assert stage["winner"] in stage["order"]
        assert set(stage["table"]) == set(stage["order"])
    assert vlm["winner"]["pipeline"] == "vlm"
    assert 0 <= vlm["tau"] < 1
    assert vlm["tau_note"]
    ocr = campaign.selections["ocr_llm"]
    assert ocr["references"] == {
        "oracle_text": f"oracle_text-qwen3_4b_2507-{ocr['winner']['prompt']}"
    }
    assert read_selection(campaign.cfg, "vlm")["winner_run"] == vlm["winner_run"]
    metrics = json.loads(
        (campaign.cfg.paths.results / "step3_metrics" / "val_vlm.json").read_text()
    )
    assert metrics["winner"] == vlm["winner_run"]


def test_test_runs_follow_the_declared_ablations(campaign: Campaign) -> None:
    cfg = campaign.cfg
    assert cfg.frozen is not None
    assert cfg.frozen.vlm is not None
    roles = campaign.summaries["vlm/test"]["runs"]
    assert list(roles.values()).count("main") == 1
    assert "ablation:resolution_sweep" in roles.values()
    assert "reference:size_point" in roles.values()
    assert "ablation:photo_original" in roles.values()
    ocr_roles = set(campaign.summaries["ocr_llm/test"]["runs"].values())
    assert ocr_roles == {
        "main",
        "ablation:no_preprocessing",
        "ablation:photo_original",
        "reference:oracle_text",
    }
    unseen = planned_test_runs(cfg, "vlm", "test_unseen_layout", cfg.frozen.vlm)
    assert not any(s.role == "ablation:resolution_sweep" for s in unseen)  # test split only
    ledger = read_ledger(cfg.paths.results / LEDGER_FILE)
    assert [e["event"] for e in ledger] == ["started", "finished"] * 3
    with pytest.raises(FreezeError, match="rerun-reason"):
        run_test(cfg, "vlm", "test", REPO_ROOT, ModelPool(campaign.ws.factory()), NullTracker())


def test_results_are_labelled_by_source_and_never_pooled(campaign: Campaign) -> None:
    folder = campaign.cfg.paths.runs / "test"
    main = next(
        json.loads(p.read_text())
        for p in folder.glob("*/*/metrics.json")
        if json.loads(p.read_text())["role"] == "main"
    )
    by_source = main["by_source"]
    assert by_source["simulated"]["label"] == "simulated photo (synthetic)"
    # The fixture's cropped test photo is value_only: its own group, never pooled with the
    # full-label photos, and scored without boxes or corner error.
    assert set(by_source) == {"clean", "real_photo", "real_photo_value_only", "simulated"}
    assert by_source["real_photo"]["label"] == "real photo, full labels"
    value_only = by_source["real_photo_value_only"]
    assert value_only["label"] == "real photo, values only"
    assert value_only["no_policy"]["iou_median"] is None
    assert value_only["no_policy"]["box_hit_rate"] is None
    assert value_only["items"]["corner_error_px_median"] is None
    assert value_only["by_condition"].keys() == {"partial_crop"}
    rows = [
        json.loads(x)
        for x in (folder / main["settings"]["pipeline"] / main["run"] / "predictions.jsonl")
        .read_text()
        .splitlines()
    ]
    photo_rows = [r for r in rows if r["item_id"].startswith("photo-")]
    assert {r["source"] for r in photo_rows if r["condition"] == "partial_crop"} == {
        "real_photo_value_only"
    }
    assert all(r["iou"] is None for r in rows if r["source"] == "real_photo_value_only")
    for block in by_source.values():
        assert {"no_policy", "policy", "intervals", "risk_coverage", "calibration"} <= set(block)
    assert flat_metrics(main)  # what MLflow receives
    assert campaign.tracker.logged


def test_reruns_are_identical_and_cached(campaign: Campaign) -> None:
    cfg = campaign.cfg
    assert cfg.frozen is not None
    assert cfg.frozen.vlm is not None
    settings = VlmSettings.model_validate(cfg.frozen.vlm.settings)
    spec = RunSpec("test", settings, role="main", tau=cfg.frozen.vlm.tau)
    before = (run_dir(cfg, spec) / "predictions.jsonl").read_bytes()
    pool = ModelPool(campaign.ws.factory())
    eval_set = load_eval_set(cfg, "test", REPO_ROOT)
    result = execute(spec, eval_set, cfg, REPO_ROOT, pool)
    assert result.model_calls == 0
    assert pool.loads == 0
    assert (
        "".join(json.dumps(r.to_json(), sort_keys=True) + "\n" for r in result.rows).encode()
        == before
    )


def test_report_is_generated_and_stable(campaign: Campaign) -> None:
    cfg = campaign.cfg
    failures = build_failures(cfg, REPO_ROOT)
    assert failures is not None
    assert set(failures) == {"ocr_llm", "vlm"}
    for items in failures.values():
        assert len({f.row.question_id for f in items}) == len(items)
        assert all(f.causes for f in items)
    path = cfg.paths.results / REPORT_FILE
    path.write_text(
        "# Results\n\nMy prose.\n\n"
        "<!-- BEGIN GENERATED: headline -->\nold\n<!-- END GENERATED: headline -->\n",
        encoding="utf-8",
    )
    text = update_report(path, render_blocks(cfg, failures))
    assert "My prose." in text
    assert "old" not in text
    assert "simulated photo (synthetic)" in text
    assert update_report(path, render_blocks(cfg, failures)) == text
    path.unlink()
    full = update_report(path, render_blocks(cfg, failures))
    for name in (
        "selection",
        "headline",
        "breakdowns",
        "cost",
        "ablations",
        "curves",
        "errors",
        "ledger",
    ):
        assert f"<!-- BEGIN GENERATED: {name} -->" in full
    assert "Stage `model`" in full
    assert "Wrong deadlines stated" in full
    assert "<!-- BEGIN GENERATED: conditions -->" in full
    assert "| real photo, values only | partial_crop | 1 |" in full
    assert "real photo, values only (provisional: 1 images)" in full
    assert any("values-only photo" in n for f in failures["vlm"] for n in f.notes) or not any(
        f.row.source == "real_photo_value_only" for f in failures["vlm"]
    )
    assert (cfg.paths.results / "step3_assets" / "risk_coverage_test.svg").is_file()
    assets = cfg.paths.results / "step3_assets"
    assert any(p.suffix == ".jpg" for p in assets.iterdir())
    stale = assets / "vlm_99_q_000000000000.jpg"
    stale.write_bytes(b"old crop")
    update_report(path, render_blocks(cfg, build_failures(cfg, REPO_ROOT)))
    assert not stale.exists()  # crops of an earlier report are removed
    assert all(p.name in path.read_text() for p in assets.glob("*.jpg"))
    assert block_latency(cfg) == "Not measured yet.\n"
    svg = line_chart(
        {"a": [(0, 0), (1, 1)]}, x_label="x", y_label="y", x_range=(0, 1), diagonal=True
    )
    assert svg.startswith("<svg")
    assert "polyline" in svg


def test_crops_draw_truth_green_and_prediction_red(tmp_path: Path) -> None:
    from PIL import Image

    page = tmp_path / "page.png"
    Image.new("RGB", (300, 200), "white").save(page)
    out = tmp_path / "crop.jpg"
    crop(page, None, (100.0, 80.0, 160.0, 120.0), out)  # no truth box: prediction stays red
    with Image.open(out) as img:
        r, g, _ = img.convert("RGB").getpixel((41, 60))  # the box's left edge, 40 px of padding in
    assert r > 150 > g
    crop(page, (10.0, 10.0, 50.0, 30.0), None, out)
    with Image.open(out) as img:
        r, g, _ = img.convert("RGB").getpixel((11, 20))
    assert g > 100 > r


def test_val_selection_with_limit_cannot_be_frozen(eval_ws: EvalWorkspace, tmp_path: Path) -> None:
    file = write_config(tmp_path / "eval.yaml", fresh_raw(eval_ws, tmp_path))
    cfg = load_eval_config(file, root=REPO_ROOT)
    run_val(cfg, "vlm", REPO_ROOT, ModelPool(eval_ws.factory()), NullTracker(), limit=1)
    with pytest.raises(EvalError, match="--limit"):
        read_selection(cfg, "vlm")
    with pytest.raises(EvalError, match="no val selection"):
        read_selection(cfg, "ocr_llm")


def test_mlflow_tracking(tmp_path: Path) -> None:
    tracker = MlflowTracker(f"sqlite:///{tmp_path / 'm.db'}", tmp_path / "artifacts")
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "metrics.json").write_text("{}", encoding="utf-8")
    tracker.log_run("val/x", {"a": 1}, {"m": 0.5}, tmp_path / "run")
    import mlflow

    runs = mlflow.search_runs(experiment_names=["step3_document_vision"], output_format="list")
    assert [r.info.run_name for r in runs] == ["val/x"]
    assert runs[0].data.metrics == {"m": 0.5}


# ------------------------------------------------------------------------- CLI


def test_cli_commands(campaign: Campaign, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(eval_cli, "generator_factory", campaign.ws.factory)
    monkeypatch.chdir(REPO_ROOT)
    cfg_arg = ["--config", str(campaign.file)]
    result = runner.invoke(app, ["eval", "report", *cfg_arg])
    assert result.exit_code == 0, result.output
    result = runner.invoke(
        app, ["eval", "run", "--pipeline", "vlm", "--split", "test", "--no-track", *cfg_arg]
    )
    assert result.exit_code == 1
    assert "rerun-reason" in result.output
    result = runner.invoke(
        app, ["eval", "run", "--pipeline", "vlm", "--split", "test", "--limit", "2", *cfg_arg]
    )
    assert result.exit_code == 1
    assert "--limit" in result.output
    result = runner.invoke(app, ["eval", "freeze", *cfg_arg])
    assert result.exit_code == 1
    assert "already frozen" in result.output
    # A dry run reads only the cache: every planned run is cached, nothing is written.
    ledger = (campaign.cfg.paths.results / LEDGER_FILE).read_text()
    result = runner.invoke(
        app, ["eval", "run", "--pipeline", "vlm", "--split", "test", "--dry-run", *cfg_arg]
    )
    assert result.exit_code == 0, result.output
    assert "0 model calls; needs --rerun-reason" in result.output
    assert (campaign.cfg.paths.results / LEDGER_FILE).read_text() == ledger
    result = runner.invoke(
        app, ["eval", "run", "--pipeline", "vlm", "--split", "val", "--dry-run", *cfg_arg]
    )
    assert result.exit_code == 1
    assert "--cache-only on val" in result.output
    result = runner.invoke(
        app, ["eval", "run", "--pipeline", "vlm", "--split", "test", "--cache-only", *cfg_arg]
    )
    assert result.exit_code == 1
    assert "check a test run with --dry-run" in result.output
    result = runner.invoke(
        app,
        ["eval", "run", "--pipeline", "vlm", "--split", "val", "--cache-only", *cfg_arg],
    )
    assert result.exit_code == 0, result.output  # val ran in the fixture: all cached
    result = runner.invoke(
        app, ["eval", "latency", "--pipeline", "vlm", "--cooldown-s", "0", *cfg_arg]
    )
    assert result.exit_code == 0, result.output
    latency = json.loads((campaign.cfg.paths.results / "step3_latency.json").read_text())
    assert latency["vlm"]["pages"] == 1
    assert latency["vlm"]["conditions_before"]["time"]
    assert "Not measured" not in block_latency(campaign.cfg)

    other = fresh_raw(campaign.ws, tmp_path)
    other["paths"]["simulated"] = str(tmp_path / "simulated")
    file = write_config(tmp_path / "eval.yaml", other)
    result = runner.invoke(app, ["eval", "build-simulated", "--config", str(file)])
    assert result.exit_code == 0, result.output
    assert "simulated:" in result.output
    result = runner.invoke(
        app,
        [*VAL_ONE, "--cache-only", "--config", str(file)],
    )
    assert result.exit_code == 1  # a fresh cache: the first image would load a model
    assert "is not cached; no model is loaded" in result.output
    result = runner.invoke(
        app,
        [
            "eval",
            "run",
            "--pipeline",
            "vlm",
            "--split",
            "val",
            "--limit",
            "1",
            "--config",
            str(file),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "val winner" in result.output
    result = runner.invoke(
        app,
        [
            "eval",
            "run",
            "--pipeline",
            "vlm",
            "--split",
            "test",
            "--no-track",
            "--config",
            str(file),
        ],
    )
    assert result.exit_code == 1
    assert "frozen settings" in result.output
    result = runner.invoke(app, ["eval", "latency", "--pipeline", "ocr_llm", "--config", str(file)])
    assert result.exit_code == 1
    assert "no val selection" in result.output


def test_cli_without_a_simulated_set(
    eval_ws: EvalWorkspace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(eval_cli, "generator_factory", eval_ws.factory)
    raw = fresh_raw(eval_ws, tmp_path)
    raw["paths"]["simulated"] = str(tmp_path / "missing")
    file = write_config(tmp_path / "eval.yaml", raw)
    result = runner.invoke(
        app,
        ["eval", "run", "--pipeline", "vlm", "--split", "val", "--no-track", "--config", str(file)],
    )
    assert result.exit_code == 1
    assert "build-simulated" in result.output
