import { graphql } from "msw/graphql";
import { setupServer } from "msw/node";

/** The app's GraphQL endpoint as the tests see it (jsdom's origin + /graphql). */
export const api = graphql.link("http://localhost:3000/graphql");

export const server = setupServer();
