# CLAUDE.md — web/

The SafeTrail web client. [`PLAN.md`](PLAN.md) is the agreed plan (stack, API contract, test seams, slices W1–W4); follow it and update it when a decision changes. Domain words come from `../GLOSSARY.md`, in code and UI copy alike.

## Commands

`make` targets run from the repo root: `make web-sync` (npm ci + Chromium for Playwright), `make web-dev` (Vite on :5173, proxying `/graphql` to the API from `make dev`, on `SAFETRAIL_API_PORT`, 8000 unless set in `api/.env.dev`), `make web-test`, `make web-check-all` (codegen, typecheck, ESLint, Prettier), `make web-e2e`, `make web-build`. Direct `npm run …` / `npx …` commands run from `web/`.

Node 24 (`.nvmrc`). Dependencies are pinned to exact versions; add new ones with `npm install --save-exact --before=<date two weeks ago>`, and keep `npm audit --omit=dev` clean (CI checks it). A dev-tool advisory with no fix older than two weeks is noted in the PR rather than forced (today: cross-spawn via ESLint, Windows-only).

## Architecture

- GraphQL only. Operations are written with `graphql()` from `@/gql` next to the component that uses them; `npm run codegen` (part of every make target) generates their types from `../api/schema.graphql`, the committed API contract (`make api-schema` refreshes it; an API test fails if it is stale). `src/gql/` is generated: never edit it.
- Apollo Client 4: client from `src/apollo.ts`, hooks from `@apollo/client/react`. `src/errors.ts` turns a failed request into the message to show (the API's own messages are written for users).
- Sign-in (`src/auth/`): the token lives in `token.ts` (memory + localStorage); `AuthProvider` loads `me` and signs out with a notice when a stored token gets a null `me`, since the API treats an expired or invalid token as anonymous instead of rejecting it, and when any request fails with "Authentication required" while a token is stored (`apollo.ts` calls `endSession()`).
- UI: Tailwind CSS 4 utility classes; shadcn/ui components are added under `src/components/ui/` when a screen needs one. User-facing names for enums (Safety Label, Place Kind, Aspect) live in `src/places/labels.ts`, in GLOSSARY.md's words.
- Map (`src/places/PlaceMap.tsx`): MapLibre GL 6 (named exports only) with OpenFreeMap tiles, lazy-loaded so its ~1 MB loads only with the map. Its region is named "Map of Places" (MapLibre names its own canvas "Map"); pins are buttons named "<Place>, <Safety Label>". With `onPick` a click on the map drops a pin (`/places/new`). The map page searches what's in view (`nearbyPlaces`, radius from the view's centre to its corner); `?inside=<id>` searches inside a Place.
- Photos (`src/reviews/uploadPhoto.ts`): `requestPhotoUpload`, then a PUT of the file straight to storage (the only request to another origin), then `confirmPhotoUpload`; the worker screens it. If the PUT fails, `cancelPhotoUpload` drops the Photo so it stops counting toward the Review's 10. Added from the Review form or My Reviews, which shows each Photo's status.
- Reviews (`src/reviews/`): the Review form (`/places/:id/review`), My Reviews, notifications (the header shows the unread count from the same query). After a mutation, evict the cached lists it changes (`cache.evict({ fieldName })`) so they load again; the default cache-first policy would show them stale.
- Moderation (`src/moderation/`): the Report control (Place page: Reviews and Gallery Photos) and the Moderator Queue at `/moderation`, linked in the header only when `me.isModerator`; the API checks the permission on every call, the page only hides itself.
- Codegen maps the API's custom scalars (`Date`, `DateTime`, `UUID`) to strings. The client preset matches each `graphql()` string exactly, so after reformatting a query, run codegen again (every make target does).

## Tests

Two seams, agreed per slice (see PLAN.md); write the failing test first.

- Component tests (`src/**/*.test.tsx`, Vitest + Testing Library + MSW 3): render the whole app at a path with `renderApp(path)` from `src/test/renderApp.tsx`; answer GraphQL with `api.query(...)` / `api.mutation(...)` from `src/test/server.ts` (MSW 3: `graphql.link()`; unhandled requests are reported as errors; `nearbyPlaces` and `notifications` answer empty by default, since the home page shows the map and the header asks for notifications). Query by role and label, as a user would. jsdom has no WebGL, so `maplibre-gl` is replaced by `src/test/fakeMaplibre.ts`: pins land in the page, `maps[0].moveTo(lat, lng)` drags the map, and `maps[0].clickAt(lat, lng)` clicks it. The browser geolocation API is stubbed per test with `vi.stubGlobal`.
- Browser tests (`e2e/*.spec.ts`, Playwright): `make web-e2e` starts the API stack as its own compose project (`safetrail-e2e`, API on :18000, S3 on :18333, the worker, settings in `e2e/api.env`), creates the photo buckets, runs Vite on :5174 against it, then removes the stack and its volumes. Upload URLs are signed for one address, so S3 is `s3.e2e.test:18333` for the browser (a Chromium host-resolver rule in `playwright.config.ts`) and the containers (`extra_hosts` in `e2e/compose.e2e.yml`) alike. Component tests answer the PUT with an MSW `http.put` handler. A test that needs a Moderator signs up and runs `make moderator`'s command in the stack (`E2E_COMPOSE`, set by `make web-e2e`; see `e2e/moderation.spec.ts`). The worker runs, so a Review with text may already be Approved by the time a test looks: wait for the status you need, don't assume Pending. Use unique emails; never assume an empty database beyond the run.
