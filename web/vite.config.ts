/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig, type ProxyOptions } from "vite";

// The API from `make dev`. The dev server proxies /graphql (HTTP and WebSocket) to it, so the
// browser sees one origin and no CORS is needed locally (deployments use the API's CORS_ORIGINS).
const API = process.env.SAFETRAIL_API_URL ?? "http://localhost:8000";

// /graphql over HTTP and WebSocket. A WebSocket upgrade carries the page's Origin, which the API checks
// against CORS_ORIGINS; through the proxy the page is the API's own origin, so say so (as changeOrigin
// does for the Host), and local development needs no CORS_ORIGINS.
const graphqlProxy: Record<string, ProxyOptions> = {
  "/graphql": {
    target: API,
    ws: true,
    changeOrigin: true,
    configure: (proxy) => proxy.on("proxyReqWs", (request) => request.setHeader("origin", new URL(API).origin)),
  },
};

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    port: 5173,
    strictPort: true,
    proxy: graphqlProxy,
  },
  preview: {
    port: 4173,
    strictPort: true,
    proxy: graphqlProxy,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
