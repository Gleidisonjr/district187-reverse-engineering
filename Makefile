# District 187 RE - developer Makefile
# Uses python -m to stay portable across Windows (py launcher / venv) and *nix.

PYTHON ?= python
PIP    ?= $(PYTHON) -m pip
PYTEST ?= $(PYTHON) -m pytest
RUFF   ?= $(PYTHON) -m ruff
MYPY   ?= $(PYTHON) -m mypy

.PHONY: help install-dev test test-all test-unit test-integration test-protocol \
        test-capture test-e2e coverage validate lint lint-fix typecheck clean

help:
	@echo "District 187 RE - available targets:"
	@echo "  install-dev       Install dev / test dependencies"
	@echo "  test              Run default suite (skip slow + e2e)"
	@echo "  test-all          Run every test"
	@echo "  test-unit         Run tests/unit"
	@echo "  test-integration  Run tests/integration"
	@echo "  test-protocol     Run tests/protocol"
	@echo "  test-capture      Run tests/capture"
	@echo "  test-e2e          Run tests/e2e"
	@echo "  coverage          Run suite with coverage (HTML + term)"
	@echo "  validate          Offline validation (schema+coverage+strdb+badges)"
	@echo "  lint              ruff check"
	@echo "  lint-fix          ruff check --fix"
	@echo "  typecheck         mypy scripts"
	@echo "  clean             Remove caches, htmlcov, __pycache__"

install-dev:
	$(PIP) install -r requirements-dev.txt

test:
	$(PYTEST) -m "not slow and not e2e"

test-all:
	$(PYTEST)

test-unit:
	$(PYTEST) tests/unit -v

test-integration:
	$(PYTEST) tests/integration -v

test-protocol:
	$(PYTEST) tests/protocol -v

test-capture:
	$(PYTEST) tests/capture -v

test-e2e:
	$(PYTEST) tests/e2e -v

coverage:
	$(PYTEST) --cov --cov-report=html --cov-report=term

validate:
	$(PYTHON) scripts/d187_validate_offline.py --verbose

lint:
	$(RUFF) check scripts tests

lint-fix:
	$(RUFF) check --fix scripts tests

typecheck:
	$(MYPY) scripts

clean:
	-$(PYTHON) -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in [pathlib.Path('.pytest_cache'), pathlib.Path('htmlcov'), pathlib.Path('.mypy_cache'), pathlib.Path('.ruff_cache')]]"
	-$(PYTHON) -c "import pathlib; [p.unlink() for p in pathlib.Path('.').rglob('.coverage') if p.is_file()]"
	-$(PYTHON) -c "import pathlib, shutil; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('__pycache__')]"
