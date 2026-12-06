import { ApolloClient, ApolloLink, CombinedGraphQLErrors, HttpLink, InMemoryCache } from "@apollo/client";
import { SetContextLink } from "@apollo/client/link/context";
import { ErrorLink } from "@apollo/client/link/error";
import { GraphQLWsLink } from "@apollo/client/link/subscriptions";
import { getMainDefinition } from "@apollo/client/utilities";
import { OperationTypeNode } from "graphql";
import { createClient } from "graphql-ws";
import { endSession } from "@/auth/token";

// Where the API's GraphQL endpoint is. Locally "/graphql", proxied by the dev server; a deployed build
// on its own domain sets VITE_API_URL at build time (e.g. https://api.example.com/graphql), and the API
// lists the web origin in CORS_ORIGINS.
const API_URL: string = import.meta.env.VITE_API_URL || "/graphql";

/** The same endpoint over WebSocket (subscriptions): ws(s):// for an absolute URL, or on this page's host. */
function webSocketUrl(apiUrl: string): string {
  const url = new URL(apiUrl, window.location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

/** An Apollo client for the API, sending ``getToken()`` as a Bearer token. */
export function makeClient(getToken: () => string | null): ApolloClient {
  const auth = new SetContextLink((prev) => {
    const token = getToken();
    return token ? { headers: { ...prev.headers, authorization: `Bearer ${token}` } } : {};
  });
  // An operation that needs sign-in failed although a token was sent: the session has ended.
  const sessionEnded = new ErrorLink(({ error }) => {
    if (
      getToken() &&
      CombinedGraphQLErrors.is(error) &&
      error.errors.some((e) => e.message === "Authentication required")
    ) {
      endSession();
    }
  });
  // Subscriptions go over a WebSocket, which can't carry headers: the token goes in connection_init. It
  // connects when the first subscription starts and closes after the last ends, so a later sign-in uses
  // the token of that moment.
  const live = new GraphQLWsLink(
    createClient({
      url: webSocketUrl(API_URL),
      lazy: true,
      // A ping every 30 s keeps an idle connection open through proxies (their read timeout must be longer).
      keepAlive: 30_000,
      // Through a deploy or an outage, keep trying (graphql-ws gives up after 5 tries, about a minute,
      // which would end live updates in every open tab until it's reloaded); waits grow, capped at 30 s.
      retryAttempts: Infinity,
      shouldRetry: () => true,
      retryWait: (retries) => new Promise((resolve) => setTimeout(resolve, Math.min(30_000, 1000 * 2 ** retries))),
      connectionParams: () => {
        const token = getToken();
        return token ? { Authorization: `Bearer ${token}` } : {};
      },
    }),
  );
  const isSubscription = ({ query }: ApolloLink.Operation) => {
    const definition = getMainDefinition(query);
    return definition.kind === "OperationDefinition" && definition.operation === OperationTypeNode.SUBSCRIPTION;
  };
  return new ApolloClient({
    link: sessionEnded.concat(ApolloLink.split(isSubscription, live, auth.concat(new HttpLink({ uri: API_URL })))),
    cache: new InMemoryCache(),
  });
}
