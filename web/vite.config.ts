/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The end-to-end test runs its own API and web server on other ports (see e2e/).
const apiUrl = process.env.SYLLABI_API_URL ?? "http://localhost:8000";
const port = Number(process.env.SYLLABI_WEB_PORT ?? 5173);

export default defineConfig({
  plugins: [react()],
  server: {
    port,
    strictPort: true,
    // Forward /api/* to FastAPI in dev, so the browser sees one origin (no CORS setup needed locally).
    proxy: {
      "/api": {
        target: apiUrl,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"], // Playwright specs in e2e/ are run separately
  },
});
