run:
	uv run fastapi dev src/main.py
# 	uv run uvicorn src.main:app --reload --port 8001


test:
	uv run pytest

# Create the photo buckets in the local S3 stand-in (docker compose service `s3`).
dev-buckets:
	for b in safetrail-incoming safetrail-photos; do echo "s3.bucket.create -name $$b" | docker compose exec -T s3 weed shell; done

# Grant the Moderator permission (there is no API for it): make moderator email=someone@example.com
moderator:
	docker compose exec fastapi uv run python -m src.commands.moderators "$(email)"

install:
	uv pip install -r requirements.txt

ps:
	docker compose ps

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs fastapi --tail=15

sync:
	uv venv --clear && uv pip install -r requirements.txt

build:
	docker compose up --build -d

rebuild:
	docker compose down -v
	docker compose pull
	ENVIRONMENT=dev ENV_FILE=api/.env.dev docker compose up --build -d

# Alembic migrations
migrate-create:
	docker compose exec fastapi uv run alembic revision --autogenerate -m "$(msg)"

migrate-up:
	docker compose exec fastapi uv run alembic upgrade head

migrate-down:
	docker compose exec fastapi uv run alembic downgrade -1

migrate-history:
	docker compose exec fastapi uv run alembic history

migrate-current:
	docker compose exec fastapi uv run alembic current

migrate-heads:
	docker compose exec fastapi uv run alembic heads

migrate-stamp:
	docker compose exec fastapi uv run alembic stamp $(rev)

migrate-reset:
	docker compose exec fastapi uv run alembic stamp base

# Environment-specific migrations
migrate-create-env:
	docker compose exec -e ENVIRONMENT=$(env) fastapi uv run alembic revision --autogenerate -m "$(msg)"

migrate-up-env:
	docker compose exec -e ENVIRONMENT=$(env) fastapi uv run alembic upgrade head

migrate-down-env:
	docker compose exec -e ENVIRONMENT=$(env) fastapi uv run alembic downgrade -1

migrate-history-env:
	docker compose exec -e ENVIRONMENT=$(env) fastapi uv run alembic history

# Code quality
lint:
	uv run ruff check .

format:
	uv run ruff format .

format-check:
	uv run ruff format --check .

check-all:
	uv run ruff check . && uv run ruff format --check . && uv run pyright


dev:
	ENVIRONMENT=dev ENV_FILE=api/.env.dev docker compose up -d

staging:
	ENVIRONMENT=staging ENV_FILE=api/.env.staging docker compose up -d

prod:
	ENVIRONMENT=prod ENV_FILE=api/.env.prod docker compose up -d


