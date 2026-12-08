# SafeTrail

A map of tourist destinations. Visitors add **Places** (from a single camp to a whole national reserve), post **Reviews** with ratings and photos, and see at a glance whether a place is **Safe**, **Caution**, **Avoid**, or not yet rated.

Domain terms are defined in [`GLOSSARY.md`](../GLOSSARY.md); key design decisions live in [`docs/adr/`](../docs/adr/). This is the `api/` part of the SafeTrail repository (see the [root README](../README.md)).

## What works today

- Sign-up and login (JWT); users declare a role: Tourist, Tour Guide, or Driver.
- Add Places on the map with a Place Kind (camp, hotel, reserve…), optionally inside a Parent Place (Buffalo Camp inside the Maasai Mara); search nearby (PostGIS) by Aspect minimums, Place Kind, or inside a Parent Place at any depth (if nothing inside is within the radius, the whole Place is searched). A user's Place names are unique ignoring case and spacing.
- Before adding a Place, ask for its Possible Duplicates: similarly named Places within 100 m or under the same Parent Place (`possibleDuplicates`, Postgres `pg_trgm`).
- Review a Place: a required 1–5 Safety rating, optional Food, Cleanliness, Value, Accessibility and Transport ratings, Tourism Type, optional text, and the date of the visit.
- Every Aspect, and the Safety Label, shows a result only once 3 people have rated it; it counts only each person's latest rating, and only visits from the last 12 months when there are enough of them.
- A Parent Place lists its Child Places with a count per Safety Label; child ratings never roll up into the parent.
- Moderation: a Review with text stays Pending (visible only to its author) until an AI Automated Check approves it; rejected ones are hidden and the author is told why, and unclear ones wait for a Moderator. Only Approved reviews are public or count toward ratings. Ratings refresh nightly so old visits age out.
- Photos: up to 10 per Review, uploaded straight to Cloudflare R2. Location and camera details are stripped, a thumbnail is made, and the AI Automated Check screens each one before it joins the Place's gallery. Each Place shows a Cover Photo from its highest-voted Review.
- Moderators outline large Places (Boundaries); a new Place dropped inside one gets that Place suggested as its parent (`suggestedParentPlaces`). Moderators can also move any Place and choose a Place's Cover Photo.
- Report a Review or Photo (spam, abusive, explicit, personal info): three Reports from different users hide it until a Moderator restores or rejects it. Moderators work through a queue of everything that Needs Review; authors are told why when something of theirs is Rejected. Make a Moderator with `make moderator email=...`.
- Vote on Approved reviews as helpful/unhelpful; the Discoverer of a Place is notified when a review of it is approved.
- Live GraphQL subscriptions for new reviews and Safety Label changes.

All six planned slices are in place.

## API

- **GraphQL** (primary, used by the mobile app): `POST /graphql`, with GraphiQL in the browser at `/graphql`.
- **REST**: `/api/v1/…` for auth, health, and legacy place/review endpoints.

## Running locally

Requires Docker and [`uv`](https://docs.astral.sh/uv/). From `api/`, copy [`.env.example`](.env.example) to `.env.dev` and fill it in (env files live in `api/`); it lists every setting, including `DATABASE_URL` and `VALKEY_URL` (docker-compose service hostnames `postgres` / `valkey` work both in and out of Docker). Moderation defaults to a fake checker that approves everything; to use an AI set `MODERATION_PROVIDER` (`gemini`, or `openai` for OpenAI and OpenAI-compatible servers via `MODERATION_BASE_URL`), `MODERATION_MODEL` and `MODERATION_API_KEY` (staging and prod require one; see `../docs/deployment.md`).

Photos need object storage settings: `STORAGE_ENDPOINT_URL`, `STORAGE_ACCESS_KEY_ID`, `STORAGE_SECRET_ACCESS_KEY`, `PHOTO_INCOMING_BUCKET` (private), `PHOTO_PUBLIC_BUCKET`, and `PHOTO_PUBLIC_BASE_URL` (where the public bucket is served). In production these point at Cloudflare R2 (`https://<account-id>.r2.cloudflarestorage.com`, with the public bucket on a custom domain). Locally, `make dev` runs an S3-compatible stand-in on port 8333 with the credentials in `docker/seaweedfs-s3.json`; run `make dev-buckets` once, and use an endpoint your phone or browser can reach, since upload URLs are signed for it (e.g. `http://<your-LAN-IP>:8333`, public base `http://<your-LAN-IP>:8333/safetrail-photos`).

```sh
# from the repo root (the root Makefile covers every app)
make dev          # postgres, valkey, s3, api, worker, scheduler via the root docker-compose.yml (migrations run on start)
make api-sync     # local virtualenv from requirements-dev.txt: runtime + test tools (in api/.venv)
make api-run      # api on the host with reload
```

Other environments: `make staging`, `make prod`; before deploying, read [docs/deployment.md](../docs/deployment.md) (Postgres extensions such as `pg_trgm`, R2 buckets, moderation keys). Migrations: `make migrate-create msg="…"`, `make migrate-up`, `make migrate-down`; add `env=staging` (or `prod`) to migrate that environment's database.

## Checks

```sh
make api-check-all  # ruff lint + format check + pyright
make api-test       # needs PostGIS + Valkey; see CLAUDE.md for throwaway test containers
```
