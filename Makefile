# RoleRank — one entrypoint for everything.
# Zero-config rule: `make setup && make test` green on a fresh clone, no keys, no network.

PYTHON   ?= python3
VENV     ?= env
VENV_BIN := $(CURDIR)/apps/api/$(VENV)/bin
VENV_PY  := $(VENV_BIN)/python
VENV_PIP := $(VENV_BIN)/pip

.PHONY: help setup test lint api api-live web train report data drift ingest ingest-db clean

help:
	@echo "RoleRank make targets:"
	@echo "  setup    — install all python packages + web deps"
	@echo "  test     — run every test suite (core, api, ingestion, training, generator, web)"
	@echo "  lint     — ruff over libs/pipelines/apps/scripts"
	@echo "  api      — run the FastAPI service (fixture mode, no keys)"
	@echo "  api-live — run the API serving fixtures + the committed live snapshot (data/live/)"
	@echo "  web      — run the vite dev server (proxies /api to :8000)"
	@echo "  train    — run experiment + promotion gate (writes reports/ + models/)"
	@echo "  report   — print reports/metrics.json summary"
	@echo "  data     — regenerate deterministic fixtures (seed 42)"
	@echo "  drift    — PSI drift check fixture vs live corpus"
	@echo "  ingest   — one live ingestion pass (opt-in env vars; needs network)"
	@echo "  ingest-db — one live ingestion pass + Postgres upsert (JOBIQ_DATABASE_URL; Phase 5)"
	@echo "  clean    — remove caches and build artifacts"

setup:
	$(PYTHON) -m venv apps/api/$(VENV)
	$(VENV_PIP) install --upgrade pip
	$(VENV_PIP) install -e libs/rolerank-core -e pipelines/ingestion -e pipelines/training -e apps/api
	$(VENV_PIP) install ruff pytest pytest-asyncio httpx2
	cd apps/web && npm install

test:
	$(VENV_PY) -m pytest libs/rolerank-core/tests pipelines/ingestion/tests pipelines/training/tests apps/api/tests scripts/tests -q
	cd apps/web && npx vitest run

lint:
	$(VENV_BIN)/ruff check libs pipelines apps scripts

api:
	cd apps/api && $(VENV_BIN)/uvicorn app.main:app --reload

api-live:
	cd apps/api && ROLERANK_LIVE_SNAPSHOT=1 $(VENV_BIN)/uvicorn app.main:app --reload

web:
	cd apps/web && npx vite

train:
	$(VENV_PY) -m training.cli train --gate --data-dir data/fixtures

report:
	$(VENV_PY) -c "import json;d=json.load(open('reports/metrics.json'));[print(f'{m:12}', json.dumps(v)) for m,v in d['results'].items()]"

data:
	$(VENV_PY) scripts/generate_fixtures.py --out data/fixtures

drift:
	$(VENV_PY) -m training.cli drift

ingest:
	$(VENV_PY) -m ingestion.cli run --write-report reports/ingestion_runs

ingest-db:
	$(VENV_PY) -m ingestion.cli run --pg-sink --write-report reports/ingestion_runs

clean:
	find . -name __pycache__ -type d -prune -exec rm -rf {} \; 2>/dev/null || true
	rm -rf apps/web/dist apps/web/node_modules/.vite .ruff_cache .pytest_cache
