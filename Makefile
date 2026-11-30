.DEFAULT_GOAL := help
.PHONY: help install lint format format-check typecheck test check doctor clean

UV ?= uv

help: ## Show available targets
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-13s %s\n", $$1, $$2}'

install: ## Create .venv and install runtime + dev dependencies from uv.lock
	$(UV) sync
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

check: lint format-check typecheck test ## Everything CI runs

doctor: ## Report Python, OS/arch, accelerators and external tools
	$(UV) run noticewise doctor

clean: ## Remove caches and build artefacts (keeps .venv)
	rm -rf .mypy_cache .ruff_cache .pytest_cache .hypothesis .coverage .coverage.* htmlcov coverage.xml build dist
	find . -path ./.venv -prune -o -type d -name __pycache__ -exec rm -rf {} +
	find . -path ./.venv -prune -o -type d -name '*.egg-info' -exec rm -rf {} +
