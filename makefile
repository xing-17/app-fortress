# Makefile for Fortress (伽蓝)
APP_NAME := $(shell grep '^name' pyproject.toml | head -1 | cut -d '"' -f2)
APP_ALIAS := 伽蓝
APP_VERS := $(shell grep '^version' pyproject.toml | head -1 | cut -d '"' -f2)
APP_PATH := $(abspath .)
TAG := [$(APP_NAME)@$(APP_ALIAS)]

# ==== Packaging ====
# ARCH: x86_64 | aarch64, the target runtime (not this machine)
ARCH ?= x86_64
# glibc floor of the target: numpy/pyarrow wheels need 2_28, older runtimes (AL2, glibc 2.26) can't load them
MANYLINUX ?= manylinux_2_28
# Python of the target runtime (FC python3.12, Lambda, Glue 5.0 is 3.11)
PYTHON_VERSION ?= 3.12
# Compute bundle: the datasets of one source to one cloud, no node or hosts
BUNDLE_EXTRAS ?= p_aliyun s_tushare
IMAGE_EXTRAS ?= p_aliyun p_aws s_tushare s_rba s_abs node mcphost webhost
IMAGE ?= $(APP_NAME)
DOCKER_PLATFORM := linux/$(if $(filter aarch64,$(ARCH)),arm64,amd64)

.PHONY: build bundle bundle-deps bundle-code image up setup restart status logs mac-install mac-uninstall mac-status

# $(call export_requirements,<extras>,<out>)
define export_requirements
@mkdir -p build
@uv export --frozen --no-hashes --no-emit-project $(foreach e,$(1),--extra $(e)) -o $(2) >/dev/null
endef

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

# ==== Run ====
# up runs in the foreground as yourself; the always-on service is setup / restart / status / logs
up:
	@[ "$$(id -u)" -ne 0 ] || { echo "$(TAG) refusing to run as root, run 'make up' as a normal user" >&2; exit 1; }
	@echo "$(TAG) starting services ..."
	@uv run fortress start

# ==== Service on a Linux machine (systemd); setup and restart need root ====
# Env for setup: EXTRAS (uv extras, default all but dev), CLOUDFLARED_TOKEN (skips cloudflared when unset)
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

mac-status:
	@bash deploy/mac/launchagent.sh status

# ==== Packaging ====
build:
	@rm -rf dist build *.egg-info
	@uv build --wheel --out-dir dist
	@echo "$(TAG) wheel built: $$(ls dist/*.whl) ✅ "

# Two zips for FC / Lambda: the locked deps as a layer (big, changes with uv.lock) and the app (small, changes with
# every commit), so only the part that changed is uploaded again; the code first, `build` wipes build/
bundle: bundle-code bundle-deps

# Layer of the locked deps resolved for the target platform, under python/ where the layers of FC and Lambda are read
bundle-deps:
	@rm -rf build/bundle/deps
	$(call export_requirements,$(BUNDLE_EXTRAS),build/requirements.bundle.txt)
	@uv pip install --quiet --target build/bundle/deps/python --python-version $(PYTHON_VERSION) \
		--python-platform $(ARCH)-$(MANYLINUX) --no-deps -r build/requirements.bundle.txt
	@# sdist-only packages (alibabacloud-tea) are built here, so refuse anything compiled for this machine
	@if find build/bundle/deps \( -name "*darwin*" -o -name "*.dylib" \) | grep -q .; then \
		echo "$(TAG) bundle has native code built for macOS, pin a wheel for it" >&2; exit 1; fi
	@find build/bundle/deps -type d -name "__pycache__" -exec rm -rf {} +
	@rm -f build/$(APP_NAME)-deps-$(ARCH).zip
	@cd build/bundle/deps && zip -qr ../../$(APP_NAME)-deps-$(ARCH).zip python
	@echo "$(TAG) deps layer: build/$(APP_NAME)-deps-$(ARCH).zip, $$(du -sh build/bundle/deps | cut -f1) unpacked (extras: $(BUNDLE_EXTRAS), python $(PYTHON_VERSION)) ✅ "

# The app alone, at the root of the zip
bundle-code: build
	@rm -rf build/bundle/code
	@mkdir -p build/bundle/code
	@unzip -q dist/*.whl -x '*.dist-info/*' -d build/bundle/code
	@rm -f build/$(APP_NAME)-code-$(APP_VERS).zip
	@cd build/bundle/code && zip -qr ../../$(APP_NAME)-code-$(APP_VERS).zip .
	@echo "$(TAG) code: build/$(APP_NAME)-code-$(APP_VERS).zip, $$(du -sh build/bundle/code | cut -f1) unpacked ✅ "

image: build
	$(call export_requirements,$(IMAGE_EXTRAS),build/requirements.image.txt)
	@docker build --platform $(DOCKER_PLATFORM) -t $(IMAGE):$(APP_VERS) -t $(IMAGE):latest .
	@echo "$(TAG) image: $(IMAGE):$(APP_VERS) $(DOCKER_PLATFORM) (extras: $(IMAGE_EXTRAS)) ✅ "
