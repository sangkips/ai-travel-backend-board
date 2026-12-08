# Deploying SafeTrail

Things a staging or production deploy needs that `make dev` sets up for you. The api container runs `alembic upgrade head` on start, so most of these must be done **before** the first deploy that includes the migration named.

## Env files and commands live in `api/`

Since the monorepo move, the backend is in `api/`: its env files are `api/.env.dev`, `api/.env.staging`, `api/.env.prod` (copy from `api/.env.example`), and `make` targets run from the repo root (one Makefile for every app). On a machine set up before the move, move the existing files: `mv .env.dev .env.staging .env.prod api/` (whichever exist), then `make prod` (or `dev`, `staging`) from the root. Other whole-stack targets take the same environment: `make build env=prod`, `make logs env=prod`, `make moderator email=... env=prod`, `make migrate-up env=prod`; without `env=` they act on dev (the migration and moderator targets print which one before running). Migrations need the stack up; the fastapi entrypoint already runs `alembic upgrade head` on start, so run them by hand only once it is healthy. `make rebuild` deletes the database volumes and refuses to run unless `env=dev`.

On a fresh Postgres volume, [`api/docker/postgres-init/20_create_databases.sh`](../api/docker/postgres-init/20_create_databases.sh) creates the `travel_staging` and `travel_prod` databases (with PostGIS) next to `travel`. The names are fixed in `POSTGRES_MULTIPLE_DATABASES` in docker-compose.yml; point each env file's `DATABASE_URL` at its one. It runs only when the volume is first created; on an existing volume, create a missing one with `CREATE DATABASE travel_staging;` then `CREATE EXTENSION postgis;` inside it. The old gitignored `init-db.sh/` folder is no longer used and can be deleted. `POSTGRES_PASSWORD` in `api/.env.<env>` sets the Postgres password only when that volume is first created (compose reads it from there); on an existing volume, change it with `ALTER USER travel PASSWORD '...'` and update `DATABASE_URL` to match.

## Security fixes in the image

The api image installs Debian's pending security fixes in a layer that `make` rebuilds once a day (it passes the date as `SECURITY_FIXES_DATE`; CI does the same and also pulls the newest base image). `make` doesn't pull the base image, so before a deploy run `docker compose build --pull` (from the repo root) to pick up the newest `python:3.13-slim` as well.

## Postgres extensions

The database needs two extensions. Migrations create them with `CREATE EXTENSION IF NOT EXISTS`, which only works if the migration user may create extensions.

| Extension | Needed from | Used for |
|---|---|---|
| `postgis` | the start | Place locations, nearby search |
| `pg_trgm` | migration `a7c4e1f9b2d6` (slice 5) | Possible Duplicates: Place name similarity |

