# SafeTrail: every command for every app, run from the repo root.
#
#   Whole stack  dev, staging, prod, up, down, ps, logs, build, rebuild   (docker-compose.yml; env=dev|staging|prod;
#                the API on SAFETRAIL_API_PORT, 8000 unless set: see below)
#   Every app    test, lint, format, format-check, check-all, sync        (each app's own version)
#   Per app      api-*, web-*  (later android-*)
#   API ops      dev-buckets (inside the running s3); moderator, migrate-* (one-off container, env=)
#
# Env files live in api/ (api/.env.dev, api/.env.staging, api/.env.prod).

.PHONY: dev staging prod up down ps logs build rebuild \
	test lint format format-check check-all sync \
	api-run api-test api-lint api-format api-format-check api-check-all api-sync api-install api-schema \
	web-sync web-dev web-codegen web-test web-e2e web-check-all web-format web-build \
	dev-buckets moderator \
	migrate-create migrate-up migrate-down migrate-history migrate-current migrate-heads migrate-stamp migrate-reset \
	migrate-create-env migrate-up-env migrate-down-env migrate-history-env

# ── Whole stack (API, worker, scheduler, Postgres, Valkey, S3 stand-in) ─────
# Which environment the stack runs as: make up env=staging. Its settings come from api/.env.<env>,
# passed to compose twice: --env-file for ${...} values in docker-compose.yml (e.g. POSTGRES_PASSWORD),
# ENV_FILE for the app containers.
env ?= dev
# The host port the API is published on, and that `make web-dev` proxies to, if 8000 is taken. From the
# command line or shell (make dev SAFETRAIL_API_PORT=8001), else a SAFETRAIL_API_PORT= line in api/.env.$(env)
# (set it once there), else 8000. Every compose target uses the same value, so none moves the API back.
SAFETRAIL_API_PORT ?= $(shell sed -n 's/^SAFETRAIL_API_PORT=\([0-9]*\).*/\1/p' api/.env.$(env) 2>/dev/null)
override SAFETRAIL_API_PORT := $(or $(SAFETRAIL_API_PORT),8000)
# (--env-file only if the file exists, so ps/logs/down/exec still work without it.)
COMPOSE = SAFETRAIL_API_PORT=$(SAFETRAIL_API_PORT) SECURITY_FIXES_DATE=$(shell date -u +%F) ENVIRONMENT=$(env) ENV_FILE=api/.env.$(env) docker compose $(if $(wildcard api/.env.$(env)),--env-file api/.env.$(env))

dev:
	$(MAKE) up env=dev

staging:
	$(MAKE) up env=staging

prod:
	$(MAKE) up env=prod

up:
	$(COMPOSE) up -d

down:
	$(COMPOSE) down

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs fastapi --tail=15

build:
	$(COMPOSE) up --build -d

# Wipes the database and other volumes: dev only.
rebuild:
	@if [ "$(env)" != "dev" ]; then echo "rebuild deletes the database volumes; it only runs with env=dev"; exit 1; fi
	$(COMPOSE) down -v
	$(COMPOSE) pull
	$(COMPOSE) up --build -d

# ── Every app (add web-* / android-* prerequisites as those apps arrive) ────
test: api-test web-test

lint: api-lint web-check-all

format: api-format web-format

format-check: api-format-check web-check-all

check-all: api-check-all web-check-all

sync: api-sync web-sync

# ── API (api/) ──────────────────────────────────────────────────────────────
api-run:
	cd api && uv run fastapi dev src/main.py

api-test:
	cd api && uv run pytest

api-lint:
	cd api && uv run ruff check .

api-format:
	cd api && uv run ruff format .

api-format-check:
	cd api && uv run ruff format --check .

api-check-all:
	cd api && uv run ruff check . && uv run ruff format --check . && uv run pyright

# The GraphQL schema the clients generate their types from (committed; a test fails if it's out of date).
api-schema:
	cd api && uv run python -m src.commands.export_schema > schema.graphql.tmp && mv schema.graphql.tmp schema.graphql

api-sync:
	cd api && uv venv --clear && uv pip install -r requirements-dev.txt

api-install:
	cd api && uv pip install -r requirements-dev.txt

