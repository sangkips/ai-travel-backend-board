# web/

The SafeTrail web client: React + Vite + TypeScript, Tailwind + shadcn/ui, Apollo Client with types generated from the API's GraphQL schema, and MapLibre with OpenFreeMap tiles (from W2).

Its first job is exercising the backend from a real browser. [`PLAN.md`](PLAN.md) has the agreed plan and its four slices; W1 (foundation: sign up, sign in, sign out) is built.

## Running it

From the repo root:

```sh
make dev        # the API stack (see the root README for api/.env.dev)
make web-sync   # once: npm ci + Chromium for the browser tests
make web-dev    # http://localhost:5173, proxying /graphql to the API
```

Tests: `make web-test` (component tests), `make web-e2e` (browser tests against their own API stack), `make web-check-all` (typecheck, lint, format). See [`CLAUDE.md`](CLAUDE.md) for how the app is put together.
