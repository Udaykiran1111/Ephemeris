import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // All /api/* requests → backend (removes hardcoded port from frontend code)
      "/api": {
        target: `http://127.0.0.1:${process.env.EPHEMERIS_API_PORT || "8000"}`, // start-local.cjs sets it
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
