// One-time GitHub setup for the competition repo (leader runs it at ~10:05, after `gh repo create`).
//   node setup/repo-setup.mjs --repo OWNER/NAME --ai USER --fe USER --be USER --biz USER [--dry-run]
// Local:  writes .github/team.json (usernames, used by scripts/tasks-to-issues.mjs for assignees).
// GitHub: merge commits only, delete branch after merge (in case anyone opens a PR),
//         invites the three teammates with write access, creates labels and the CP1/CP2/CP3 milestones,
//         and guards main with a ruleset: no force-push, no deletion. Everyone pushes straight to main
//         (no pull requests, CI is an alarm, not a gate); repo admins (the leader) can bypass.
// Rulesets on a PRIVATE repo need GitHub Pro/Team (free for students via the GitHub Student Developer Pack).
// If GitHub refuses, the script says so and the team follows the same rules by convention.
import { spawnSync } from "node:child_process";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const opt = (name) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : undefined;
};
const dry = args.includes("--dry-run");
const repo = opt("repo");
const team = { AI: opt("ai"), FE: opt("fe"), BE: opt("be"), BIZ: opt("biz") };

if (!repo || Object.values(team).some((u) => !u)) {
  console.error("usage: node setup/repo-setup.mjs --repo OWNER/NAME --ai USER --fe USER --be USER --biz USER [--dry-run]");
  process.exit(1);
}

function gh(ghArgs, input) {
  const shown = `gh ${ghArgs.map((a) => (/\s/.test(a) ? `"${a}"` : a)).join(" ")}`;
  if (dry) {
    console.log(`[dry-run] ${shown}${input ? "  <<< " + input.slice(0, 80) + "..." : ""}`);
    return { ok: true, out: "" };
  }
  const r = spawnSync("gh", ghArgs, { encoding: "utf8", input, windowsHide: true });
  const out = `${r.stdout || ""}${r.stderr || ""}`.trim();
  return { ok: r.status === 0, out };
}

function step(title, fn) {
  process.stdout.write(`- ${title} ... `);
  const msg = fn();
  console.log(msg || "ok");
}

// ---------- local files ----------
step("write .github/team.json", () => {
  if (!dry) writeFileSync(join(root, ".github", "team.json"), JSON.stringify(team, null, 2) + "\n");
});

// ---------- repository settings ----------
step("merge settings (merge commits only, delete merged branches)", () => {
  const r = gh(["repo", "edit", repo, "--enable-merge-commit", "--enable-squash-merge=false",
    "--enable-rebase-merge=false", "--delete-branch-on-merge"]);
  return r.ok ? "ok" : `FAILED: ${r.out}`;
});

for (const role of ["FE", "BE", "BIZ"]) {
  step(`invite ${team[role]} (${role}) with write access`, () => {
    const r = gh(["api", "-X", "PUT", `repos/${repo}/collaborators/${team[role]}`, "-f", "permission=push"]);
    return r.ok ? "invited (they must accept the invite)" : `FAILED: ${r.out}`;
  });
}

const labels = [
  ["ai", "8b5cf6", "AI/ML lead"], ["fe", "0ea5e9", "frontend"], ["be", "22c55e", "backend"],
  ["biz", "f59e0b", "business & communication"], ["team", "64748b", "whole team"],
  ["blocker", "ef4444", "blocks the hero flow"], ["demo-path", "eab308", "on the demo click path"],
];
step(`labels (${labels.map((l) => l[0]).join(", ")})`, () => {
  const failed = labels.filter(([n, c, d]) =>
    !gh(["label", "create", n, "--color", c, "--description", d, "--force", "--repo", repo]).ok);
  return failed.length ? `FAILED for ${failed.map((l) => l[0]).join(", ")}` : "ok";
});

// Asia/Dhaka is UTC+6: CP1 16:00 -> 10:00Z, CP2 22:00 -> 16:00Z, CP3 08:00 (5 Dec) -> 02:00Z.
const milestones = [
  ["CP1 (16:00)", "2026-12-04T10:00:00Z", "Problem understanding, planning, initial development"],
  ["CP2 (22:00)", "2026-12-04T16:00:00Z", "Core functionality and technical progress"],
  ["CP3 (08:00)", "2026-12-05T02:00:00Z", "Feature completion, integration, testing, final status"],
];
for (const [title, due, description] of milestones) {
  step(`milestone ${title}`, () => {
    const r = gh(["api", "-X", "POST", `repos/${repo}/milestones`, "-f", `title=${title}`,
      "-f", `due_on=${due}`, "-f", `description=${description}`]);
    if (r.ok) return "ok";
    return /already_exists/.test(r.out) ? "already exists" : `FAILED: ${r.out}`;
  });
}

const ruleset = {
  name: "main: no force-push, no deletion",
  target: "branch",
  enforcement: "active",
  bypass_actors: [{ actor_id: 5, actor_type: "RepositoryRole", bypass_mode: "always" }],
  conditions: { ref_name: { include: ["~DEFAULT_BRANCH"], exclude: [] } },
  rules: [{ type: "deletion" }, { type: "non_fast_forward" }],
};
step("protect main (ruleset)", () => {
  const r = gh(["api", "-X", "POST", `repos/${repo}/rulesets`, "--input", "-"], JSON.stringify(ruleset));
  if (r.ok) return "ok";
  if (/already exists|Name must be unique/i.test(r.out)) return "already exists";
  if (/Upgrade to GitHub Pro|403/i.test(r.out)) {
    return "NOT AVAILABLE on this plan for a private repo. Options: GitHub Pro (Student Pack), a public repo, or follow the rules by convention.";
  }
  return `FAILED: ${r.out}`;
});

console.log(
  "\nNext: commit .github/team.json, push, and ask the three teammates to accept the invite.\n" +
    "Each member, once after cloning: git config core.hooksPath .githooks"
);
