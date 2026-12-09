// Local launcher: API (uvicorn, background jobs off) + Vite dev server, in one command.
//   npm run start:open    public experience: AUTH_MODE=open + VITE_AUTH_MODE=open (no sign-in, browser cookie id)
//   npm run start:login   owner login (AUTH_MODE=login + VITE_AUTH_MODE=login)
// Options: --api-port 8000 --web-port 5173 --env-file <path> (KEY=VALUE lines loaded into the API's environment).
// The API uses DATABASE_URL from the environment / .env as usual. Ctrl+C stops both.
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");

const args = process.argv.slice(2);
const opt = (name, dflt) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : dflt; };
const mode = args[0] === "login" ? "login" : "open";
const apiPort = opt("--api-port", "8000");
const webPort = opt("--web-port", "5173");
const envFile = opt("--env-file", null);
const root = path.resolve(__dirname, "..", "..");
const py = process.platform === "win32" ? path.join(root, "venv", "Scripts", "python.exe") : path.join(root, "venv", "bin", "python");

const extra = {};
if (envFile) {
  for (const line of fs.readFileSync(envFile, "utf8").split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.*)\s*$/);
    if (m) extra[m[1]] = m[2].replace(/^["']|["']$/g, "");
  }
}
const apiEnv = { ...process.env, ...extra, AUTH_MODE: mode, ENABLE_BACKGROUND_JOBS: "false", COOKIE_SECURE: "false" }; // plain http on localhost
// VITE_API_URL="" overrides any frontend/.env.development.local value so /api always goes through the proxy.
const webEnv = { ...process.env, VITE_AUTH_MODE: mode, VITE_API_URL: "", EPHEMERIS_API_PORT: apiPort };

const viteBin = path.join(root, "frontend", "node_modules", "vite", "bin", "vite.js");
if (!fs.existsSync(viteBin)) { console.error("[start-local] run npm install in frontend/ first"); process.exit(1); }
if (!fs.existsSync(py)) { console.error(`[start-local] Python venv not found at ${py}`); process.exit(1); }
console.log(`[start-local] mode=${mode}  API http://127.0.0.1:${apiPort}  web http://127.0.0.1:${webPort}`);
const api = spawn(py, ["-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", apiPort], { cwd: root, env: apiEnv, stdio: "inherit" });
const vite = spawn(process.execPath, [path.join(root, "frontend", "node_modules", "vite", "bin", "vite.js"), "--host", "127.0.0.1", "--port", webPort, "--strictPort"],
                   { cwd: path.join(root, "frontend"), env: webEnv, stdio: "inherit" });
const stop = () => { api.kill(); vite.kill(); };
process.on("SIGINT", stop); process.on("SIGTERM", stop);
api.on("exit", (c) => { console.log(`[start-local] API exited (${c})`); vite.kill(); });
vite.on("exit", (c) => { console.log(`[start-local] web exited (${c})`); api.kill(); });
