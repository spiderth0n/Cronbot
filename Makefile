PY ?= python3
VENV ?= .venv
BIN := $(VENV)/bin

.PHONY: help install test lint run demo clean

help:  ## show this help
	@grep -E '^[a-z]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-9s %s\n", $$1, $$2}'

install:  ## create .venv and install cronbot with dev tools
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -q -e ".[dev]"

test:  ## run the offline test suite and lint
	$(BIN)/ruff check .
	$(BIN)/pytest -q

lint:  ## ruff only
	$(BIN)/ruff check .

run:  ## run due jobs, build the dashboard and serve it on http://localhost:8000
	$(BIN)/cronbot run
	$(BIN)/cronbot site --out site --serve 8000

demo:  ## run every job once into demo-data/ (needs internet) and build demo-site/
	$(BIN)/cronbot --data demo-data run --all
	$(BIN)/cronbot --data demo-data status
	$(BIN)/cronbot --data demo-data site --out demo-site
	@echo "Open demo-site/index.html through a web server: cd demo-site && python3 -m http.server 8000"

clean:  ## remove build and demo output
	rm -rf site demo-site demo-data dist build *.egg-info src/*.egg-info .pytest_cache .ruff_cache
