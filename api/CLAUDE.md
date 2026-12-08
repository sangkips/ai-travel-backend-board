# CLAUDE.md — api/

The backend of the SafeTrail monorepo. `make` targets run from the repo root; direct tool commands below (`uv run …`, `docker run … $PWD/docker/…`) run from `api/`. Shared files live at the repo root: `../GLOSSARY.md`, `../docs/adr/`, `../docs/deployment.md`, and `../docker-compose.yml` (which builds this folder).

SafeTrail: a map of tourist Places where visitors post Reviews (ratings + Photos) with safety as the headline signal. FastAPI + Strawberry GraphQL, async SQLAlchemy on PostGIS, Valkey.

## Domain language

`../GLOSSARY.md` is the source of truth for domain terms (Place, Review, Aspect, Safety Label, Moderation Status…); name code, tests, and API fields with its words. Decisions that look surprising are recorded in `../docs/adr/`; read the relevant ADR before changing place nesting or moderation.

## Commands

The root `Makefile` (`../Makefile`) is canonical and runs from the repo root; the API's targets are prefixed `api-` and `cd` into `api/`. There is no `pyproject.toml`: runtime dependencies live in `requirements.txt` (all the Docker image installs) and test/CI tools in `requirements-dev.txt` (which includes it), installed with `make api-sync` (`uv venv --clear && uv pip install -r requirements-dev.txt`, matching CI). Full CI-equivalent gate: `make api-check-all` then `make api-test`. Running tools directly (`uv run pytest`, `alembic`) happens from `api/`.

Tests need a real PostGIS + Valkey; without them the DB fixtures `skip`, so a "passing" run with skips proves nothing. Locally, run throwaway containers and point the env at them (same as CI):

```sh
docker run -d --rm --name st-test-pg -e POSTGRES_USER=travel -e POSTGRES_PASSWORD=travel -e POSTGRES_DB=travel -p 55432:5432 postgis/postgis:17-3.5-alpine
docker run -d --rm --name st-test-valkey -p 56379:6379 valkey/valkey:7.2-alpine
docker run -d --rm --name st-test-s3 -p 58333:8333 -v "$PWD/docker/seaweedfs-s3.json:/etc/s3.json:ro" chrislusf/seaweedfs:3.80 server -s3 -s3.config=/etc/s3.json -dir=/data
ENVIRONMENT=test DOCKER_ENV=false DATABASE_URL=postgresql+asyncpg://travel:travel@localhost:55432/travel VALKEY_URL=redis://localhost:56379/0 uv run pytest -rs
```

The S3 server stands in for Cloudflare R2; `tests/conftest.py` defaults the storage settings to it and creates the buckets. Tests build tables with `create_all`, which never alters an existing table: after changing a model, drop that table in the test database.

Tests share one session-wide event loop (`pytest.ini`) because the SQLAlchemy engine is a module global; per-test loops make later DB tests skip silently.

## Architecture

Layered request flow; keep each layer to its job:

```
GraphQL resolver (src/graphql/schema.py) or REST router (src/api/routers/)
  → service (src/services/)  → repository (src/repositories/)  → Postgres + Valkey
```

