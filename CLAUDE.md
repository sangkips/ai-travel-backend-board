# CLAUDE.md

SafeTrail monorepo: `api/` (backend), `web/` (web client), `android/` (Android app). `api/CLAUDE.md` has the backend's architecture; its `make` targets run from the repo root, and only direct tool commands (`uv run …`, `alembic`) run from inside `api/`. `web/` and `android/` have no code yet; `web/PLAN.md` is the agreed web plan (stack, API contract, test seams, slices W1–W4); follow it, and update it when a decision changes. Each app gets its own CLAUDE.md when it gets code.

Shared across folders:

- `GLOSSARY.md` is the source of truth for domain terms; name code, API fields, tests and UI copy with its words.
- `docs/adr/` records decisions that look surprising; read the relevant ADR before changing that area. `docs/deployment.md` lists operator steps; a change that needs one must be added there.
- The root `Makefile` is the one entry point, run from the repo root: whole-stack targets (`dev`, `down`…), every-app targets (`test`, `check-all`, `sync`; each lists its per-app targets as prerequisites), and per-app targets prefixed `api-`, `web-`, `android-` (which `cd` into their folder). A new app adds its targets there.
- `docker-compose.yml` runs the API and its services for local development of any client. Env files live in `api/` (`api/.env.dev`).
- Clients talk to the API over GraphQL only (REST is frozen); its schema is the contract between folders.
- CI is one workflow per folder (`.github/workflows/<folder>.yml`), filtered by path, triggered only by PRs into `develop` (plus a weekly scan of `develop` and `workflow_dispatch`): never on pushes, and never for `main`, to save Actions minutes.
