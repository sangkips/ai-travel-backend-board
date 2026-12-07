# Web client plan

The SafeTrail web client. Its first job is to exercise the whole backend from a real browser, so every API feature gets a screen; it should then grow into the product's web front end. Domain words follow [`GLOSSARY.md`](../GLOSSARY.md); the API is GraphQL-only for clients (REST is frozen).

Agreed 2026-12-04. Built as four slices (plus W5, the restyle), each one PR into `develop`, test-first like the backend slices: no feature code without a failing test at an agreed seam.

## Decisions

| Area            | Choice                                                 | Why                                                                  |
| --------------- | ------------------------------------------------------ | -------------------------------------------------------------------- |
| App             | React + Vite + TypeScript, React Router                | A single-page app, simple to host; no server of its own              |
| UI              | Tailwind CSS + shadcn/ui                               | Accessible components copied into the repo, so we own and adapt them |
| GraphQL         | Apollo Client + GraphQL Code Generator (client preset) | Typed operations generated from the API's schema; normalized cache   |
| Map             | MapLibre GL + OpenFreeMap tiles                        | Open source, no API key or account; OpenStreetMap data               |
| Package manager | npm, Node version pinned in `web/.nvmrc`               | Comes with Node; one less tool                                       |
| Component tests | Vitest + Testing Library + MSW                         | Fast; GraphQL answered from fixtures                                 |
| Browser tests   | Playwright against the real API stack in Docker        | Catches whole flows and API mismatches                               |

## How it connects to the API

- **Schema as contract.** `make api-schema` writes the API's GraphQL schema to `api/schema.graphql`, which is committed. The API workflow fails if it is out of date, so a schema change is visible in review. The web app generates its types from that file (`make web-codegen`); the Android app will reuse it.
- **Locally**, Vite proxies `/graphql` (HTTP and WebSocket) to the API at `http://localhost:8000` (or `SAFETRAIL_API_PORT`, if set), so no CORS is needed in development.
- **Deployed**, the API gets a `CORS_ORIGINS` setting (comma-separated web origins; empty by default, so nothing changes until set), documented in `docs/deployment.md` and `api/.env.example`.
- **Sign-in.** `signUp` and `login` return a token valid for 7 days (no refresh). It is kept in `localStorage` and sent as `Authorization: Bearer …`. The API never rejects a bad or expired token: it treats the request as anonymous (`me` is null, public queries still work), and only operations that need sign-in fail, with "Authentication required". So the app signs out when a token is stored but `me` returns null (checked on start and after sign-in), and on any "Authentication required" error. Fine for a test client; revisit (httpOnly cookie) before a public launch.
- **Photos** upload straight from the browser to object storage with the presigned PUT URL from `requestPhotoUpload`, then `confirmPhotoUpload`. Only that PUT, to the private incoming bucket, is cross-origin (public Photos load as plain `<img>`, which needs no CORS). The local S3 stand-in (SeaweedFS 3.80) can't store CORS rules but already answers preflights allowing any origin and method (checked), so local uploads need nothing; R2's incoming bucket needs a CORS rule allowing PUT with `Content-Type` from the web origin, added to [`docs/deployment.md`](../docs/deployment.md) in W3. In dev the PUT goes to `STORAGE_ENDPOINT_URL` (a LAN IP), not through the Vite proxy.
- **Live updates** use GraphQL subscriptions over WebSocket (`graphql-transport-ws`, which the API already serves). A WebSocket can't carry headers, so the token goes in the `connection_init` payload (`connectionParams: {Authorization: "Bearer …"}`), and the socket reconnects on sign-in and sign-out. Both subscriptions need sign-in, so live alerts are for signed-in visitors only.

## Testing

Two agreed seams; each slice confirms which of its behaviours goes where before writing tests.

