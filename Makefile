PY ?= python3

.PHONY: check fmt lint type test demo

check: lint type test

demo:
	bash demo.sh

fmt:
	$(PY) -m ruff format src tests

lint:
	$(PY) -m ruff format --check src tests
	$(PY) -m ruff check src tests

type:
	$(PY) -m pyright

test:
	$(PY) -m pytest -q