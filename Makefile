.PHONY: format
format:
	uv run ruff format

.PHONY: check
check:
	uv run ruff check

.PHONY: check_fix
check_fix:
	uv run ruff check --fix

.PHONY: lint
lint: format check_fix
	
.PHONY: mypy
mypy:
	uv run --locked --all-extras mypy \
		--config-file pyproject.toml \
		--package composeui-cad \
		--package tests \
		--show-traceback

# Tests import every backend and Playwright; static checks need their packages, not Chromium.
TYPECHECK_RUN = uv run --locked --group typecheck --group browser --all-extras

.PHONY: typecheck pyright pyrefly ty
typecheck: mypy pyright pyrefly ty

pyright:
	$(TYPECHECK_RUN) pyright

pyrefly:
	$(TYPECHECK_RUN) pyrefly check

ty:
	$(TYPECHECK_RUN) ty check


.PHONY: check
check: lint mypy translations

.PHONY: test
# in parallel, a worker per CPU (pytest-xdist)
test:
	QT_QPA_PLATFORM=offscreen uv run pytest tests -n auto --cov=src --cov-report=term-missing:skip-covered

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
