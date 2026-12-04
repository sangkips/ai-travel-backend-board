# CLAUDE.md — web/

The SafeTrail web client. [`PLAN.md`](PLAN.md) is the agreed plan (stack, API contract, test seams, slices W1–W4); follow it and update it when a decision changes. Domain words come from `../GLOSSARY.md`, in code and UI copy alike.

## Commands

`make` targets run from the repo root: `make web-sync` (npm ci + Chromium for Playwright), `make web-dev` (Vite on :5173, proxying `/graphql` to the API from `make dev`, on `SAFETRAIL_API_PORT`, 8000 unless set in `api/.env.dev`), `make web-test`, `make web-check-all` (codegen, typecheck, ESLint, Prettier), `make web-e2e`, `make web-build`. Direct `npm run …` / `npx …` commands run from `web/`.

Node 24 (`.nvmrc`). Dependencies are pinned to exact versions; add new ones with `npm install --save-exact --before=<date two weeks ago>`, and keep `npm audit --omit=dev` clean (CI checks it). A dev-tool advisory with no fix older than two weeks is noted in the PR rather than forced (today: cross-spawn via ESLint, Windows-only).

## Architecture

- GraphQL only. Operations are written with `graphql()` from `@/gql` next to the component that uses them; `npm run codegen` (part of every make target) generates their types from `../api/schema.graphql`, the committed API contract (`make api-schema` refreshes it; an API test fails if it is stale). `src/gql/` is generated: never edit it.
- Apollo Client 4: client from `src/apollo.ts`, hooks from `@apollo/client/react`. `src/errors.ts` turns a failed request into the message to show (the API's own messages are written for users).
- Sign-in (`src/auth/`): the token lives in `token.ts` (memory + localStorage); `AuthProvider` loads `me` and signs out with a notice when a stored token gets a null `me`, since the API treats an expired or invalid token as anonymous instead of rejecting it.
- UI: Tailwind CSS 4 utility classes; shadcn/ui components are added under `src/components/ui/` when a screen needs one.

## Tests

Two seams, agreed per slice (see PLAN.md); write the failing test first.

- Component tests (`src/**/*.test.tsx`, Vitest + Testing Library + MSW 3): render the whole app at a path with `renderApp(path)` from `src/test/renderApp.tsx`; answer GraphQL with `api.query(...)` / `api.mutation(...)` from `src/test/server.ts` (MSW 3: `graphql.link()`; unhandled requests fail the test). Query by role and label, as a user would.
- Browser tests (`e2e/*.spec.ts`, Playwright): `make web-e2e` starts the API stack as its own compose project (`safetrail-e2e`, API on :18000, settings in `e2e/api.env`), runs Vite on :5174 against it, then removes the stack and its volumes. Use unique emails; never assume an empty database beyond the run.
