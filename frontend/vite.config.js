import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API is mounted by FastAPI at /api; the built app is served at /app.
export default defineConfig({
  base: "/app/",
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
});
