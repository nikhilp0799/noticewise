# 0001 — Tooling for the Python codebase

- **Status:** accepted
- **Date:** 2026-11-29
- **Step:** 0 (environment setup)

## Context

noticewise will grow into many parts: a data generator, vision and speech pipelines,
retrieval, agents, an eval harness, serving backends and training jobs. Some run on an
Apple Silicon laptop, some on free NVIDIA notebooks, some in CI. The tooling has to:

- give the same dependency set on every machine and in CI;
- catch type and config mistakes before a long run starts, not halfway through it;
- keep personal data (SSNs, case numbers, phone numbers) out of logs from day one;
- stay light, so Step 0 does not pull in GPU stacks that later steps may not need.

## Decisions

| Concern | Choice | Why | Alternatives considered |
|---|---|---|---|
| Environments and locking | **uv**, `uv.lock` committed, `.python-version` = 3.12 | One fast tool for interpreters, venvs and a cross-platform lockfile; `uv sync --locked` makes CI fail if the lock is stale. | pip + pip-tools (slower, separate interpreter management), Poetry (slower resolver, its own non-standard metadata), conda (heavy; only useful later if a CUDA stack needs it). |
| Build backend | **hatchling**, `src/` layout | Standard PEP 621 metadata, no config needed beyond the package path. The `src/` layout means tests run against the installed package, not stray files in the repo root. | setuptools (more config), flat layout (import-from-cwd bugs). |
| Python versions | `requires-python >= 3.11`, CI on **3.11 and 3.12** | 3.11 brings `tomllib` and faster CPython; 3.12 is the dev default. ML wheels (torch, vLLM) lag behind new Python releases, so we do not target 3.13+ yet. | 3.12 only (would hide 3.11 breakage on hosted notebooks). |
| Lint and format | **ruff** (line length 100), lint + format | One tool replaces flake8, isort, pyupgrade, bandit-lite and black, and runs in milliseconds. Rule sets include `S` (security) and `PTH` (pathlib). | flake8 + black + isort (three tools, slower, more config). |
| Types | **mypy `--strict`** on `src/`, pydantic plugin | Config objects and tool-call schemas are the backbone of the agent system; strict typing catches wrong field names and `None` leaks early. The pydantic plugin types model constructors. | pyright (also good; mypy chosen for its pydantic plugin and CI familiarity). Tests are not type-checked strictly, to keep fixtures and parametrisation simple. |
| Tests | **pytest**, **pytest-cov** with an **80 % gate**, **hypothesis** | Property tests fit this project: "an SSN never survives redaction" or "a date is never altered" are properties, not examples. The coverage gate lives in `[tool.coverage.report]` so running one test file locally is not blocked by it; `make test` and CI apply it. | unittest (more boilerplate), no gate (coverage erodes silently). |
| Runtime config | **YAML validated by pydantic v2**, frozen, `extra="forbid"` | Every run parameter lives in YAML (README Step 0). Forbidding extra keys turns a typo like `redact_pii` → `redact_pi` into an error instead of a silently ignored, privacy-relevant setting. Frozen models stop code from mutating config mid-run. | dataclasses + manual checks (more code), Hydra (powerful, but heavy for now; can be revisited for training sweeps in Step 11). |
| CLI | **typer** + **rich** | Typed function signatures become the CLI; rich gives readable tables for `doctor`. | argparse (more boilerplate), click (typer is built on it). |
| Git hooks | **pre-commit**; ruff and mypy as *local* hooks via `uv run` | Local hooks use exactly the ruff/mypy versions in `uv.lock` and mypy sees the real installed dependencies; no second copy of versions to keep in sync. Hooks are installed by the developer (`uv run pre-commit install`), not by `make install`. | mirrors-mypy (needs `additional_dependencies` duplicated from pyproject). |
| CI | **GitHub Actions**, `astral-sh/setup-uv` pinned to an exact release | `setup-uv` stopped publishing floating major tags, so it is pinned to `v10.4.0`; `actions/checkout@v7` uses its maintained major tag. | — |

## PII redaction in logs

Logging goes through `noticewise.log.PIIRedactingFormatter`, which redacts the fully
formatted line (message, arguments and traceback). Emails, card numbers (Luhn-checked),
phone numbers, runs of 10+ digits and SSNs become `[EMAIL]`, `[CARD]`, `[PHONE]`, `[ID]` and
`[SSN]`. Dates and money amounts are kept, because they are what the letter is about and do
not identify a person alone.

Known gaps, accepted for now: 7-digit local phone numbers and IDs shorter than 9 digits are
not redacted, because widening the patterns starts eating dates and amounts. Step 7 revisits
this with real notice text.

## Consequences

- `make check` is the single local gate and mirrors CI.
- Heavy stacks (vision, speech, serving, training) are added by the steps that need them,
  probably as optional dependency groups, so a laptop install stays small.
- Changing lint rules, mypy strictness or the coverage gate needs a new decision record.
