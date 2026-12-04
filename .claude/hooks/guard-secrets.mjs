// Blocks a commit that would put an API key or a .env file into git.
// Two ways it runs:
//   1. Claude Code PreToolUse hook (matcher "Bash"): reads the tool call from stdin; only acts on `git commit`.
//      Scans everything that could end up in the commit (tracked changes + untracked, non-ignored files).
//      Exit 2 = the Bash call is blocked and the agent sees why.
//   2. Git pre-commit hook for every human and every agent (Claude Code, terminal, any other tool):
//      `.githooks/pre-commit` runs `node .claude/hooks/guard-secrets.mjs --git` and scans the staged diff only.
//      Enable once per clone: git config core.hooksPath .githooks
import { spawnSync } from "node:child_process";
import { readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const PATTERNS = [
  ["Google / Gemini API key", /AIza[0-9A-Za-z_\-]{35}/],
  ["Groq API key", /gsk_[A-Za-z0-9]{40,}/],
  ["OpenRouter API key", /sk-or-v1-[A-Za-z0-9]{32,}/],
  ["Anthropic API key", /sk-ant-[A-Za-z0-9_\-]{32,}/],
  ["OpenAI API key", /sk-(proj-)?[A-Za-z0-9_\-]{40,}/],
  ["GitHub token", /gh[pousr]_[A-Za-z0-9]{36,}/],
  ["Hugging Face token", /hf_[A-Za-z0-9]{30,}/],
  ["private key", /-----BEGIN [A-Z ]*PRIVATE KEY-----/],
];
const ENV_FILE = /(^|\/)\.env(\..+)?$/;
const ENV_OK = /(^|\/)\.env\.example$/;

const gitMode = process.argv.includes("--git");
const root = process.env.CLAUDE_PROJECT_DIR || process.cwd();

function git(args) {
  const r = spawnSync("git", args, { cwd: root, encoding: "utf8", maxBuffer: 64 * 1024 * 1024, windowsHide: true });
  return r.status === 0 ? r.stdout : "";
}

if (!gitMode) {
  let input = {};
  try {
    input = JSON.parse(readFileSync(0, "utf8") || "{}");
  } catch {
    process.exit(0);
  }
  const cmd = String(input?.tool_input?.command || "");
  if (!/\bgit\b[^\n]*\bcommit\b/.test(cmd)) process.exit(0);
}

const problems = [];

// 1. .env files about to be committed
const names = gitMode
  ? git(["diff", "--cached", "--name-only", "--diff-filter=AM"])
  : git(["diff", "--cached", "--name-only", "--diff-filter=AM"]) +
    git(["diff", "--name-only", "--diff-filter=AM"]) +
    git(["ls-files", "--others", "--exclude-standard"]);
for (const f of names.split("\n").filter(Boolean)) {
  if (ENV_FILE.test(f) && !ENV_OK.test(f)) problems.push(`${f}: .env files must never be committed (keep it git-ignored)`);
}

// 2. key patterns in added lines
function scan(label, text) {
  for (const [kind, re] of PATTERNS) {
    if (re.test(text)) problems.push(`${label}: looks like a ${kind}`);
  }
}

const diff = gitMode
  ? git(["diff", "--cached", "-U0"])
  : git(["diff", "--cached", "-U0"]) + "\n" + git(["diff", "-U0"]);
let current = "";
for (const line of diff.split("\n")) {
  if (line.startsWith("+++ ")) current = line.slice(6);
  else if (line.startsWith("+") && !line.startsWith("+++")) scan(current, line);
}

if (!gitMode) {
  for (const f of git(["ls-files", "--others", "--exclude-standard"]).split("\n").filter(Boolean)) {
    try {
      const p = join(root, f);
      if (statSync(p).size > 1024 * 1024) continue;
      scan(f, readFileSync(p, "utf8"));
    } catch {
      // unreadable file: skip
    }
  }
}

if (problems.length === 0) process.exit(0);

const unique = [...new Set(problems)].slice(0, 15);
process.stderr.write(
  "Commit blocked: possible secret.\n" +
    unique.map((p) => `- ${p}`).join("\n") +
    "\nMove the value into a git-ignored .env file, read it with os.getenv / process.env, and unstage the file.\n" +
    "If a real key was already pushed, revoke it in the provider's console now.\n"
);
process.exit(gitMode ? 1 : 2);
