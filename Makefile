SHELL := /bin/bash
.DEFAULT_GOAL := help

# Configuration: variables set in the environment win, then .env, then defaults
# (docs/decisions.md D006). .env is NOT included here: make would let it override the
# environment and would parse `$` and `#` in values. Commands that need the database
# settings run through scripts/env.sh; Python and docker compose read .env themselves.
RUN     := scripts/env.sh

UV      ?= uv
PY      := .venv/bin/python
DBT     := .venv/bin/dbt
DBT_ARGS := --project-dir dbt --profiles-dir dbt
# RELEASE=latest or an extract date, e.g. RELEASE=2026-10-31
RELEASE ?= latest
release_args = $(if $(filter latest,$(RELEASE)),--latest,--release $(RELEASE))

.PHONY: help env install up down schema fetch load releases status dbt-build dbt-docs test test-db psql pipeline clean-work
# Targets such as `pipeline` list steps that must run in order: never run them in parallel.
.NOTPARALLEL:

help: ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

env: .env ## Create .env from .env.example
.env:
	sed "s/^PGPASSWORD=.*/PGPASSWORD=$$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')/" .env.example > .env
	@echo "created .env with a random PGPASSWORD"

install: ## Create .venv with uv (package + dev + dbt)
	$(UV) sync

up: .env ## Start PostGIS and wait until healthy
	docker compose up -d --wait db

down: ## Stop PostGIS (data volume kept)
	docker compose down

schema: ## Apply sql/schema/*.sql (idempotent)
	@for f in sql/schema/*.sql; do echo "-- $$f"; $(RUN) psql -X -q -v ON_ERROR_STOP=1 -f $$f || exit 1; done

releases: ## List releases on data.gouv.fr and which are loaded
	$(PY) -m radioref_qod.cli releases

fetch: ## Download a release into data/archive (RELEASE=latest|YYYY-MM-DD)
	scripts/fetch_release.sh $(release_args)

load: ## Load an archived release into raw.* (RELEASE=latest|YYYY-MM-DD)
	scripts/load_release.sh $(release_args)

status: ## Show loaded releases and row counts
	$(PY) -m radioref_qod.cli status

dbt-build: ## dbt build (models + tests)
	$(RUN) $(DBT) build $(DBT_ARGS)

dbt-docs: ## Generate dbt docs (dbt/target/index.html)
	$(RUN) $(DBT) docs generate $(DBT_ARGS)

test: ## Unit tests (no database needed)
	$(PY) -m pytest -m "not db"

test-db: ## Integration tests against the local database
	$(PY) -m pytest -m db

psql: ## Open psql on the project database
	$(RUN) psql -X

pipeline: up schema fetch load dbt-build ## End to end from an empty database (so far: fetch -> load -> dbt build)

clean-work: ## Remove unzipped work files (waits for no fetch or load to be running)
	scripts/clean_work.sh
