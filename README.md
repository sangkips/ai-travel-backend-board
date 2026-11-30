# SafeTrail

A map of tourist destinations. Visitors add **Places** (from a single camp to a whole national reserve), post **Reviews** with ratings and photos, and see at a glance whether a place is **Safe**, **Caution**, **Avoid**, or not yet rated.

Domain terms are defined in [`GLOSSARY.md`](GLOSSARY.md); key design decisions live in [`docs/adr/`](docs/adr/).

## What works today

- Sign-up and login (JWT); users declare a role: Tourist, Tour Guide, or Driver.
- Add Places on the map with a Place Kind (camp, hotel, reserve…), optionally inside a Parent Place (Buffalo Camp inside the Maasai Mara); search nearby (PostGIS).
- Review a Place: a required 1–5 Safety rating, optional Food, Cleanliness, Value, Accessibility and Transport ratings, Tourism Type, optional text, and the date of the visit.
- Every Aspect, and the Safety Label, shows a result only once 3 people have rated it; it counts only each person's latest rating, and only visits from the last 12 months when there are enough of them.
- A Parent Place lists its Child Places with a count per Safety Label; child ratings never roll up into the parent.
- Moderation: a Review with text stays Pending (visible only to its author) until an AI Automated Check approves it; rejected ones are hidden and the author is told why, and unclear ones wait for a Moderator. Only Approved reviews are public or count toward ratings. Ratings refresh nightly so old visits age out.
- Vote on Approved reviews as helpful/unhelpful; the Discoverer of a Place is notified when a review of it is approved.
- Live GraphQL subscriptions for new reviews and Safety Label changes.

Planned: photos, search by Aspect and Place Kind, duplicate detection, Boundaries for large Places, reports and Moderators.

## API

- **GraphQL** (primary, used by the mobile app): `POST /graphql`, with GraphiQL in the browser at `/graphql`.
- **REST**: `/api/v1/…` for auth, health, and legacy place/review endpoints.

## Running locally

Requires Docker and [`uv`](https://docs.astral.sh/uv/). Create a `.env.dev` with `DATABASE_URL` and `VALKEY_URL` (docker-compose service hostnames `postgres` / `valkey` work both in and out of Docker). Moderation defaults to a fake checker that approves everything; to use Gemini set `MODERATION_PROVIDER=gemini`, `GEMINI_API_KEY`, and `GEMINI_MODEL` (staging and prod require it).

```sh
make dev          # postgres, valkey, api, worker, scheduler via docker compose (migrations run on start)
make sync         # local virtualenv from requirements.txt
make run          # api on the host with reload
```

Other environments: `make staging`, `make prod`. Migrations: `make migrate-create msg="…"`, `make migrate-up`, `make migrate-down`, or the `-env env=staging` variants.

## Checks

```sh
make check-all    # ruff lint + format check + pyright
make test         # needs PostGIS + Valkey; see CLAUDE.md for throwaway test containers
```