- **Component tests** (Vitest, Testing Library, MSW): render a screen with GraphQL answered from fixtures typed by the generated schema types. For UI logic: filters, form validation, empty, loading and error states. Fast; run on every PR.
- **Browser tests** (Playwright): drive the app (the Vite dev server on :5174) in a real browser against the API stack from the root `docker-compose.yml`, which `make web-e2e` starts as its own compose project (`safetrail-e2e`, API on :18000, settings in `web/e2e/api.env`) and removes with its volumes afterwards, so tests never write into your dev data. W1 starts the API and S3; W3, the first slice with Photos, also starts the worker, creates the buckets, and gives the API an S3 endpoint both the container and the browser can reach. For the main flows end to end: sign up, search, add a Place, write a Review with a Photo, moderate (the test makes its Moderator with the same command as `make moderator`, and fills the Moderator Queue by Reporting a Review three times, since dev's fake Automated Check approves everything). Slower; run with `make web-e2e` and from the Actions tab on demand, not on every PR (they need the whole stack, which is what costs Actions minutes).

## Commands and CI

All `make` targets run from the repo root (one Makefile for every app):

| Target               | Does                                                            |
| -------------------- | --------------------------------------------------------------- |
| `make web-sync`      | `npm ci`, Chromium for Playwright, and codegen                  |
| `make web-dev`       | Vite dev server (proxying to the API from `make dev`)           |
| `make web-codegen`   | Generate TypeScript types from `api/schema.graphql`             |
| `make web-test`      | Component tests                                                 |
| `make web-e2e`       | Browser tests against their own API stack (started and removed) |
| `make web-check-all` | Typecheck, lint, format check                                   |

`make test`, `make check-all` and `make sync` gain the `web-*` targets as prerequisites. `.github/workflows/web.yml` runs on PRs into `develop` that touch `web/**`, `api/schema.graphql`, the `Makefile` or `web.yml` itself, and weekly on `develop`: typecheck, lint, component tests, a production build and `npm audit --omit=dev`; `workflow_dispatch` also runs the browser tests. A deployed build sets `VITE_API_URL` (see `docs/deployment.md`).

## Slices

### W1 Foundation

- App shell: Vite + React Router, layout with header and sign-in state.
- Sign up, sign in, sign out; `me` shows the signed-in user (and whether they are a Moderator).
- API side: `make api-schema`, `api/schema.graphql` committed and checked in CI; `CORS_ORIGINS` setting, in `docs/deployment.md` and `api/.env.example`.
- Codegen, Apollo Client with the Bearer token; sign out when `me` comes back null with a token stored, or on "Authentication required".
- Test setup for both seams; first browser test: sign up, sign out, sign in.
- `make web-*` targets, `web.yml`, `web/CLAUDE.md`.

Done when a fresh clone can run `make dev`, `make web-sync`, `make web-dev`, sign up in the browser, and `make test` / `make check-all` cover the web app.

Built (2026-12-04). Notes: signing out on an "Authentication required" error moves to W2, with the first screen that needs sign-in (adding a Place), where a test can drive it; W1 already signs out when a stored token gets a null `me`. Browser tests use ports 18000 (API) and 5174 (Vite), clear of `make dev`.

### W2 Map & Places

- Full-screen map (`nearbyPlaces`), pins coloured by Safety Label, list alongside.
- Filters: Aspect minimums, Place Kind, inside a Place (`aspectMinimums`, `kinds`, `insidePlaceId`).
- Place page (`place`): Safety Label and each Aspect's average and rating count, Cover Photo, Gallery, Parent Place and Child Places with their Safety summary; its Reviews come from the separate `placeReviews` query (Approved ones newest first, plus your own in any status), paged with `limit`/`offset`.
- Add a Place: drop a pin; before submitting, show Possible Duplicates (`possibleDuplicates`) and suggested Parent Places (`suggestedParentPlaces`); then `createPlace`.

Split in two (2026-12-05). **W2a browse is built**: the map (geolocation, else Nairobi; moving it searches the visible area, radius = centre to corner), the list, Kind and Aspect-minimum filters, searching inside a Place (`/?inside=<id>`), and the Place page with Cover Photo, Gallery, Parent and Child Places, and Reviews ten at a time (your own unpublished ones show their Moderation Status). **W2b add a Place is built** (2026-12-05): `/places/new` (signed-in visitors; linked from the map page): click the map to drop a pin, choose a Place Kind, see Possible Duplicates as you type the name (debounced) and choose one of the suggested Parent Places or none, then `createPlace` opens the new Place's page. Any "Authentication required" error with a token stored signs out with a notice.

### W3 Reviews & Photos

- Write a Review (`createReview`): Safety required, Food, Cleanliness, Value, Accessibility, Transport optional; Tourism Type, visit date, text. Show its Moderation Status, and the reason when Rejected.
- Add Photos to your Review: request, PUT, confirm; show each Photo's status. Bucket CORS (local and R2) lands here.
- Vote on Reviews (`voteReview`); My Reviews (`myReviews`); notifications (`notifications`, `markNotificationRead`), including why something was Rejected.

Split in two (2026-12-05). **W3a Reviews**: write a Review on its own page (`/places/:id/review`, linked from the Place page; back to the Place page afterwards, where your Review shows its Moderation Status), vote, My Reviews, notifications. **W3b Photos**: add Photos to your Review, each Photo's status, bucket CORS, and the browser test with the worker and S3. Seams for W3a: component tests, plus one browser test (sign up, add a Place, write a Review, see its Moderation Status).

**W3a is built** (2026-12-05): the Review form (Safety and Tourism Type required; the other Aspects can stay "Not rated"; the visit day defaults to today), Helpful / Not helpful Votes on other people's Approved Reviews (a Vote already cast can't be cast again, only changed), My Reviews (`/my-reviews`), and notifications (`/notifications`, with the unread count in the header and "Mark as read"). API side: `Review.placeName`, loaded with the Place loader (one query per list), so My Reviews names each Place.

