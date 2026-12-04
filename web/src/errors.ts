import { CombinedGraphQLErrors } from "@apollo/client";

/** What to tell the user about a failed request: the API's own messages, else a generic line. */
export function errorMessage(error: unknown): string {
  if (CombinedGraphQLErrors.is(error)) return error.errors.map((e) => e.message).join(" ");
  return "Something went wrong. Check your connection and try again.";
}
