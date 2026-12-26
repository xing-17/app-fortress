# Makefile for Fortress (伽蓝)
APP_NAME := $(shell grep '^name' pyproject.toml | head -1 | cut -d '"' -f2)
APP_ALIAS := 伽蓝
APP_VERS := $(shell grep '^version' pyproject.toml | head -1 | cut -d '"' -f2)
APP_PATH := $(abspath .)
TAG := [$(APP_NAME)@$(APP_ALIAS)]

# ==== Packaging ====
# Python image of the Dockerfile, ARCH: x86_64 | aarch64 (not this machine)
ARCH ?= x86_64
IMAGE ?= $(APP_NAME)
DOCKER_PLATFORM := linux/$(if $(filter aarch64,$(ARCH)),arm64,amd64)

# The engine is private and the image build has no git credentials, 
# its locked commit is built here
ENGINE_SOURCE := $(shell sed -n 's|^source = { git = "\(https://github.com/xing-17/app-fortress-region.git\)\#\([0-9a-f]*\)" }|\1 \2|p' uv.lock)

.PHONY: env install upgrade clean lint test build dist image up setup restart status logs mac-install mac-uninstall mac-status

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
	@find . -type f -name ".DS_Store" -delete
	@find . -type f -name "*.pyc" -delete
	@find . -type f -name "*.pyo" -delete
	@echo "$(TAG) 'python caches' cleaned ✅ "

lint:
	@uv run ruff format .
	@uv run ruff check . --fix
	@uv run ruff check .
	@echo "$(TAG) 'library' lint checked ✅"

test:
	@uv run pytest -q

# ==== Run ====
# up runs in the foreground as yourself; the always-on service is setup / restart / status / logs
up:
	@[ "$$(id -u)" -ne 0 ] || { echo "$(TAG) refusing to run as root, run 'make up' as a normal user" >&2; exit 1; }
	@echo "$(TAG) starting services ..."
	@uv run fortress start

# ==== Service on a Linux machine (systemd); setup and restart need root ====
# Env for setup: CLOUDFLARED_TOKEN (skips cloudflared when unset)
setup:
	@bash deploy/setup.sh

restart:
	@bash deploy/restart.sh

status:
	@bash deploy/status.sh

logs:
	@journalctl -u fortress -f

# ==== Menu bar shell on this Mac (LaunchAgent, starts at login) ====
mac-install:
	@bash deploy/mac/launchagent.sh install

mac-uninstall:
	@bash deploy/mac/launchagent.sh uninstall

mac-reinstall:
	@bash deploy/mac/launchagent.sh uninstall

	@bash deploy/mac/launchagent.sh install

mac-status:
	@bash deploy/mac/launchagent.sh status

# ==== Packaging ====
build:
	@rm -rf dist build *.egg-info
	@uv build --wheel --out-dir dist
	@echo "$(TAG) wheel built: $$(ls dist/*.whl) ✅ "


# Everything the image and the scheduled compute are made of: both wheels and the locked requirements
dist: build
	@mkdir -p build
	@uv export --frozen --no-hashes --no-emit-project --no-emit-package app-fortress-region \
		-o build/requirements.image.txt >/dev/null
	@git clone -q $(word 1,$(ENGINE_SOURCE)) build/engine && git -C build/engine checkout -q $(word 2,$(ENGINE_SOURCE))
	@uv build --wheel --out-dir dist build/engine
	@echo "$(TAG) wheels and requirements: dist/ build/ ✅ "

image: dist
	@docker build --platform $(DOCKER_PLATFORM) -t $(IMAGE):$(APP_VERS) -t $(IMAGE):latest .
	@echo "$(TAG) image: $(IMAGE):$(APP_VERS) $(DOCKER_PLATFORM) ✅ "
