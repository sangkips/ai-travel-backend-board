import { ApolloClient, HttpLink, InMemoryCache } from "@apollo/client";
import { SetContextLink } from "@apollo/client/link/context";

// Where the API's GraphQL endpoint is. Locally "/graphql", proxied by the dev server; a deployed build
// on its own domain sets VITE_API_URL at build time (e.g. https://api.example.com/graphql), and the API
// lists the web origin in CORS_ORIGINS.
const API_URL: string = import.meta.env.VITE_API_URL || "/graphql";

/** An Apollo client for the API, sending ``getToken()`` as a Bearer token. */
export function makeClient(getToken: () => string | null): ApolloClient {
  const auth = new SetContextLink((prev) => {
    const token = getToken();
    return token ? { headers: { ...prev.headers, authorization: `Bearer ${token}` } } : {};
  });
  return new ApolloClient({
    link: auth.concat(new HttpLink({ uri: API_URL })),
    cache: new InMemoryCache(),
  });
}
