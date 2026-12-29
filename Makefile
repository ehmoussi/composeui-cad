.PHONY: download-occt
download-occt:
	@if [ -d vendors/occt/.git ]; then \
		if [ "$$(git -C vendors/occt rev-parse HEAD)" != "$$(git -C vendors/occt rev-parse 'refs/tags/V8_0_1^{}' 2>/dev/null)" ]; then \
			echo "vendors/occt is not checked out at OCCT V8_0_1; leaving it unchanged" >&2; \
			exit 1; \
		fi; \
		echo "OCCT V8_0_1 Git checkout already exists; archive SHA-256 verification was not performed"; \
	elif [ -f vendors/occt/.occt-archive-sha256 ] && \
		[ "$$(cat vendors/occt/.occt-archive-sha256)" = "0d6913eae4bcc09a3653ceced6dda1aec11c35a1513d4c06762c9b002092c68a" ]; then \
		echo "OCCT V8_0_1 was previously extracted from the SHA-256-verified archive"; \
	elif [ -e vendors/occt ]; then \
		echo "vendors/occt already exists; leaving it unchanged" >&2; \
		exit 1; \
	else \
		set -eu; \
		mkdir -p vendors; \
		tmp=$$(mktemp -d vendors/.occt-download.XXXXXX); \
		trap 'rm -rf "$$tmp"' EXIT HUP INT TERM; \
		curl -fL --retry 3 -o "$$tmp/occt.tar.gz" https://codeload.github.com/Open-Cascade-SAS/OCCT/tar.gz/refs/tags/V8_0_1; \
		echo "0d6913eae4bcc09a3653ceced6dda1aec11c35a1513d4c06762c9b002092c68a  $$tmp/occt.tar.gz" | sha256sum -c -; \
		mkdir "$$tmp/source"; \
		tar -xzf "$$tmp/occt.tar.gz" --strip-components=1 -C "$$tmp/source"; \
		echo "0d6913eae4bcc09a3653ceced6dda1aec11c35a1513d4c06762c9b002092c68a" > "$$tmp/source/.occt-archive-sha256"; \
		mv "$$tmp/source" vendors/occt; \
	fi

OCCT_BUILD_JOBS ?= 4
OCCT_INSTALL_PREFIX ?= $(CURDIR)/vendors/occt-egl-install
OCCT_INSTALL_RPATH ?= $$ORIGIN;$$ORIGIN/../lib

.PHONY: build-occt
build-occt: download-occt
	cmake -S vendors/occt -B build/occt-egl -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_RPATH='$(OCCT_INSTALL_RPATH)' $(OCCT_CMAKE_ARGS) -DUSE_XLIB=OFF -DCMAKE_INSTALL_PREFIX="$(OCCT_INSTALL_PREFIX)"
	cmake --build build/occt-egl --config Release --parallel $(OCCT_BUILD_JOBS)

.PHONY: install-occt
install-occt: build-occt
	cmake --install build/occt-egl --config Release

.PHONY: download-step-examples
download-step-examples:
	uv run python -m scripts.download_step_examples

CPP_FILES = $(wildcard src/*.cpp src/*.h tests/*.c tests/*.cpp tests/*.h)

.PHONY: format
format:
	uv run ruff format
	uv run clang-format -i $(CPP_FILES)

.PHONY: check check-python check-cpp
check: check-python check-cpp

check-python: mypy
	uv run ruff format --check
	uv run ruff check

# clang-tidy reads the compiler options of the extensions from the CMake configuration.
check-cpp:
	uv run clang-format --dry-run --Werror $(CPP_FILES)
	cmake -S . -B build/lint -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DSKBUILD_PROJECT_NAME=composeui_cad \
		-DPython_EXECUTABLE="$$(uv run python -c 'import sys; print(sys.executable)')" \
		-Dnanobind_DIR="$$(uv run python -m nanobind --cmake_dir)" \
		-DOpenCASCADE_DIR="$(OCCT_INSTALL_PREFIX)/lib/cmake/opencascade"
	uv run clang-tidy --quiet -p build/lint $(wildcard src/*.cpp)
	uv run clang-tidy --quiet $(wildcard tests/*.c) -- -std=c17
	uv run clang-tidy --quiet $(wildcard tests/*.cpp) -- \
		-std=c++17 -DOCCT_LIBRARY='"libTKV3d.so"'

.PHONY: check_fix
check_fix:
	uv run ruff check --fix

.PHONY: lint
lint: format check_fix
	
.PHONY: mypy
mypy:
	uv run --locked --all-extras mypy \
		--config-file pyproject.toml \
		--package composeui_cad \
		--package tests \
		--always-false=PYQT5 \
		--always-false=PYSIDE2 \
		--always-false=PYQT6 \
		--always-true=PYSIDE6 \
		--show-traceback

# Pyright and Pyrefly check the tests, as an editor does for a user of the package.
.PHONY: typecheck pyright pyrefly
typecheck: mypy pyright pyrefly

pyright:
	uv run --locked --all-extras pyright

pyrefly:
	uv run --locked --all-extras pyrefly check

# git's hooks of .githooks/ in this clone: a commit's branch and message follow AGENTS.md
.PHONY: hooks
hooks:
	git config core.hooksPath .githooks

TEST_RUNNER ?= xvfb-run -a -s "-screen 0 1280x1024x24 +extension GLX"
PYTEST_ARGS ?=

.PHONY: test
test:
	$(TEST_RUNNER) env QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 \
		uv run python scripts/test_backends.py --occt "$(OCCT_INSTALL_PREFIX)" $(PYTEST_ARGS)

# the documentation site; its API reference reads the installed extensions
.PHONY: docs
docs:
	uv run --locked --group docs --all-extras sphinx-build -W --keep-going -b html \
		docs docs/_build/html

# the images of docs/images, from the example app
.PHONY: screenshots
screenshots:
	$(TEST_RUNNER) env QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 \
		uv run --locked --all-extras python -m docs.screenshots

.PHONY: clean
clean:
	rm -rf `find . -name __pycache__`
	rm -f `find . -type f -name '*.py[co]'`
	rm -f `find . -type f -name '*~'`
	rm -f `find . -type f -name '.*~'`
	rm -rf .cache
	rm -rf .pytest_cache
	rm -rf .ruff_cache
	rm -rf htmlcov
	rm -rf *.egg-info
	rm -f .coverage
	rm -f .coverage.*
	rm -rf build
	rm -rf dist
	rm -rf site
	rm -rf docs/_build
	rm -rf coverage.xml

.PHONY: all
all: clean check test
