import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// App is served under /app/. Build output goes into frontend/app so FastAPI
// (and Vercel) can serve it next to the marketing pages.
export default defineConfig({
  base: "/app/",
  plugins: [react()],
  build: { outDir: "../frontend/app", emptyOutDir: true },
  server: {
    port: 5174,
    proxy: Object.fromEntries(
      ["/meetings", "/accounts", "/system", "/health", "/folders", "/chat", "/templates"].map((p) => [p, process.env.API_TARGET || "http://localhost:8000"])
    ),
  },
});
