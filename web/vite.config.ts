/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

// The API from `make dev`. The dev server proxies /graphql (HTTP and WebSocket) to it, so the
// browser sees one origin and no CORS is needed locally (deployments use the API's CORS_ORIGINS).
const API = process.env.SAFETRAIL_API_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    port: 5173,
    strictPort: true,
    proxy: { "/graphql": { target: API, ws: true, changeOrigin: true } },
  },
  preview: {
    port: 4173,
    strictPort: true,
    proxy: { "/graphql": { target: API, ws: true, changeOrigin: true } },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
