import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter } from "react-router";
import { App, routes } from "@/App";
import { reloadToken } from "@/auth/token";

/** Render the whole app at ``path`` (no real browser history); returns a user-event session. */
export function renderApp(path: string) {
  reloadToken(); // pick up a token the test put in localStorage
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const user = userEvent.setup();
  render(<App router={router} />);
  return { user, router };
}
