import { ApolloProvider, useQuery } from "@apollo/client/react";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { makeClient } from "@/apollo";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { MeQuery } from "@/gql/graphql";
import { onSessionEnded, readToken, writeToken } from "./token";

export const MeDocument = graphql(`
  query Me {
    me {
      id
      name
      role
      isModerator
    }
  }
`);

type Me = NonNullable<MeQuery["me"]>;

interface Auth {
  /** The signed-in user, or null. */
  me: Me | null;
  /** Why the user was signed out without asking (e.g. the session ended), until they sign in again. */
  notice: string | null;
  /** A token is stored: the user is signed in, or `me` is still loading or couldn't be checked. */
  hasToken: boolean;
  /** Why `me` couldn't be checked (the API unreachable), while a token is stored. */
  problem: string | null;
  signIn(token: string): void;
  signOut(notice?: string): void;
}

export const SESSION_ENDED = "Your session has ended. Sign in again.";

const AuthContext = createContext<Auth | null>(null);

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth outside AuthProvider");
  return auth;
}

/** Holds the token, gives the app an Apollo client that sends it, and loads `me`. */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState(readToken);
  const [notice, setNotice] = useState<string | null>(null);
  // One client for the app's lifetime; each request reads the token as of now (see token.ts).
  const [client] = useState(() => makeClient(readToken));

  const signIn = useCallback(
    (next: string) => {
      setNotice(null);
      writeToken(next);
      setToken(next);
      void client.clearStore(); // nothing cached for the previous user carries over
    },
    [client],
  );
  const signOut = useCallback(
    (why?: string) => {
      setNotice(why ?? null);
      writeToken(null);
      setToken(null);
      void client.clearStore();
    },
    [client],
  );

  useEffect(() => onSessionEnded(() => signOut(SESSION_ENDED)), [signOut]);

  return (
    <ApolloProvider client={client}>
      {/* Keyed by token: a new sign-in loads `me` afresh. */}
      <Session key={token ?? "signed-out"} token={token} notice={notice} signIn={signIn} signOut={signOut}>
        {children}
      </Session>
    </ApolloProvider>
  );
}

function Session(props: {
  token: string | null;
  notice: string | null;
  signIn(t: string): void;
  signOut(why?: string): void;
  children: ReactNode;
}) {
  const { data, error } = useQuery(MeDocument, { skip: !props.token, fetchPolicy: "network-only" });
  const me = props.token ? (data?.me ?? null) : null;
  const { token, signOut } = props;
  // The API treats an expired or invalid token as anonymous: a stored token with no `me` has ended.
  const ended = Boolean(token && data && data.me === null);
  useEffect(() => {
    if (ended) signOut(SESSION_ENDED);
  }, [ended, signOut]);
  return (
    <AuthContext.Provider
      value={{
        me,
        notice: props.notice,
        hasToken: Boolean(token),
        problem: token && error ? `Couldn't check your sign-in. ${errorMessage(error)}` : null,
        signIn: props.signIn,
        signOut: props.signOut,
      }}
    >
      {props.children}
    </AuthContext.Provider>
  );
}
