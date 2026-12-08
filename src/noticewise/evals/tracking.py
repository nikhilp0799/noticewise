"""Experiment tracking with MLflow (decision 10): one MLflow run per evaluation run.

The store is SQLite (``sqlite:///data/eval/mlflow.db``); current MLflow refuses the old
``./mlruns`` file store unless asked. Params are the run's settings and model, metrics
the headline numbers per source, artifacts the run folder's files.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final, Protocol

EXPERIMENT: Final = "step3_document_vision"
HEADLINE: Final = (
    "wrong_deadlines_stated",
    "deadline_accuracy",
    "accuracy",
    "dangerous_rate",
    "abstention_rate",
    "confidently_wrong",
)


class Tracker(Protocol):
    def log_run(
        self, name: str, params: dict[str, Any], metrics: dict[str, float], folder: Path
    ) -> None: ...


class NullTracker:
    """Tracks nothing; remembers what it was given (for tests and --no-track)."""

    def __init__(self) -> None:
        self.logged: list[tuple[str, dict[str, Any], dict[str, float], Path]] = []

    def log_run(
        self, name: str, params: dict[str, Any], metrics: dict[str, float], folder: Path
    ) -> None:
        self.logged.append((name, params, metrics, folder))


class MlflowTracker:
    def __init__(self, uri: str, artifact_root: Path) -> None:
        import mlflow

        self.mlflow = mlflow
        mlflow.set_tracking_uri(uri)
        if mlflow.get_experiment_by_name(EXPERIMENT) is None:
            mlflow.create_experiment(EXPERIMENT, artifact_location=artifact_root.as_uri())
        mlflow.set_experiment(EXPERIMENT)

    def log_run(
        self, name: str, params: dict[str, Any], metrics: dict[str, float], folder: Path
    ) -> None:
        with self.mlflow.start_run(run_name=name):
            self.mlflow.log_params({k: str(v)[:500] for k, v in params.items()})
            self.mlflow.log_metrics(metrics)
            for path in sorted(folder.glob("*.json*")):
                self.mlflow.log_artifact(str(path))


def flat_metrics(metrics: dict[str, Any]) -> dict[str, float]:
    """Headline numbers per source, with and without the abstention policy."""
    out: dict[str, float] = {}
    for source, block in metrics.get("by_source", {}).items():
        for variant in ("no_policy", "policy"):
            for name in HEADLINE:
                value = block[variant].get(name)
                if value is not None:
                    out[f"{source}.{variant}.{name}"] = float(value)
    return out


def flat_params(header: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in header.items():
        if isinstance(value, dict):
            for k, v in value.items():
                out[f"{key}.{k}"] = v
        else:
            out[key] = value
    return out
