# download-occt, build-occt, and install-occt
include occt.mk

.PHONY: download-step-examples
download-step-examples:
	uv run python -m scripts.download_step_examples

# --experimental-custom-checks enables the checks that .clang-tidy defines.
CLANG_TIDY_ARGS = --quiet --experimental-custom-checks
CPP_FILES = $(wildcard cpp/*/*.cpp cpp/*/*.h tests/*.c tests/*.cpp tests/*.h)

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
	uv run python -m scripts.check_nolint $(CPP_FILES)
	cmake -S . -B build/lint -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DSKBUILD_PROJECT_NAME=composeui_cad \
		-DPython_EXECUTABLE="$$(uv run python -c 'import sys; print(sys.executable)')" \
		-Dnanobind_DIR="$$(uv run python -m nanobind --cmake_dir)" \
		-DOpenCASCADE_DIR="$(OCCT_INSTALL_PREFIX)/lib/cmake/opencascade"
	printf '%s\n' $(wildcard cpp/*/*.cpp) | \
		xargs -P 4 -n 1 uv run clang-tidy $(CLANG_TIDY_ARGS) -p build/lint
	uv run clang-tidy $(CLANG_TIDY_ARGS) $(wildcard tests/*.c) -- -std=c17
	uv run clang-tidy $(CLANG_TIDY_ARGS) $(wildcard tests/*.cpp) -- \
		-std=c++17 -DOCCT_LIBRARY='"libTKV3d.so"'

.PHONY: check_fix
check_fix:
	uv run ruff check --fix

.PHONY: lint
lint: format check_fix
	
.PHONY: mypy
mypy:
	uv run --locked --all-extras mypy

# Each one is strict. `pyproject.toml` lists the files that they read.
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

# Chromium, for the tests of the web view. BROWSER_ARGS=--with-deps also installs its system packages
BROWSER_ARGS ?=

.PHONY: install-browser
install-browser:
	uv run playwright install $(BROWSER_ARGS) --only-shell chromium

TEST_RUNNER ?= xvfb-run -a -s "-screen 0 1280x1024x24 +extension GLX"
PYTEST_ARGS ?=

.PHONY: test
test:
	$(TEST_RUNNER) env QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 \
		uv run python scripts/test_backends.py --occt "$(OCCT_INSTALL_PREFIX)" $(PYTEST_ARGS)

# the tests on X11, with C++ code that stops at its first memory error or invalid operation
.PHONY: test-memory-errors
test-memory-errors:
	$(TEST_RUNNER) env QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 \
		uv run python scripts/test_backends.py --occt "$(OCCT_INSTALL_PREFIX)" --sanitize \
		$(PYTEST_ARGS)

# compares the instructions of the main operations with those of the commit where the branch starts
MEASURE_ARGS ?=

.PHONY: measure
measure:
	$(TEST_RUNNER) env QT_QPA_PLATFORM=xcb LIBGL_ALWAYS_SOFTWARE=1 \
		uv run python -m scripts.measure --occt "$(OCCT_INSTALL_PREFIX)" $(MEASURE_ARGS)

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
