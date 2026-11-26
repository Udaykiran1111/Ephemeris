// Runs the compiled dependency-free checks (see tsconfig.check.json). Exit code 1 on any failure.
const fs = require("fs");
const path = require("path");
const out = path.join(__dirname, "..", ".check-build");
fs.writeFileSync(path.join(out, "package.json"), JSON.stringify({ type: "commonjs" }));
try {
  require(path.join(out, "components", "plan", "sweepStripModel.check.js"));
} catch (e) {
  console.error(e.message);
  process.exit(1);
}
