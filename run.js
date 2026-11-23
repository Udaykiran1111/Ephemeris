const { execSync } = require('child_process');
const fs = require('fs');

try {
  const output = execSync('d:\\Downloads\\ephemeris1\\venv\\Scripts\\python.exe compare_runs.py', {
    cwd: 'd:\\Downloads\\ephemeris1',
    encoding: 'utf-8'
  });
  console.log('Execution completed:', output);
} catch (err) {
  console.error('Execution error:', err.message);
  if (err.stdout) console.log('Stdout:', err.stdout.toString());
  if (err.stderr) console.error('Stderr:', err.stderr.toString());
}
