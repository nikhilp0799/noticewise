.DEFAULT_GOAL := help
.PHONY: help install lint format format-check typecheck test check landing-check doctor golden dataset repro clean

UV ?= uv

help: ## Show available targets
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-13s %s\n", $$1, $$2}'

install: ## Create .venv and install runtime + dev deps + all extras from uv.lock
	$(UV) sync --all-extras
	@echo "Git hooks are not installed by this target. Run 'uv run pre-commit install' yourself."

lint: ## Lint with ruff
	$(UV) run ruff check .

format: ## Apply ruff formatting and safe lint fixes
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

format-check: ## Fail if any file needs reformatting
	$(UV) run ruff format --check .

typecheck: ## mypy --strict on src (settings in pyproject.toml)
	$(UV) run mypy

test: ## Run tests with the coverage gate (fail_under in pyproject.toml)
	$(UV) run pytest --cov

check: lint format-check typecheck test ## Everything the Python CI job runs

landing-check: ## Landing page (web/landing): lint, types, licences, tests, build, end-to-end
	cd web/landing && npm run check

doctor: ## Report Python, OS/arch, accelerators and external tools
	$(UV) run noticewise doctor

golden: ## Regenerate tests/data/golden/ground_truth_s0_n5.jsonl (commit the result deliberately)
	$(UV) run noticewise data generate --n 5 --seed 0 --out data/synthetic/_golden --overwrite
	cp data/synthetic/_golden/ground_truth.jsonl tests/data/golden/ground_truth_s0_n5.jsonl

dataset: ## Build splits, train-only augmentation and questions (no DVC)
	$(UV) run noticewise data build-dataset

repro: ## Rebuild every changed data stage with DVC (local store only, never stages git)
	DVC_NO_ANALYTICS=1 $(UV) run --group dvc dvc repro

clean: ## Remove caches and build artefacts (keeps .venv)
	rm -rf .mypy_cache .ruff_cache .pytest_cache .hypothesis .coverage .coverage.* htmlcov coverage.xml build dist
	find . -path ./.venv -prune -o -type d -name __pycache__ -exec rm -rf {} +
	find . -path ./.venv -prune -o -type d -name '*.egg-info' -exec rm -rf {} +
