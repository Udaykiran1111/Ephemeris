// Screenshot tooling only (tools/ui/screenshots*.py): the same build and /api proxy as vite.config.ts, but the
// proxy points at the read-only screenshot API (tools/ui/serve_readonly_api.py) on READONLY_API_PORT
// (default 8010), so a real API already running on :8000 is never used.
//   npx vite preview --config vite.readonly.config.ts --port 4173 --strictPort --host 127.0.0.1
import { defineConfig, mergeConfig } from "vite";
import base from "./vite.config";

const port = process.env.READONLY_API_PORT || "8010";
const proxy = {
  "/api": {
    target: `http://127.0.0.1:${port}`,
    changeOrigin: true,
    rewrite: (path: string) => path.replace(/^\/api/, ""),
  },
};

export default mergeConfig(base, defineConfig({ server: { proxy }, preview: { proxy } }));
