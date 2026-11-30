# SafeTrail

A map of tourist destinations. Visitors add **Places** (from a single camp to a whole national reserve), post **Reviews** with ratings and photos, and see at a glance whether a place is **Safe**, **Caution**, **Avoid**, or not yet rated.

Domain terms are defined in [`GLOSSARY.md`](GLOSSARY.md); key design decisions live in [`docs/adr/`](docs/adr/).

## What works today

- Sign-up and login (JWT); users declare a role: Tourist, Tour Guide, or Driver.
- Add Places on the map and search nearby (PostGIS).
- Review a Place with a 1–5 Safety rating, Tourism Type, optional text, and the date of the visit.
- Safety Label: Unrated until 3 people have rated a place; counts only each person's latest visit, and only visits from the last 12 months when there are enough of them.
- Vote reviews helpful/unhelpful; the Discoverer of a Place is notified of new reviews.
- Live GraphQL subscriptions for new reviews and Safety Label changes.

Planned: rating more Aspects (food, cleanliness, value, accessibility, transport), Places nested inside Places, photos, AI-assisted moderation, richer search.

## API

- **GraphQL** (primary, used by the mobile app): `POST /graphql`, with GraphiQL in the browser at `/graphql`.
- **REST**: `/api/v1/…` for auth, health, and legacy place/review endpoints.

## Running locally

Requires Docker and [`uv`](https://docs.astral.sh/uv/). Create a `.env.dev` with `DATABASE_URL` and `VALKEY_URL` (docker-compose service hostnames `postgres` / `valkey` work both in and out of Docker).

```sh
make dev          # postgres + valkey + api via docker compose (migrations run on start)
make sync         # local virtualenv from requirements.txt
make run          # api on the host with reload
```

Other environments: `make staging`, `make prod`. Migrations: `make migrate-create msg="…"`, `make migrate-up`, `make migrate-down`, or the `-env env=staging` variants.

## Checks

```sh
make check-all    # ruff lint + format check + pyright
make test         # needs PostGIS + Valkey; see CLAUDE.md for throwaway test containers
```
