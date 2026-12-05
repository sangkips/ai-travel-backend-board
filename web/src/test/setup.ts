import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, vi } from "vitest";
import { reloadToken } from "@/auth/token";
import { server } from "./server";

// jsdom has no WebGL: the map library is replaced by a stand-in (see fakeMaplibre.ts).
vi.mock("maplibre-gl", async () => await import("./fakeMaplibre"));

// Every component test talks to a mocked API (MSW); unmocked GraphQL operations fail loudly.
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  server.resetHandlers();
  cleanup();
  localStorage.clear();
  reloadToken();
});
afterAll(() => server.close());