- **GraphQL is the primary API** (web and mobile clients). `schema.graphql` is the committed contract the clients generate types from: after changing the schema run `make api-schema` (from the repo root) and commit it; `tests/test_schema_contract.py` fails while it is stale. Browsers may call the API only from `CORS_ORIGINS`, which is also the GraphQL router's `allowed_origins` for subscriptions (WebSocket; `tests/test_cors.py`). New features are GraphQL-only; the REST place/review endpoints are frozen, and REST stays for auth, health, and anything awkward over GraphQL.
- Services hold business logic and return Pydantic schemas (`src/schemas/`); only repositories touch `AsyncSession` or Valkey. REST wiring goes in `src/api/dependencies.py`; GraphQL resolvers build services from `info.context`.
- Place aggregates (each Aspect's average and counted ratings, dominant tourism type) are denormalised onto `places` and recomputed by `PlaceRepository.refresh_aggregates` after each Review; every Aspect is counted by the same rules. `src/models/aspects.py` maps each Aspect to its columns, so adding an Aspect means a migration plus one enum value. The Safety Label is derived at read time by `compute_safety_label` in `src/schemas/places.py`.
- GraphQL resolves sibling fields concurrently on one request session; `SerializedAsyncSession` (`src/database.py`) queues its operations so that is safe without extra connections. Nested or list fields that query must batch through per-request DataLoaders (`src/graphql/loaders.py`); never one query per item.
- **Moderation** (`../docs/adr/0002`, `0003`): Reviews are created PENDING; one without text is approved at once, otherwise `src/worker.py` runs the Automated Check (`src/moderation/`, provider chosen by `MODERATION_PROVIDER`; tests replace it with the `checker` fixture). What it asks a model, and how replies are read, is the same for every provider (`prompts.py`, `ModelChecker`); a provider only adds an adapter that sends the request and reports its safety filter and outages (`adapter.py`, `gemini.py`; `../docs/adr/0007`). Only APPROVED reviews are public or count toward ratings, and approval (`ModerationService.approve`) is what refreshes aggregates, notifies the Discoverer, and fires live events. What the first check can't decide (Needs Review) gets a second opinion (`ContentChecker.second_opinion`, told the first reason) before it reaches a Moderator; both verdicts are applied in one transaction, and if the second can't be had the whole check is retried (logged as a warning). Text the check flags as accusing a named private person (`Verdict.accuses_named_person`) is never approved by it nor given a second opinion: a Moderator decides. Every Check Verdict that isn't a plain approval when posted is kept in `check_verdicts` (`ReviewRepository`/`PhotoRepository.add_check_verdict`, in the decision's transaction) and shown in the Moderator Queue (`../docs/adr/0006`). Worker tasks are idempotent; Postgres, not the queue, records what is owed.
- **Photos** (`../docs/adr/0004`): clients PUT to a presigned R2 URL, then confirm (or, if the PUT failed, `cancelPhotoUpload`, which deletes the Photo only while it is unconfirmed, so it can't be used to slip past the 10-Photo limit; unconfirmed ones are otherwise discarded after an hour). Every change to an unconfirmed Photo (confirm, reject at confirm, cancel, discard) is a conditional statement on "still unconfirmed", so they can't race. A PUT that lands after its Photo was cancelled leaves an original no row points to: the incoming bucket's lifecycle rule (`../docs/deployment.md`) removes it; `process_photo` strips EXIF, makes a thumbnail, runs the Automated Check on a downscaled copy of the cleaned image, and only then publishes it. A Photo is shown only when it and its Review are both Approved and its files are public (`files_at`, also `Photo.isPublished`), and its files are public only while its Review is (otherwise they wait privately under `hidden/`). Files never move inside a decision's transaction: a decision marks the Photos `files_due` and commits, then `PhotoService.sync_files` moves them to where `files_belong` says (recording `files_at`); a failed move stays due and the `sync_photo_files` sweeper retries it every minute. A Moderator may choose a Place's Cover Photo (`places.cover_photo_id`); `PhotoRepository.covers_of` prefers it while it is visible. Only `PhotoStorageRepository` talks to object storage.
- **Boundaries**: Moderators set a large Place's outline (`places.boundary`, a PostGIS polygon; `Place.boundary` returns its corners in order, through the `boundary` DataLoader); `suggestedParentPlaces` returns the Places whose Boundary covers a point, smallest first. Moderators may also move any Place (`setParentPlace`).
- **Reports and Moderators** (`../docs/adr/0005`): `ReportService` records Reports; at 3 open ones `ModerationService.hide` takes a Review down (it Needs Review and stops counting) or a Photo's files move to `hidden/` in the private bucket. Then the worker's look after Reports (`ReportService.look_after_reports`, `ContentChecker.after_reports`, told the Report reasons) may restore it, once per item (`restored_by_check_at`), Reject it, or leave it for a Moderator (its reason then says so, so a second run does nothing); its verdict is kept as an `AFTER_REPORTS` Check Verdict. It acts only if the open Reports are still the ones it was told about. The one exception to "Postgres records what is owed": the look is queued once and never swept, so a lost job or an outage leaves the item where it already is, in the Moderator Queue. `ModeratorService` serves the Moderator Queue and decisions, including overturning a Rejection by the Automated Check within `OVERTURN_WITHIN` (30 days; `rejected_by_check_at`): a Rejected Photo's cleaned files stay under `hidden/` meanwhile (`files_belong`), and Photos the check Rejected with their Review come back with it; the Moderator permission (`users.is_moderator`) is checked in the database on every call and granted only by `src/commands/moderators.py` (`make moderator email=...`). Authors are notified when their Review or Photo is Rejected, by the Automated Check or a Moderator; a Photo refused at confirm (empty or over 10 MB) is reported only in `confirmPhotoUpload`'s result, since the author is waiting for it.
- **Search** (`PlaceRepository.get_nearby`): every filter, including "inside a Parent Place" (a recursive CTE), is applied in one query, and the radius still applies, except that inside a Place, if nothing matches within the radius at all, the radius is dropped (large Places reach far beyond it). Distances use the `location::geography` GiST index. Possible Duplicates match names by `pg_trgm` similarity, among Places within 100 m or under the same Parent Place; the query only suggests, `createPlace` never refuses.
- Real-time events (`src/events.py`) use Valkey pub/sub for GraphQL subscriptions: a new review for the Discoverer, and Safety Label changes for watchers. A WebSocket keeps one context (and session) while it's open, shared by every operation on it, so a subscription wraps each `yield` in `event_session(info.context)` (`src/graphql/context.py`): that event's fields get a session and loaders of their own, closed once it's sent or the subscription stops, and it holds no pooled connection between events (`tests/test_live_connections.py`; `tests/ws.py` drives the real `/graphql` WebSocket in the test loop). Build contexts with `make_context`: `GraphQLContext` is a Strawberry `BaseContext`, since the FastAPI router copies a plain dict context into a new dict and would drop the per-event lookup.

## Configuration

Photo storage settings: `STORAGE_ENDPOINT_URL`, `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY`, `PHOTO_INCOMING_BUCKET` (private), `PHOTO_PUBLIC_BUCKET`, `PHOTO_PUBLIC_BASE_URL`; Cloudflare R2 in production.

`SECRET_KEY` signs access tokens (HS256, PyJWT); staging and prod refuse to start unless it is at least 32 bytes and not a key published in the repo (`PUBLIC_SECRET_KEYS`: the default and `.env.example`'s placeholder); dev and test may use the default.

Moderation settings: `MODERATION_PROVIDER` (`fake` approves everything and is refused in staging/prod; `gemini` needs `GEMINI_API_KEY` and `GEMINI_MODEL`, a current model id from Google AI Studio; optional `GEMINI_SECOND_OPINION_MODEL` gives second opinions, default `GEMINI_MODEL`). Gemini's free tier may train on inputs: dev/staging only.

`src/settings.py` picks the env file from `ENVIRONMENT` (`dev|staging|prod|test` → `.env.<name>`, in `api/`, the working directory); env vars override it. When `DOCKER_ENV != "true"` it rewrites the docker hostnames `postgres`/`valkey` to `localhost`, so one env file works inside and outside compose. `STORAGE_ENDPOINT_URL` is not rewritten: upload URLs are signed for it, so it must be an address the client (a phone, in dev a LAN IP) can reach.

## Background worker

`docker compose` also runs `s3` (local R2 stand-in), `worker` (`taskiq worker src.worker:broker`) and exactly one `scheduler` (`taskiq scheduler src.worker:scheduler`): the Review and Photo sweepers and the Photo-files sweeper every minute, abandoned-upload cleanup hourly, the nightly rating refresh at 03:00, and at 04:43 the deletion of files kept for Photos the Automated Check Rejected over 30 days ago. Without a worker, Reviews with text stay Pending.

## Migrations

Alembic runs async against `settings.DATABASE_URL`; new model modules must be added to `src/models/__init__.py` or autogenerate won't see them. Migrations must preserve existing data (backfill before making a column `NOT NULL`). A migration that needs a Postgres extension or an operator step must be added to `../docs/deployment.md`. Verify with `alembic upgrade head`, `alembic check` (should report no new operations), and a downgrade/upgrade round trip. The `make migrate-*` targets take `env=` (default dev) and run in a one-off `fastapi` container started from `api/.env.<env>`, never by `exec` into the running one (whose environment would pick the database). The `fastapi` entrypoint also runs `alembic upgrade head` on start.

## Conventions

Ruff (`.ruff.toml`) enforces Google-style docstrings and line length 120; `B008` is allowed for FastAPI `Depends()` defaults. Pyright checks `src` and `tests`. Tests drive behaviour through public seams, not internals: the GraphQL API (`tests/gql.py` has helpers) and frozen REST shapes; worker tasks called directly (`tests/test_worker.py`, `tests/test_photo_worker.py`, with the `checker` fixture scripting the Automated Check); and provider adapters fed canned replies (`tests/test_gemini_checker.py`), never the real API.
