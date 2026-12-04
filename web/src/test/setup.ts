import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";
import { reloadToken } from "@/auth/token";
import { server } from "./server";

// Every component test talks to a mocked API (MSW); unmocked GraphQL operations fail loudly.
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  server.resetHandlers();
  cleanup();
  localStorage.clear();
  reloadToken();
});
afterAll(() => server.close());
