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

.PHONY: help env install up down schema fetch load releases status dbt-deps dbt-seed dbt-build dbt-docs seeds-insee geo-communes map checks checks-list checks-validate checks-catalog lint-sql fixtures test-fixtures test test-db psql pipeline clean-work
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

dbt-deps: ## Install dbt packages (dbt_utils)
	$(RUN) $(DBT) deps $(DBT_ARGS)

dbt-seed: ## Load dbt/seeds/*.csv into schema seeds
	$(RUN) $(DBT) seed $(DBT_ARGS)

dbt-build: dbt-deps ## Seeds, models and tests: raw -> staging -> ref (about 8 min nationally for 2 releases)
	$(RUN) $(DBT) build $(DBT_ARGS)

seeds-insee: ## Rebuild the INSEE seeds (density grid, commune passage) from insee.fr
	$(PY) -m radioref_qod.cli seeds insee

geo-communes: ## Load geo.commune (commune contours COG 2026, for DAT_005)
	$(PY) -m radioref_qod.cli geo communes

map: ## Map of one site to check its sectors (STA=0292750008 [RELEASE=YYYY-MM-DD])
	@test -n "$(STA)" || { echo "usage: make map STA=<station id>"; exit 1; }
	$(PY) -m radioref_qod.cli map site $(STA) $(if $(filter latest,$(RELEASE)),,--release $(RELEASE))

checks: ## Run the QoD checks (RELEASE=latest|YYYY-MM-DD [FAMILY=data|radio] [ONLY=RAD_003])
	$(PY) -m radioref_qod.cli checks run $(if $(filter latest,$(RELEASE)),,--release $(RELEASE)) \
		$(if $(FAMILY),--family $(FAMILY)) $(foreach c,$(ONLY),--only $(c))

checks-list: ## List the checks in sql/checks
	$(PY) -m radioref_qod.cli checks list

checks-validate: ## Validate the check headers (no database)
	$(PY) -m radioref_qod.cli checks validate

checks-catalog: ## Regenerate docs/checks_catalog.md from the check headers
	$(PY) -m radioref_qod.cli checks catalog

lint-sql: ## Lint the check SQL with sqlfluff (sql/checks and the example check)
	.venv/bin/sqlfluff lint sql/checks tests/checks

dbt-docs: ## Generate dbt docs (dbt/target/index.html)
	$(RUN) $(DBT) docs generate $(DBT_ARGS)

# Fixture network (tests/fixtures/network.py) through the real pipeline, in its own
# database (decision D013): generate the release, load it, build the model, run the checks.
FIXTURE_DB  ?= radioref_fixtures
FIXTURE_DIR := tests/fixtures/build
FIX := PGDATABASE=$(FIXTURE_DB) RADIOREF_DATA_DIR=$(FIXTURE_DIR)
fixtures: ## Build the fixture database and run the checks on it (FIXTURE_DB=radioref_fixtures)
	@$(RUN) psql -X -d postgres -tAc "select 1 from pg_database where datname = '$(FIXTURE_DB)'" | grep -q 1 \
		|| $(RUN) createdb $(FIXTURE_DB)
	@for f in sql/schema/*.sql; do $(FIX) PGOPTIONS='-c client_min_messages=warning' $(RUN) psql -X -q -v ON_ERROR_STOP=1 -f $$f || exit 1; done
	$(PY) -m tests.fixtures.build $(FIXTURE_DIR)
	$(FIX) scripts/load_release.sh --release 2026-10-31 --force
	$(FIX) $(RUN) $(DBT) deps $(DBT_ARGS) --quiet
	$(FIX) $(RUN) $(DBT) build $(DBT_ARGS)
	PGDATABASE=$(FIXTURE_DB) $(PY) -m radioref_qod.cli geo communes --departements 22,29,35,56
	$(FIX) $(PY) -m radioref_qod.cli checks run --release 2026-10-31 || true

test-fixtures: ## Score the checks on the fixtures: expected hits, decoys, precision/recall
	$(FIX) $(PY) -m pytest -m fixtures

test: ## Unit tests (no database needed)
	$(PY) -m pytest -m "not db and not fixtures"

test-db: ## Integration tests against the local database
	$(PY) -m pytest -m db

psql: ## Open psql on the project database
	$(RUN) psql -X

pipeline: up schema fetch load dbt-build geo-communes checks ## End to end from an empty database: fetch -> load -> radio model -> checks

clean-work: ## Remove unzipped work files (waits for no fetch or load to be running)
	scripts/clean_work.sh
