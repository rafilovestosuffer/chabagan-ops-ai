// Turns the task tables in docs/TASKS.md into GitHub issues (one per task row), with owner label,
// assignee (from .github/team.json) and checkpoint milestone. The issue body is the task's brief from the
// "## Briefs" section ("### <id> ..."), so `/next` can build the task from the issue alone. Skips rows already
// turned into issues (same title), rows with status done/cut, and empty rows. Safe to re-run after /hack-plan changes TASKS.md.
//   node scripts/tasks-to-issues.mjs [--dry-run [--show]] [--only-block N] [--file docs/TASKS.md]
//   --dry-run lists what would be created and flags tasks without a brief; --show also prints each issue body.
//   --only-block 0 at 10:07 creates just the Block 0 setup issues, before /hack-plan rewrites the rest.
// Commits pushed to main then say "Closes #<n>" (/push does it), so the issue list and milestones show progress to the judges.
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const dry = args.includes("--dry-run");
const fileArg = args.indexOf("--file");
const tasksPath = join(root, fileArg >= 0 ? args[fileArg + 1] : "docs/TASKS.md");
const onlyArg = args.indexOf("--only-block");
const onlyBlock = onlyArg >= 0 ? Number(args[onlyArg + 1]) : null;

if (!existsSync(tasksPath)) {
  console.error(`${tasksPath} not found`);
  process.exit(1);
}
const teamPath = join(root, ".github", "team.json");
const team = existsSync(teamPath) ? JSON.parse(readFileSync(teamPath, "utf8")) : {};

const LABEL = { AI: "ai", FE: "fe", BE: "be", BIZ: "biz", ALL: "team" };
const milestoneFor = (block) => (block <= 1 ? "CP1 (16:00)" : block === 2 ? "CP2 (22:00)" : "CP3 (08:00)");

// ---------- parse ----------
const tasks = [];
const briefs = {}; // task id -> brief text
let block = 0;
let heading = "";
let section = "tables"; // "tables" until "## Briefs", then "briefs"
let briefId = null;
for (const line of readFileSync(tasksPath, "utf8").split(/\r?\n/)) {
  if (/^##\s+Briefs\b/i.test(line)) {
    section = "briefs";
    continue;
  }
  if (section === "briefs") {
    const b = line.match(/^###\s+(\d+(?:\.\d+)?)\b/);
    if (b) {
      briefId = b[1];
      briefs[briefId] = [];
    } else if (/^##\s/.test(line)) {
      section = "tables";
      briefId = null;
    } else if (briefId) {
      briefs[briefId].push(line);
    }
    if (section === "briefs") continue;
  }
  const h = line.match(/^##\s+Block\s+(\d+)\s*(.*)$/i);
  if (h) {
    block = Number(h[1]);
    heading = line.replace(/^##\s+/, "").trim();
    continue;
  }
  if (!line.startsWith("|")) continue;
  const cells = line.split("|").slice(1, -1).map((c) => c.trim());
  if (cells.length < 5 || !/^\d+(\.\d+)?$/.test(cells[0])) continue; // header, separator or other tables
  const [id, owner, task, doneWhen, status] = cells;
  if (!task || /^(done|cut)$/i.test(status)) continue;
  if (onlyBlock !== null && block !== onlyBlock) continue;
  tasks.push({ id, owner: owner.toUpperCase(), task, doneWhen, block, heading });
}

if (tasks.length === 0) {
  console.log("No open tasks found in the tables.");
  process.exit(0);
}
const briefFor = (id) => (briefs[id] || []).join("\n").trim();

function bodyFor(t) {
  const brief = briefFor(t.id);
  const main = brief || `**Done when:** ${t.doneWhen || "(fill in)"}\n\nNo brief yet: ask the leader before starting.`;
  return `${main}\n\n---\nFrom \`docs/TASKS.md\`, ${t.heading}, task ${t.id}. Owner: ${t.owner}. Ship with \`/push <issue>\`.`;
}

// ---------- existing issues ----------
let existing = new Set();
if (!dry) {
  const r = spawnSync("gh", ["issue", "list", "--state", "all", "--limit", "500", "--json", "title", "--jq", ".[].title"], {
    cwd: root, encoding: "utf8", windowsHide: true,
  });
  if (r.status !== 0) {
    console.error(`gh issue list failed (is this a GitHub repo and are you logged in?):\n${r.stderr}`);
    process.exit(1);
  }
  existing = new Set(r.stdout.split("\n").map((t) => t.trim()).filter(Boolean));
}

// ---------- create ----------
let created = 0;
for (const t of tasks) {
  const title = `[${t.owner}] ${t.id} ${t.task}`;
  if (existing.has(title)) {
    console.log(`= exists   ${title}`);
    continue;
  }
  const ghArgs = ["issue", "create", "--title", title, "--body", bodyFor(t), "--milestone", milestoneFor(t.block)];
  if (LABEL[t.owner]) ghArgs.push("--label", LABEL[t.owner]);
  if (team[t.owner]) ghArgs.push("--assignee", team[t.owner]);

  if (dry) {
    const brief = briefFor(t.id) ? "brief ok" : "BRIEF MISSING";
    console.log(`+ would create  ${title}  [${brief}; label ${LABEL[t.owner] || "-"}, assignee ${team[t.owner] || "-"}, ${milestoneFor(t.block)}]`);
    if (args.includes("--show")) console.log(`${bodyFor(t).replace(/^/gm, "    ")}\n`);
    continue;
  }
  let r = spawnSync("gh", ghArgs, { cwd: root, encoding: "utf8", windowsHide: true });
  if (r.status !== 0 && team[t.owner]) {
    // the assignee may not have accepted the invite yet: create the issue without them
    const i = ghArgs.indexOf("--assignee");
    r = spawnSync("gh", ghArgs.filter((_, k) => k !== i && k !== i + 1), { cwd: root, encoding: "utf8", windowsHide: true });
    if (r.status === 0) console.log(`  (created without assignee ${team[t.owner]}; assign later)`);
  }
  if (r.status === 0) {
    created += 1;
    console.log(`+ created  ${title}  ${r.stdout.trim()}`);
  } else {
    console.log(`! failed   ${title}: ${(r.stderr || r.stdout).trim()}`);
  }
}
if (!dry) console.log(`\n${created} issue(s) created.`);
