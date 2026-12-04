// Regenerates the frontend's API types from the backend's pydantic schemas, so FE and BE never drift.
//   node scripts/gen-types.mjs           -> writes shared/openapi.json and frontend/lib/api-types.ts
//   node scripts/gen-types.mjs --check   -> exits 1 if frontend/lib/api-types.ts is out of date (used in CI)
// Needs: uv + backend/ (FastAPI app in backend/app/main.py), node/npx. Run from the repo root.
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, rmSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const OPENAPI_TS = "openapi-typescript@7.13.0";
const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const check = process.argv.includes("--check");
const isWin = process.platform === "win32";

const backend = join(root, "backend");
const typesRel = "frontend/lib/api-types.ts";
const specRel = check ? "shared/.openapi.check.json" : "shared/openapi.json";
const outRel = check ? "frontend/lib/.api-types.check.ts" : typesRel;

function fail(msg) {
  process.stderr.write(msg + "\n");
  process.exit(1);
}

if (!existsSync(join(backend, "app", "main.py"))) fail("backend/app/main.py not found: nothing to generate from.");
if (check && !existsSync(join(root, typesRel))) {
  console.log(`${typesRel} does not exist yet: check skipped.`);
  process.exit(0);
}
mkdirSync(join(root, "shared"), { recursive: true });
mkdirSync(join(root, "frontend", "lib"), { recursive: true });

// 1. Export the OpenAPI schema straight from the FastAPI app (no server needed).
const exportPy =
  "import json, sys\n" +
  "from app.main import app\n" +
  "with open(sys.argv[1], 'w', encoding='utf-8') as f:\n" +
  "    json.dump(app.openapi(), f, indent=2, sort_keys=True, ensure_ascii=False)\n";
let r = spawnSync("uv", ["run", "python", "-c", exportPy, join(root, specRel)], {
  cwd: backend, encoding: "utf8", windowsHide: true,
});
if (r.error) fail(`could not run uv: ${r.error.message}`);
if (r.status !== 0) fail(`exporting OpenAPI from backend failed:\n${r.stdout}${r.stderr}`);

// 2. OpenAPI -> TypeScript (pinned version, same output on every laptop and in CI).
// One command string (fixed relative paths, no user input): npx is a .cmd file on Windows and needs a shell.
r = spawnSync(`npx --yes ${OPENAPI_TS} ${specRel} -o ${outRel}`, {
  cwd: root, encoding: "utf8", shell: true, windowsHide: true,
});
if (r.status !== 0) fail(`openapi-typescript failed:\n${r.stdout}${r.stderr}`);

if (!check) {
  console.log(`wrote ${specRel} and ${typesRel}. Commit both with the schema change.`);
  process.exit(0);
}

// 3. --check: compare with the committed file.
const norm = (p) => readFileSync(join(root, p), "utf8").replace(/\r\n/g, "\n");
const same = norm(outRel) === norm(typesRel);
rmSync(join(root, outRel), { force: true });
rmSync(join(root, specRel), { force: true });
if (!same) {
  fail(
    `${typesRel} is out of date with backend/app/schemas.py.\n` +
      "Run `node scripts/gen-types.mjs` from the repo root and commit the result in the same commit as the schema change."
  );
}
console.log(`${typesRel} matches the backend schemas.`);
