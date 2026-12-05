import { HttpResponse } from "msw";
import { graphql } from "msw/graphql";
import { setupServer } from "msw/node";

/** The app's GraphQL endpoint as the tests see it (jsdom's origin + /graphql). */
export const api = graphql.link("http://localhost:3000/graphql");

/**
 * Answers every test starts with (server.resetHandlers() goes back to these): the home page shows the
 * map, and the header asks for notifications, so tests about other things get empty answers instead of
 * unhandled requests.
 */
const defaults = [
  api.query("NearbyPlaces", () => HttpResponse.json({ data: { nearbyPlaces: [] } })),
  // The header asks for a signed-in visitor's notifications on every page.
  api.query("Notifications", () => HttpResponse.json({ data: { notifications: [] } })),
];

export const server = setupServer(...defaults);