- **Self-hosted on the `postgis/postgis` image** (as in `docker-compose.yml`): both ship with the image, and the `travel` user owns the database, so nothing to do.
- **Managed Postgres** (RDS, Cloud SQL, Supabase, Neon…): both are widely supported (check your provider's list of extensions), but the migration user may lack the right to create them. If `alembic upgrade head` fails with `permission denied to create extension "pg_trgm"`, have an admin run this once in the app database, then redeploy:

  ```sql
  CREATE EXTENSION IF NOT EXISTS pg_trgm;
  ```

  Check with `SELECT extname FROM pg_extension;`.
- Downgrading past `a7c4e1f9b2d6` leaves `pg_trgm` installed on purpose; it may be used elsewhere.

## Index builds that block writes

Migration `a7c4e1f9b2d6` builds `idx_places_location_geography`. While it builds, inserts and updates on `places` wait (adding a Place, or a Review refreshing a Place's ratings); reads carry on. That takes milliseconds on a small table. If `places` has hundreds of thousands of rows, build the index by hand first so the migration finds it already there:

```sql
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_places_location_geography ON places USING gist ((location::geography));
```

and then deploy; the migration skips an index that already exists.

## Photo storage (Cloudflare R2)

See [ADR 0004](adr/0004-photos-on-r2-published-only-when-clean.md) and the settings in [`api/.env.example`](../api/.env.example).

- Two buckets: a private incoming bucket and a public bucket on a custom domain (`PHOTO_PUBLIC_BASE_URL`).
- All six storage settings are required; the app won't start without them.
- The web app uploads Photos straight from the browser to the incoming bucket, so that bucket needs a CORS rule (R2 dashboard → the bucket → Settings → CORS policy) allowing the web origin to PUT with a `Content-Type` header:

  ```json
  [{ "AllowedOrigins": ["https://app.example.com"], "AllowedMethods": ["PUT"], "AllowedHeaders": ["Content-Type"], "MaxAgeSeconds": 3600 }]
  ```

  Use the same origins as `CORS_ORIGINS`. The public bucket needs none: Photos load as plain images. The Android app doesn't need it either (CORS is a browser rule). Locally, the S3 stand-in already answers any origin.
- Give the incoming bucket a lifecycle rule that expires objects **under the `incoming/` prefix only** (for example after 30 days) so originals whose deletion failed don't pile up. Don't apply it to the whole bucket: Photos hidden by Reports wait under `hidden/` in the same bucket until a Moderator decides, however long that takes, and Photos the Automated Check Rejected are kept there for 30 days (the scheduler's daily `delete_expired_rejected_photos` removes them).
- Mind Cloudflare's cache on the public bucket's domain. Hiding a Photo moves its files out of the bucket, but a copy cached at Cloudflare's edge is still served until it expires. Keep the edge cache for `photos/*` and `thumbnails/*` short (a cache rule with an edge TTL of an hour or less), or don't cache them.

## Web origins (CORS)

Browsers may call the API only from the web origins listed in `CORS_ORIGINS` in `api/.env.<env>` (comma-separated, e.g. `https://app.example.com`). The same list decides which web origins may open live updates (GraphQL subscriptions over a WebSocket on `/graphql`): a page on any other origin is refused. A reverse proxy or load balancer in front of the API must pass WebSocket upgrades through on `/graphql` (`Upgrade` and `Connection` headers, and a read timeout longer than 30 seconds, the web app's keep-alive ping; a connection stays open while a visitor has the app open). Each `CORS_ORIGINS` entry must be an origin, `scheme://host[:port]` with no path: the API refuses to start otherwise, naming the entry. Empty, the default, allows none: fine locally, where the web dev server proxies to the API, but a deployed web app on its own domain needs its origin listed. Build that web app with `VITE_API_URL` set to the API's GraphQL URL (e.g. `VITE_API_URL=https://api.example.com/graphql make web-build`); unset, it calls `/graphql` on its own origin.

## Signing key

Staging and prod refuse to start unless `SECRET_KEY` in `api/.env.<env>` is at least 32 bytes and not a key published in this repo (the built-in default or `.env.example`'s placeholder): anyone knowing the key can sign access tokens for any user. Generate one with `openssl rand -hex 32`. Changing it signs everyone out.

## Moderation

`MODERATION_PROVIDER=fake` is refused in staging and prod. Set `MODERATION_PROVIDER` (`gemini`, or `openai` for OpenAI and OpenAI-compatible servers, with `MODERATION_BASE_URL` for the latter), `MODERATION_MODEL` and `MODERATION_API_KEY`. Gemini's free tier may train on inputs: use a paid key in production ([ADR 0002](adr/0002-automated-check-before-publish.md)), and check the same of any other provider.

Optionally set `MODERATION_SECOND_OPINION_MODEL` to a stronger model for second opinions on what the first can't decide, and `MODERATION_SECOND_OPINION_PROVIDER` (with its own `_MODEL`, `_API_KEY` and, for an OpenAI-compatible server, `_BASE_URL`) to ask another provider, or `MODERATION_SECOND_OPINION_BASE_URL` with its own model and key to ask another OpenAI-compatible server; unset, the same model looks again ([ADR 0006](adr/0006-the-automated-check-decides-what-it-can-and-keeps-its-reasons.md), [ADR 0007](adr/0007-the-automated-check-is-not-tied-to-one-ai-provider.md)). OpenAI-compatible requests use each model's default temperature (reasoning models refuse any other) and strict JSON schemas; a server that can't do strict schemas answers 400, logged as an unavailable check naming the model. The prompts were written against Gemini: try another provider on known Reviews and Photos in staging before production.

Optionally set `MODERATION_FALLBACKS=groq,cohere` (any order, either alone), with `GROQ_API_KEY`/`GROQ_MODEL` and `COHERE_API_KEY`/`COHERE_MODEL`: when a model can't be had, they are asked in turn instead of the check waiting to be tried again. Each needs its own key. `GROQ_MODEL` must be one Groq lists as supporting Structured Outputs (`json_schema`): others answer every request with a 400, logged as an unavailable check. Set `GROQ_STRICT_SCHEMA=true` only for a model with strict mode (e.g. gpt-oss); the rest follow the schema best-effort, and our parser checks each reply. A fallback model that can't read images fails on Photos, which then fall to the next one (or are tried again later): choose vision models to cover Photos ([ADR 0007](adr/0007-the-automated-check-is-not-tied-to-one-ai-provider.md)).

An empty value (`NAME=`), in an env file or the environment, means unset: the setting's default, or the env file's value if only the environment's is empty. To turn something off, remove it from the env file.

**Upgrading from `GEMINI_*` (once, per environment):** rename `GEMINI_MODEL` → `MODERATION_MODEL`, `GEMINI_API_KEY` → `MODERATION_API_KEY`, `GEMINI_SECOND_OPINION_MODEL` → `MODERATION_SECOND_OPINION_MODEL`. Until then the old names still work with `MODERATION_PROVIDER=gemini`.

## Moderators

There is no API for granting the Moderator permission. After the first deploy, make at least one:

```sh
make moderator email=someone@example.com env=prod   # docker compose, from the repo root
python -m src.commands.moderators someone@example.com   # anywhere the app's settings are loaded
```

Without a Moderator, Reported content and anything the Automated Check couldn't decide stays hidden.
