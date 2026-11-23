const { spawn } = require('child_process');

console.log("Starting FastAPI Backend Server on port 8000...");
const py = spawn('d:\\Downloads\\ephemeris1\\venv\\Scripts\\python.exe', ['-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', '8000'], {
  cwd: 'd:\\Downloads\\ephemeris1',
  stdio: 'inherit'
});

py.on('error', (err) => {
  console.error('Failed to start process:', err);
});

py.on('exit', (code, signal) => {
  console.log(`Process exited with code ${code} and signal ${signal}`);
});
