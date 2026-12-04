// Creates the frontend/ or backend/ skeleton with the official generators only (no app code),
// using versions that were tested together on 2–3 Dec 2026 and are at least two weeks old.
//   node setup/scaffold.mjs frontend   -> frontend owner, at 10:15 on 4 Dec (about 8 min on a slow laptop)
//   node setup/scaffold.mjs backend    -> backend owner, at 10:15 on 4 Dec (about 1 min)
//   node setup/scaffold.mjs warm       -> TONIGHT: runs both in a temp folder and deletes it, so the npm and
//                                         uv caches are full and tomorrow's run is fast and works on bad Wi-Fi
// Then the owner's agent writes the real code (see .claude/commands/scaffold.md).
import { spawnSync } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const mode = process.argv[2];

const NEXT = "create-next-app@16.4.6";
const SHADCN = "shadcn@4.23.0";
const UI_COMPONENTS = "card input textarea badge skeleton sonner dialog tabs";

function sh(cmd, cwd) {
  console.log(`\n$ ${cmd}    (in ${cwd})`);
  const t = Date.now();
  // One command string with fixed arguments: npx and uv shims need a shell on Windows.
  const r = spawnSync(cmd, { cwd, stdio: "inherit", shell: true, env: { ...process.env, PYTHONUTF8: "1" } });
  if (r.status !== 0) throw new Error(`FAILED (exit ${r.status}): ${cmd}`);
  console.log(`  ok in ${Math.round((Date.now() - t) / 1000)} s`);
}

function frontend(base) {
  if (existsSync(join(base, "frontend"))) throw new Error(`${join(base, "frontend")} already exists; not touching it.`);
  sh(`npx --yes ${NEXT} frontend --ts --tailwind --eslint --app --no-src-dir --import-alias "@/*" ` +
     `--use-npm --disable-git --no-react-compiler --no-cache-components --no-agent-feedback`, base);
  const fe = join(base, "frontend");
  // Every later npm install in frontend/ picks versions that are at least 14 days old (npm 11).
  writeFileSync(join(fe, ".npmrc"), "min-release-age=14\n");
  sh(`npx --yes ${SHADCN} init -d -b radix -y`, fe);
  sh(`npx --yes ${SHADCN} add ${UI_COMPONENTS} -y`, fe);
  sh("npm install -E openapi-fetch@0.17.0", fe);
  sh("npm install -D -E openapi-typescript@7.13.0", fe);
}

function backend(base) {
  if (existsSync(join(base, "backend"))) throw new Error(`${join(base, "backend")} already exists; not touching it.`);
  sh("uv init --app --no-workspace --vcs none --python 3.11 --no-readme backend", base);
  const be = join(base, "backend");
  // Transitive dependencies also resolve to versions at least 14 days old.
  appendFileSync(join(be, "pyproject.toml"), '\n[tool.uv]\nexclude-newer = "14 days"\n\n[tool.fastapi]\nentrypoint = "app.main:app"\n');
  sh('uv add "fastapi[standard]==0.165.0" "pydantic-settings==2.16.3"', be);
  sh('uv add --dev "pytest==9.2.0" "ruff==0.17.5" "httpx==0.28.1"', be);
  // Package folders only (empty files). The owner's agent writes app/main.py and the rest.
  rmSync(join(be, "main.py"), { force: true });
  for (const d of ["app", "app/routers", "app/ai", "app/ai/prompts", "app/ai/eval", "tests"]) {
    mkdirSync(join(be, d), { recursive: true });
  }
  for (const f of ["app/__init__.py", "app/routers/__init__.py", "app/ai/__init__.py", "tests/__init__.py"]) {
    writeFileSync(join(be, f), "");
  }
}

const t0 = Date.now();
try {
  if (mode === "frontend") frontend(repo);
  else if (mode === "backend") backend(repo);
  else if (mode === "warm") {
    const tmp = mkdtempSync(join(tmpdir(), "hack-warm-"));
    try {
      backend(tmp);
      frontend(tmp);
    } finally {
      rmSync(tmp, { recursive: true, force: true });
    }
    console.log("\nCaches are warm. Nothing was kept.");
  } else {
    console.error("usage: node setup/scaffold.mjs frontend | backend | warm");
    process.exit(1);
  }
} catch (err) {
  console.error(`\n${err.message}`);
  process.exit(1);
}
console.log(`\nDone in ${Math.round((Date.now() - t0) / 1000)} s.`);