W3b (agreed 2026-12-05): Photos are picked on the Review form (uploaded right after the Review is posted) or added later from My Reviews, which shows each Photo's status (Pending, Approved, or Rejected with the reason). Seams: component tests (MSW answers GraphQL and the PUT to the presigned URL) and one browser test with the worker running, uploading a real image. In that test the S3 stand-in has one name, `s3.e2e.test`, for the browser and the containers alike (Docker `extra_hosts`, a Chromium host-resolver rule), since upload URLs are signed for one address. **W3b is built** (2026-12-05): uploads go one at a time after the Review is posted (the form can't post it again meanwhile); one failing doesn't stop the others, and the page then says which and why, pointing to My Reviews. A Photo whose PUT or confirm failed is given up with `cancelPhotoUpload` (without waiting for it), so it stops counting toward the 10. Over 10 MB or more than 10 Photos (Rejected ones don't count) is refused before anything is sent. R2's CORS rule is in `docs/deployment.md`.

### W4 Moderation

- Report a Review or Photo (`reportReview`, `reportPhoto`) with a reason.
- Moderators only: the Moderator Queue (`moderatorQueue`) with Report reasons, the private Photo link and each item's Check Verdicts (`checkVerdicts`: what the Automated Check said at each stage, and why); approve, or reject with a reason (`moderateReview`, `moderatePhoto`).
- Draw a large Place's Boundary on the map (`setBoundary`). API side: the API can set a Boundary but not return one yet, so W4 adds a `boundary` field (its points) to `Place`, letting the editor show and adjust the current outline.
- Choose a Place's Cover Photo (`setCoverPhoto`); move a Place into a Parent Place (`setParentPlace`).
- Live Safety Label alerts on an open Place page (`placeSecurityAlert`), and a live "new Review" notice for Discoverers (`reviewAddedToMyPlace`); both for signed-in visitors.

Split in three (2026-12-06). **W4a Reports + Moderator Queue**: report another visitor's Review or Photo with a reason; a `/moderation` page, linked in the header only for Moderators, lists the Moderator Queue with each item's Report reasons (a Photo through its private link), to approve or reject with a reason. **W4b Moderator Place tools**: Boundary editor (with the API's new `boundary` field), Cover Photo, Parent Place. **W4c Live updates** over subscriptions. Seams for W4a: component tests, plus one browser test: three users Report a Review, it leaves the Place page, a Moderator rejects it with a reason, and its author sees why.

W4a built: a Report control on other visitors' Approved Reviews and on Gallery Photos (Photos carry no author, so the API's refusal of your own Photo is shown instead). The Queue shows each item's Report reasons with counts, or that the Automated Check couldn't decide; a decision evicts the Queue and the Place's cached lists. The browser test makes its Moderator with `make moderator`'s command, run in the e2e stack (`E2E_COMPOSE`). A decided item leaves the cached Queue at once. Left for later: the Queue shows the 50 oldest of each kind (no paging yet), and the API has no "reported by me", so after a reload a second Report gets the API's "You've already reported this Review".

W4b (agreed 2026-12-06): the API's `boundary` field ships first, in its own PR (`Place.boundary`: corners in order, `null` without one). Then the web tools: a Boundary drawn by clicking corners (Undo, Clear, Save Boundary with 3 or more, Remove Boundary; the current one loads as the start), Cover Photo, and Parent Place for Moderators and the Place's Discoverer (`isDiscoveredByMe`). Seams: component tests (the fake map clicks corners), plus one browser test: a Moderator draws a Boundary on the real map, and a Place added inside it is offered that Place as its Parent.

W4b built (web): a Place tools section on the Place page; the Boundary editor at `/places/:id/boundary`; "Make Photo N the Cover Photo" under each Gallery Photo and "Use the automatic Cover Photo" (the API doesn't say whether the Cover was chosen, so it's offered whenever there is one); Parent Place choices are the Places whose Boundary covers this one (never the Place or its Child Places; deeper descendants are refused by the API with its message), plus its current Parent, or none. The third Report takes a Review off the reporter's page too, along with its thanks: W5's Report page can confirm instead.