# ── Web (web/) ──────────────────────────────────────────────────────────────
web-sync:
	cd web && npm ci && npx playwright install chromium && npm run codegen

# The dev server on :5173, proxying /graphql to the API from `make dev` (on SAFETRAIL_API_PORT).
# (SAFETRAIL_API_URL, if you set it yourself, points it at an API elsewhere instead.)
SAFETRAIL_API_URL ?= http://localhost:$(SAFETRAIL_API_PORT)
web-dev:
	cd web && SAFETRAIL_API_URL=$(SAFETRAIL_API_URL) npm run dev

# TypeScript types for the app's GraphQL operations, from api/schema.graphql.
web-codegen:
	cd web && npm run codegen

web-test:
	cd web && npm run codegen && npm test

web-check-all:
	cd web && npm run codegen && npm run typecheck && npm run lint && npm run format:check

web-format:
	cd web && npm run format

web-build:
	cd web && npm run codegen && npm run build

# Browser tests against their own API stack (compose project safetrail-e2e, own volumes, API on :18000, S3 on
# :18333, with the worker screening Photos), removed afterwards so runs never touch `make dev` data. The photo
# buckets are created once S3's filer answers (it starts a moment after the container). The tests get the compose
# command as E2E_COMPOSE, to make a Moderator in the stack.
WEB_E2E = ENVIRONMENT=dev ENV_FILE=web/e2e/api.env docker compose -p safetrail-e2e -f docker-compose.yml -f web/e2e/compose.e2e.yml
web-e2e:
	$(WEB_E2E) up -d --build --wait fastapi s3 worker \
		&& for b in safetrail-incoming safetrail-photos; do \
			for try in $$(seq 1 30); do \
				echo "s3.bucket.create -name $$b" | $(WEB_E2E) exec -T s3 weed shell >/dev/null 2>&1; \
				echo "s3.bucket.list" | $(WEB_E2E) exec -T s3 weed shell 2>/dev/null | grep -q "$$b" && break; \
				sleep 1; \
			done; \
		done \
		&& echo "s3.bucket.list" | $(WEB_E2E) exec -T s3 weed shell 2>/dev/null | grep -c safetrail- | grep -qx 2 \
		&& (cd web && npm run codegen && E2E_COMPOSE='$(WEB_E2E)' npx playwright test); \
		status=$$?; $(WEB_E2E) down -v; exit $$status

# Create the photo buckets in the local S3 stand-in (docker compose service `s3`).
dev-buckets:
	for b in safetrail-incoming safetrail-photos; do echo "s3.bucket.create -name $$b" | $(COMPOSE) exec -T s3 weed shell; done

# Grant the Moderator permission (there is no API for it): make moderator email=someone@example.com env=prod
# (one-off container from api/.env.$(env), like the migrations, so env picks the database)
moderator:
	@echo ">> moderator for env=$(env) (api/.env.$(env))"
	$(COMPOSE) run --rm --no-deps -T --entrypoint uv fastapi run python -m src.commands.moderators "$(email)"

# Alembic migrations for env (default dev): make migrate-up env=staging.
# Each runs in a one-off container started from api/.env.$(env), not inside the running one: that one
# carries the environment it was started with, so `exec` would migrate its database, whatever env says.
# The stack must be up (Postgres reachable); after `make <env>`, wait until fastapi is healthy, since its
# entrypoint runs `alembic upgrade head` too.
ALEMBIC = @echo ">> alembic for env=$(env) (api/.env.$(env))" && $(COMPOSE) run --rm --no-deps -T --entrypoint uv fastapi run alembic

migrate-create:
	$(ALEMBIC) revision --autogenerate -m "$(msg)"

migrate-up:
	$(ALEMBIC) upgrade head

migrate-down:
	$(ALEMBIC) downgrade -1

migrate-history:
	$(ALEMBIC) history

migrate-current:
	$(ALEMBIC) current

migrate-heads:
	$(ALEMBIC) heads

migrate-stamp:
	$(ALEMBIC) stamp $(rev)

migrate-reset:
	$(ALEMBIC) stamp base

# Older names, kept working: make migrate-up-env env=staging is make migrate-up env=staging.
migrate-create-env: migrate-create
migrate-up-env: migrate-up
migrate-down-env: migrate-down
migrate-history-env: migrate-history
