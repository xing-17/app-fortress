# Makefile for FinConnect Application
APP_NAME := $(shell grep '^name' pyproject.toml | head -1 | cut -d '"' -f2)
APP_ALIAS := 伽蓝
APP_VERS := $(shell grep '^version' pyproject.toml | head -1 | cut -d '"' -f2)
APP_PATH := $(abspath .)
TAG := [$(APP_NAME)@$(APP_ALIAS)]

# ==== Python environment ====
env:
	@echo "$(TAG) syncing .venv (pyproject.toml + uv.lock) ..."
	@command -v uv >/dev/null 2>&1 || curl -LsSf https://astral.sh/uv/install.sh | sh
	@uv sync --all-extras
	@echo "$(TAG) env setup OK ✅ "
	@echo "$(TAG) run with 'uv run <cmd>' or activate by 'source .venv/bin/activate'"

install:
	@echo "$(TAG) installing (uv.lock) ..."
	@uv sync --frozen --all-extras
	@echo "$(TAG) 'dependencies' installed ✅ "

upgrade:
	@echo "$(TAG) upgrading (pyproject.toml) ..."
	@uv lock --upgrade
	@uv sync --all-extras
	@echo "$(TAG) 'dependencies' upgraded ✅ "

clean:
	@rm -rf build dist *.egg-info
	@echo "$(TAG) 'build artifacts' cleaned ✅ "

	@rm -rf .pytest_cache
	@echo "$(TAG) 'pytest caches' cleaned ✅ "

	@rm -rf .ruff_cache
	@rm -rf .benchmarks
	@rm -rf .mypy_cache
	@echo "$(TAG) 'ruff/benchmarks caches' cleaned ✅ "

	@find . -type d -name "__pycache__" -exec rm -rf {} +
	@find . -type d -name ".DS_Store" -exec rm -rf {} +
	@find . -type f -name "*.pyc" -delete
	@find . -type f -name "*.pyo" -delete
	@echo "$(TAG) 'python caches' cleaned ✅ "

lint:
	@uv run ruff format .
	@uv run ruff check . --fix
	@uv run ruff check .
	@echo "$(TAG) 'library' lint checked ✅"

start:
	@echo "$(TAG) starting node ..."
	@uv run fortress up
	@echo "$(TAG) node started ✅ "
