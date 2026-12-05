import { HttpResponse } from "msw";
import { graphql } from "msw/graphql";
import { setupServer } from "msw/node";

/** The app's GraphQL endpoint as the tests see it (jsdom's origin + /graphql). */
export const api = graphql.link("http://localhost:3000/graphql");

/**
 * Answers every test starts with (server.resetHandlers() goes back to these): the home page shows the
 * map, so tests about other things still get an empty `nearbyPlaces` instead of an unhandled request.
 */
const defaults = [api.query("NearbyPlaces", () => HttpResponse.json({ data: { nearbyPlaces: [] } }))];

export const server = setupServer(...defaults);
