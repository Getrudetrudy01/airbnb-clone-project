import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The Django API runs on :8000. Proxying keeps everything same-origin in development,
// so there's no CORS setup to get wrong. Port 3000 matches FRONTEND_URL in Django settings.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/media": "http://127.0.0.1:8000",
      // Django's static files, including the demo listings' photos.
      "/static": "http://127.0.0.1:8000",
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    // Dates are local calendar days; pin the zone so tests behave the same on every machine.
    env: { TZ: "UTC" },
  },
});
