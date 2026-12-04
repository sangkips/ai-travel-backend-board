# web/

The SafeTrail web client: React + Vite + TypeScript, Tailwind + shadcn/ui, Apollo Client with types generated from the API's GraphQL schema, and MapLibre with OpenFreeMap tiles.

Its first job is exercising the backend from a real browser: sign-in, the map with nearby search and filters, a Place with its Reviews and Gallery, writing a Review with Photos, Reports, and the Moderator Queue.

Not started yet. [`PLAN.md`](PLAN.md) has the agreed plan: decisions, how it connects to the API, testing, and the four slices (W1 Foundation, W2 Map & Places, W3 Reviews & Photos, W4 Moderation). See the [root README](../README.md) to run the API it talks to.
