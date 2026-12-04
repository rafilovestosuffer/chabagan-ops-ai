// Stop hook: before the agent says "done", check only the folders it changed.
// Fast "does it compile and does it start" gate (about 10 s on the leader's laptop). Lint and tests run in /push and CI.
// - frontend/ changed: TypeScript type check (incremental).
// - backend/ changed: ruff "real bug" rules on changed .py files, then the app import (boot) check.
// Exit 2 with the errors on stderr = Claude must keep working and fix them. Exit 0 = allowed to stop.
// Never blocks twice in a row (stop_hook_active), and skips when SKIP_CHECKS=1, outside git,
// or when a tool is not installed yet (e.g. before `npm install` / `uv sync`).
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

const root = process.env.CLAUDE_PROJECT_DIR || process.cwd();
const isWin = process.platform === "win32";
const LIMIT = 3500; // max characters of error output sent back to the agent

function readHookInput() {
  try {
    return JSON.parse(readFileSync(0, "utf8") || "{}");
  } catch {
    return {};
  }
}

function run(cmd, args, cwd, timeoutMs = 120000) {
  const r = spawnSync(cmd, args, { cwd, encoding: "utf8", timeout: timeoutMs, windowsHide: true });
  const out = `${r.stdout || ""}${r.stderr || ""}`.trim();
  if (r.error && r.error.code === "ETIMEDOUT") return { ok: true, out: "", skipped: "timeout" };
  if (r.error) return { ok: true, out: "", skipped: r.error.message };
  return { ok: r.status === 0, status: r.status, out };
}

function changedFiles() {
  const r = spawnSync("git", ["status", "--porcelain", "--untracked-files=all"], {
    cwd: root, encoding: "utf8", windowsHide: true,
  });
  if (r.status !== 0) return null; // not a git repo
  return r.stdout
    .split("\n")
    .filter(Boolean)
    .filter((line) => !line.startsWith(" D") && !line.startsWith("D "))
    .map((line) => line.slice(3).split(" -> ").pop().replace(/^"|"$/g, ""));
}

function tail(text, lines = 40) {
  return text.split("\n").slice(-lines).join("\n");
}

const input = readHookInput();
if (input.stop_hook_active || process.env.SKIP_CHECKS === "1") process.exit(0);

const files = changedFiles();
if (!files || files.length === 0) process.exit(0);

const failures = [];

// ---------- frontend ----------
const fe = join(root, "frontend");
const feFiles = files.filter((f) => f.startsWith("frontend/") && /\.(ts|tsx|js|jsx|mjs)$/.test(f));
if (feFiles.length && existsSync(join(fe, "tsconfig.json"))) {
  const tsc = join(fe, "node_modules", "typescript", "bin", "tsc");
  if (existsSync(tsc)) {
    const r = run(process.execPath, [tsc, "--noEmit", "--pretty", "false"], fe);
    if (!r.ok) failures.push(`frontend type check failed (cd frontend && npx tsc --noEmit):\n${tail(r.out)}`);
  }
}

// ---------- backend ----------
const be = join(root, "backend");
const beFiles = files.filter((f) => f.startsWith("backend/") && f.endsWith(".py"));
const venvBin = join(be, ".venv", isWin ? "Scripts" : "bin");
const py = join(venvBin, isWin ? "python.exe" : "python");
if (beFiles.length && existsSync(py)) {
  const ruff = join(venvBin, isWin ? "ruff.exe" : "ruff");
  const pyFiles = beFiles.map((f) => f.slice("backend/".length)).filter((f) => existsSync(join(be, f)));
  if (existsSync(ruff) && pyFiles.length) {
    // E9 syntax errors, F63/F7 invalid comparisons and statements, F82 undefined names: real bugs only.
    const r = run(ruff, ["check", "--select", "E9,F63,F7,F82", "--output-format", "concise", ...pyFiles], be);
    if (!r.ok) failures.push(`backend ruff found real errors (cd backend && uv run ruff check --select E9,F63,F7,F82):\n${tail(r.out)}`);
  }
  if (existsSync(join(be, "app", "main.py"))) {
    const r = run(py, ["-c", "import app.main"], be, 60000);
    if (!r.ok) failures.push(`backend does not start: \`import app.main\` failed (cd backend && uv run python -c "import app.main"):\n${tail(r.out, 25)}`);
  }
}

if (failures.length === 0) process.exit(0);

let msg =
  "Checks failed on the files you changed. Fix these before you finish " +
  "(stay inside your owner's folder; if the error is in someone else's area, report it instead of editing):\n\n" +
  failures.join("\n\n");
if (msg.length > LIMIT) msg = msg.slice(0, LIMIT) + "\n...(truncated)";
process.stderr.write(msg + "\n");
process.exit(2);
