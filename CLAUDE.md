# CLAUDE.md

SafeTrail monorepo: `api/` (backend), `web/` (web client), `android/` (Android app). `api/CLAUDE.md` has the backend's commands and architecture; run its commands from inside `api/`. `web/` and `android/` have no code yet (only a README with the planned stack); each gets its own CLAUDE.md when it does.

Shared across folders:

- `GLOSSARY.md` is the source of truth for domain terms; name code, API fields, tests and UI copy with its words.
- `docs/adr/` records decisions that look surprising; read the relevant ADR before changing that area. `docs/deployment.md` lists operator steps; a change that needs one must be added there.
- `docker-compose.yml` runs the API and its services for local development of any client. Env files live in `api/` (`api/.env.dev`).
- Clients talk to the API over GraphQL only (REST is frozen); its schema is the contract between folders.
- CI is one workflow per folder (`.github/workflows/<folder>.yml`), filtered by path.
