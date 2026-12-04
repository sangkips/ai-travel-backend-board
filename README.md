# SafeTrail

A map of tourist destinations where visitors share photos and rate what a Place is really like, with safety as the headline signal.

One repository for the whole product:

| Folder | What | Status |
|---|---|---|
| [`api/`](api/) | Backend: FastAPI + Strawberry GraphQL, async SQLAlchemy on PostGIS, Valkey, Taskiq worker, Cloudflare R2 for Photos | Built (six slices) |
| [`web/`](web/) | Web client: React + Vite + TypeScript, Tailwind + shadcn/ui, Apollo Client, MapLibre | W1 built ([`web/PLAN.md`](web/PLAN.md)) |
| [`android/`](android/) | Android app: Kotlin + Jetpack Compose, Apollo Kotlin | Planned |

Shared by all three:

- [`GLOSSARY.md`](GLOSSARY.md): the domain language (Place, Review, Aspect, Safety Label, Moderation Status…). Code, API fields and UI copy use its words.
- [`docs/adr/`](docs/adr/): decisions that look surprising, and why.
- [`docs/deployment.md`](docs/deployment.md): what a staging or production deploy needs.
- [`docker-compose.yml`](docker-compose.yml): the API with its Postgres, Valkey, S3 stand-in, worker and scheduler, for local development of any client.

## Running the backend locally

```sh
cp api/.env.example api/.env.dev   # fill it in; env files live in api/
make dev           # everything in docker-compose.yml; migrations run on start
make dev-buckets   # once: create the Photo buckets in the local S3 stand-in
```

GraphQL (the API the clients use) is then at `http://localhost:8000/graphql`, with GraphiQL in the browser. If port 8000 is taken, add `SAFETRAIL_API_PORT=8001` (any free port) to `api/.env.dev`: every `make` target, `make web-dev` included, then uses it. For a one-off run, pass it instead: `make dev SAFETRAIL_API_PORT=8001`. See [`api/README.md`](api/README.md) for tests, checks and migrations.

Every `make` target runs from the repo root (the one [`Makefile`](Makefile) covers all apps): whole-stack targets (`dev`, `down`, `logs`…), every-app targets (`test`, `check-all`, `sync`…), and per-app ones (`api-run`, `api-test`…; later `web-*`, `android-*`).

## CI

Each folder has its own workflow under `.github/workflows/`, run only when that folder changes: [`api.yml`](.github/workflows/api.yml) and [`web.yml`](.github/workflows/web.yml) today (the web browser tests run only from the Actions tab); `android.yml` arrives with its code. To save Actions minutes, workflows run once per change, on its PR into `develop` (not again on merge, nor for `main`), plus a weekly security rescan of `develop` and a manual run button.