W4c (agreed 2026-12-06): component tests (MSW `api.subscription`) plus one browser test (the Discoverer is told live). Built: an app-wide "New Review of {Place}" banner (dismissable) that also refreshes notifications and that Place; on an open Place page the Safety Label updates live with "Safety Label changed: now …". Both only for signed-in visitors (the API requires it). The API now lets `CORS_ORIGINS` open subscriptions (Strawberry refused other origins), and the Vite proxy passes the API's own Origin.

### W5 Restyle

Agreed 2026-12-06: apply `designs/saftrail.png` (dark green header, cream background, serif headings; on phones the main links become bottom tabs). Three PRs:

- **W5a theme + shell**: colours and type, the header and its main links (Explore, Add a Place, and for signed-in visitors their pages; bottom tabs on phones), the map page (Place Kind chips, the list beside the map) and the Place page layout.
- **W5b forms**: Add a Place in two steps (drop a pin, then name it), the Review form, and a Report page of its own for a Review or Photo with all five Report Reasons (including Other); it confirms the Report even when the third one takes the Review down.
- **W5c Your activity + Moderator Queue**: one Activity page with tabs All / Reviews / Places: your Reviews with their Moderation Status and reasons, your Places (`myPlaces`; Places aren't moderated, so no status), and notifications; `/my-reviews` and `/notifications` redirect to it. The Moderator Queue restyled, with one list (the API only lists what Needs Review).

Left out, as the API has nothing behind them (later tickets): search by name, the queue's Pending/Resolved tabs, the "Kenya" and "Demo" badges. UI copy keeps GLOSSARY.md's words where the design differs (Place Kind, not Category; Reject, not Remove; Approved, not Published; Needs Review, not Flagged). The 1–5 Safety rating stays (the design's Safe/Caution/Avoid picker isn't adopted).

W5b built: Add a Place in two steps (the step is in the URL, `?step=name`, so the browser's Back and Forward move between the steps as "Change pin" does, keeping the pin, name and Place Kind. Step 2 is only for the pin you confirmed: opened without one, or with the pin moved since, it's step 1 again. The map always opens on the pin, leaving a step drops its error, and the Main navigation's Add a Place link starts a new Place. Accepted: when a step-2 link can't be shown it's replaced by step 1, which can leave two step-1 entries in a row (Back once seems to do nothing); and going back while Add Place is sending still adds the Place and opens it); the Report page, which says what is being reported only when opened from the Place page (the API has no Review or Photo lookup by id; opened directly it says "A Review on SafeTrail"); the Review form in two cards with the scores as chips, its heading still "Review <Place>".

W5c built: Your activity at `/activity`, with a fourth tab, Notifications (rather than mixing them into the other three), so the header's notifications link opens just them; tabs are links (`?tab=`), so Back and Forward work. The Moderator Queue in the new look: each item beside its Decision (Approve, or Reject with a reason), keeping GLOSSARY.md's words. Every tab's list stays mounted (the others hidden), so switching tabs doesn't lose a Photo upload in progress. `myPlaces` returns the 50 newest (`limit`, at most 50), like `myReviews`. My Reviews shows a Photo's thumbnail only once `isPublished` (its files are public; a decision commits before they move), and "Approved: being published" until then.

Seams: the existing component and browser tests stay as regression guards for pure styling (they find things by role and label); each new behaviour gets a failing component test first.

## Not in this plan

Hosting and a production deploy of the web app, server-side rendering, offline support, internationalisation, and the Android app (its own plan, reusing `api/schema.graphql`).

## AI moderation (docs/adr/0006)

Four PRs (agreed 2026-12-07): 1) Check Verdicts kept and shown in the Moderator Queue, each as "<stage>: <Moderation Status>: <reason>" (stages: When posted, Second opinion, After Reports); 2) a second opinion before anything reaches a Moderator; 3) a look after Reports, which may restore an item once; 4) Moderators overturn a Rejection by the Automated Check within 30 days, from a list of them in the Queue. Seams: API tests (worker tasks with the scripted checker, the GraphQL Queue), the Gemini adapter with canned replies, and component tests for the Queue.

PR 1 built: each Queue item lists its Check Verdicts, oldest first, including the check giving up after 24 hours.

PR 2 built (API only): what the first check can't decide gets a second opinion; the Queue already shows it as "Second opinion: …".

PR 3 built (API; the Queue already shows it as "After Reports: …"): when Reports hide an item the check looks again, told their reasons, and restores it (once), Rejects it, or leaves it for a Moderator.

PR 4 built: the Queue's "Rejected by the Automated Check" section lists what the check Rejected in the last 30 days (Reviews and Photos, each with its Check Verdicts); Approve overturns it (`overturnReviewRejection`, `overturnPhotoRejection`).
