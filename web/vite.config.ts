import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

// The SPA is served by FastAPI from queuecockpit/web/static, either at the app root
// (standalone) or under a mount prefix (e.g. /cockpit). A relative base keeps asset and
// API URLs working in both cases.
export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "../queuecockpit/web/static",
    emptyOutDir: true,
  },
  server: {
    // Convenience for `npm run dev`: proxy API calls to a locally-running backend.
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});
