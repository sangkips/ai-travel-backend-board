# CLAUDE.md

SafeTrail: a map of tourist Places where visitors post Reviews (ratings + Photos) with safety as the headline signal. FastAPI + Strawberry GraphQL, async SQLAlchemy on PostGIS, Valkey.

## Domain language

`GLOSSARY.md` is the source of truth for domain terms (Place, Review, Aspect, Safety Label, Moderation Status…); name code, tests, and API fields with its words. Decisions that look surprising are recorded in `docs/adr/`; read the relevant ADR before changing place nesting or moderation.

## Commands

The `Makefile` is canonical. There is no `pyproject.toml`: dependencies live in `requirements.txt`, installed with `make sync` (`uv venv --clear && uv pip install -r requirements.txt`, matching CI). Full CI-equivalent gate: `make check-all` then `make test`.

Tests need a real PostGIS + Valkey; without them the DB fixtures `skip`, so a "passing" run with skips proves nothing. Locally, run throwaway containers and point the env at them (same as CI):

```sh
docker run -d --rm --name st-test-pg -e POSTGRES_USER=travel -e POSTGRES_PASSWORD=travel -e POSTGRES_DB=travel -p 55432:5432 postgis/postgis:17-3.5-alpine
docker run -d --rm --name st-test-valkey -p 56379:6379 valkey/valkey:7.2-alpine
ENVIRONMENT=test DOCKER_ENV=false DATABASE_URL=postgresql+asyncpg://travel:travel@localhost:55432/travel VALKEY_URL=redis://localhost:56379/0 uv run pytest -rs
```

Tests share one session-wide event loop (`pytest.ini`) because the SQLAlchemy engine is a module global; per-test loops make later DB tests skip silently.

## Architecture

Layered request flow; keep each layer to its job:

```
GraphQL resolver (src/graphql/schema.py) or REST router (src/api/routers/)
  → service (src/services/)  → repository (src/repositories/)  → Postgres + Valkey
```

- **GraphQL is the primary API** (mobile clients). New features are GraphQL-only; the REST place/review endpoints are frozen, and REST stays for auth, health, and anything awkward over GraphQL.
- Services hold business logic and return Pydantic schemas (`src/schemas/`); only repositories touch `AsyncSession` or Valkey. REST wiring goes in `src/api/dependencies.py`; GraphQL resolvers build services from `info.context`.
- Place aggregates (each Aspect's average and counted ratings, dominant tourism type) are denormalised onto `places` and recomputed by `PlaceRepository.refresh_aggregates` after each Review; every Aspect is counted by the same rules. `src/models/aspects.py` maps each Aspect to its columns, so adding an Aspect means a migration plus one enum value. The Safety Label is derived at read time by `compute_safety_label` in `src/schemas/places.py`.
- GraphQL resolves sibling fields concurrently on one request session; `SerializedAsyncSession` (`src/database.py`) queues its operations so that is safe without extra connections. Nested or list fields that query must batch through per-request DataLoaders (`src/graphql/loaders.py`); never one query per item.
- **Moderation** (`docs/adr/0002`, `0003`): Reviews are created PENDING; one without text is approved at once, otherwise `src/worker.py` runs the Automated Check (`src/moderation/`, provider chosen by `MODERATION_PROVIDER`; tests replace it with the `checker` fixture). Only APPROVED reviews are public or count toward ratings, and approval (`ModerationService.approve`) is what refreshes aggregates, notifies the Discoverer, and fires live events. Worker tasks are idempotent; Postgres, not the queue, records what is owed.
- Real-time events (`src/events.py`) use Valkey pub/sub for GraphQL subscriptions: a new review for the Discoverer, and Safety Label changes for watchers.

## Configuration

Moderation settings: `MODERATION_PROVIDER` (`fake` approves everything and is refused in staging/prod; `gemini` needs `GEMINI_API_KEY` and `GEMINI_MODEL`, a current model id from Google AI Studio). Gemini's free tier may train on inputs: dev/staging only.

`src/settings.py` picks the env file from `ENVIRONMENT` (`dev|staging|prod|test` → `.env.<name>`); env vars override it. When `DOCKER_ENV != "true"` it rewrites the docker hostnames `postgres`/`valkey` to `localhost`, so one env file works inside and outside compose.

## Background worker

`docker compose` also runs `worker` (`taskiq worker src.worker:broker`) and exactly one `scheduler` (`taskiq scheduler src.worker:scheduler`): the sweeper every minute and the nightly rating refresh at 03:00. Without a worker, Reviews with text stay Pending.

## Migrations

Alembic runs async against `settings.DATABASE_URL`; new model modules must be added to `src/models/__init__.py` or autogenerate won't see them. Migrations must preserve existing data (backfill before making a column `NOT NULL`). Verify with `alembic upgrade head`, `alembic check` (should report no new operations), and a downgrade/upgrade round trip. The `make migrate-*` targets run inside the docker `fastapi` container, whose entrypoint runs `alembic upgrade head` on start.

## Conventions

Ruff (`.ruff.toml`) enforces Google-style docstrings and line length 120; `B008` is allowed for FastAPI `Depends()` defaults. Pyright checks `src` and `tests`. Tests drive behaviour through public seams, not internals: the GraphQL API (`tests/gql.py` has helpers) and frozen REST shapes; worker tasks called directly (`tests/test_worker.py`, with the `checker` fixture scripting the Automated Check); and provider adapters fed canned replies (`tests/test_gemini_checker.py`), never the real API.
