"""Local-git remediation adapter (backend/app/adapters/git_pr.py), labelled "simulated: local repository": a real git
repository under backend/data/gitops-repo stands in for the configuration repository a GitOps controller watches.

Full Flow:
  STEP 1: seed — write the object YAML at its values before the first change, then replay each change as a commit
  STEP 2: open_pr — a branch with one revert commit (field-level when the revert plan says so); close_pr deletes it
  STEP 3: run_ci — simulated CI: the YAML parses, restored fields have the old value, kept fields are untouched
  STEP 4: merge — `git merge --no-ff` on approval; revert_merge undoes it with a new commit (compensation)
  STEP 5: confirm_sync — simulated controller sync of the merged revision (no cluster here)
These methods are the port domain/saga.py calls. git runs through subprocess; no GitPython dependency.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

LABEL = "simulated: local repository"
SYNC_LABEL = "simulated: controller sync (no cluster)"
DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "gitops-repo"
MAIN = "main"
GIT_TIMEOUT_SECONDS = 30  # a hung git command fails the saga step instead of hanging the worker
SEED_FILE = "cha-bagan-seed.json"   # kept inside .git/, so it is never part of the repository content
PLATFORM_AUTHOR = ("cha-bagan-ops-bot", "cha-bagan-ops-bot@kolapata.example")
# Isolated from the user's git config: no signing, no hooks, no line-ending rewrites, a fixed branch name.
GIT_OPTIONS = ["-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "core.hooksPath=.git/no-hooks",
               "-c", f"init.defaultBranch={MAIN}"]
GIT_ENV_DROP = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
# Commit messages go through a file (git commit -F), never the command line (Windows caps it at ~32k chars).
MESSAGE_CAP = 2000


# --------------------------------------------------------------------
# SHARED HELPERS: YAML (nested string mappings only)
# --------------------------------------------------------------------

def set_field(tree: dict, field: str, value: str) -> None:
    """Set a dotted field path (trafficPolicy.connectionPool.tcp.maxConnections) in a nested dict (no path: no-op)."""
    if not field:
        return
    node = tree
    parts = field.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def read_field(tree: dict, field: str) -> str | None:
    """Return the value at a dotted field path, or None."""
    node: object = tree
    for part in field.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, str) else None


def emit_yaml(tree: dict, depth: int = 0) -> list[str]:
    """Return YAML lines for a nested mapping of strings (values are always quoted)."""
    lines: list[str] = []
    for key in sorted(tree):
        value = tree[key]
        pad = "  " * depth
        if isinstance(value, dict):
            lines.append(f"{pad}{key}:")
            lines.extend(emit_yaml(value, depth + 1))
        else:
            lines.append(f"{pad}{key}: {json.dumps(str(value))}")
    return lines


def parse_yaml(text: str) -> dict:
    """Parse the YAML emit_yaml writes (two-space indent, quoted scalars); raise ValueError on anything else."""
    root: dict = {}
    stack: list[tuple[int, dict]] = [(-1, root)]
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        depth = (len(raw) - len(raw.lstrip(" "))) // 2
        key, sep, rest = raw.strip().partition(":")
        if not sep:
            raise ValueError(f"not a mapping line: {raw!r}")
        while stack[-1][0] >= depth:
            stack.pop()
        parent = stack[-1][1]
        if rest.strip():
            parent[key] = json.loads(rest.strip())
            continue
        parent[key] = {}
        stack.append((depth, parent[key]))
    return root


# --------------------------------------------------------------------
# SHARED HELPERS: GIT
# --------------------------------------------------------------------

def build_git_env(author: tuple[str, str] | None, when: str | None) -> dict:
    """Return the environment for one git call: identity and date set explicitly, outer repo variables removed."""
    env = dict(os.environ)
    for key in GIT_ENV_DROP:
        env.pop(key, None)
    name, email = author or PLATFORM_AUTHOR
    env.update({"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
                "GIT_COMMITTER_NAME": PLATFORM_AUTHOR[0], "GIT_COMMITTER_EMAIL": PLATFORM_AUTHOR[1]})
    if when:
        env["GIT_AUTHOR_DATE"] = when
        env["GIT_COMMITTER_DATE"] = when
    return env


def split_identity(text: str | None) -> tuple[str, str]:
    """Return (name, email) from "farhana.akter@kolapata.example" or "unknown <dev@laptop.local>"."""
    value = (text or "unknown").strip()
    if "<" in value and value.endswith(">"):
        name, _, email = value[:-1].partition("<")
        return name.strip() or email, email
    return value.split("@")[0], value if "@" in value else f"{value}@unknown.local"


class LocalGitRemediation:
    """The Remediation port over a local git repository (one repository per incident or scenario)."""

    def __init__(self, repo_dir: Path | str | None = None) -> None:
        self.repo = Path(repo_dir) if repo_dir else DATA_DIR / "default"

    # ----------------------------------------------------------------
    # GIT CALLS
    # ----------------------------------------------------------------

    def git(self, *args: str, author: tuple[str, str] | None = None, when: str | None = None) -> str:
        """Run one git command in the repository and return its stdout; raise RuntimeError with stderr on failure."""
        command = ["git", *GIT_OPTIONS, *args]
        try:
            done = subprocess.run(command, cwd=self.repo, capture_output=True, text=True, encoding="utf-8",
                                  env=build_git_env(author, when), check=False, timeout=GIT_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f'git {" ".join(args)} timed out after {GIT_TIMEOUT_SECONDS} s') from exc
        if done.returncode != 0:
            raise RuntimeError(f'git {" ".join(args)} failed: {done.stderr.strip() or done.stdout.strip()}')
        return done.stdout.strip()

    def head(self, ref: str = "HEAD") -> str:
        """Return the full commit id of a ref."""
        return self.git("rev-parse", ref)

    def branch_exists(self, branch: str) -> bool:
        """Return True when a local branch exists."""
        return bool(self.git("branch", "--list", branch))

    def read_tree(self, path: str, ref: str = MAIN) -> dict:
        """Return the parsed object file at a ref."""
        return parse_yaml(self.git("show", f"{ref}:{path}"))

    def write_file(self, path: str, tree: dict) -> None:
        """Write the object file and stage it."""
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"# {LABEL}\n" + "\n".join(emit_yaml(tree)) + "\n", encoding="utf-8", newline="\n")
        self.git("add", path)

    def write_and_commit(self, path: str, tree: dict, message: str, author: tuple[str, str] | None,
                         when: str | None) -> str:
        """Write the object file, commit it, and return the new commit id."""
        self.write_file(path, tree)
        self.commit_with_message(message, author, when)
        return self.head()

    def commit_with_message(self, message: str, author: tuple[str, str] | None, when: str | None) -> None:
        """Commit the staged files with the message read from a temp file, capped at MESSAGE_CAP characters."""
        text = (message or "change")[:MESSAGE_CAP]
        handle, name = tempfile.mkstemp(prefix="cha-msg-", suffix=".txt")
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
                out.write(text)
            self.git("commit", "-q", "-F", name, author=author, when=when)
        finally:
            os.unlink(name)

    # ----------------------------------------------------------------
    # STEP 1: SEED
    # ----------------------------------------------------------------

    def read_seed(self) -> dict | None:
        """Return the record of an earlier seed (fixture commit -> local commit), or None."""
        path = self.repo / ".git" / SEED_FILE
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def build_initial_tree(self, finding: dict, records: list[dict]) -> dict:
        """Return the object as it was before the first change: each field at its first `previous` value."""
        kind, _, name = str(finding.get("object") or "Object/unknown").partition("/")
        tree: dict = {"kind": kind, "metadata": {"name": name}, "spec": {}}
        for record in reversed(records):
            if record.get("previous") is not None and record.get("field"):
                set_field(tree["spec"], record["field"], str(record["previous"]))
        return tree

    def seed(self, finding: dict, records: list[dict]) -> dict:
        """Create the repository from the git change records of the finding's file (time order) and return the
        commit map. Seeding twice returns the first seed: the repository is the source of truth once written."""
        existing = self.read_seed()
        if existing:
            return existing
        self.repo.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q")
        path = finding["path"]
        tree = self.build_initial_tree(finding, records)
        first_at = records[0]["at"] if records else None
        base = self.write_and_commit(path, tree, f"initial: {path} before the fixture's changes", None, first_at)
        commits: dict[str, str] = {}
        for record in records:
            if not record.get("field"):
                continue  # no field path: nothing to write; the change stays a gap for manual review
            set_field(tree["spec"], record["field"], str(record["current"]))
            sha = record["change_event"]
            # One commit that changed two fields arrives as two records with the same sha: amend, not a new commit.
            if sha in commits:
                self.write_file(path, tree)
                self.git("commit", "-q", "--amend", "--no-edit", author=split_identity(record.get("author")),
                         when=record.get("at"))
                commits[sha] = self.head()
                continue
            commits[sha] = self.write_and_commit(path, tree, record.get("message") or sha,
                                                 split_identity(record.get("author")), record.get("at"))
        seed = {"repo": str(self.repo), "path": path, "base": base, "commits": commits, "label": LABEL}
        (self.repo / ".git" / SEED_FILE).write_text(json.dumps(seed, indent=1), encoding="utf-8")
        return seed

    # ----------------------------------------------------------------
    # STEP 2: OPEN / CLOSE THE PR
    # ----------------------------------------------------------------

    def describe_revert(self, revert: dict) -> str:
        """Return the revert commit message: what it restores and what it keeps."""
        fields = ", ".join(f"{f}={v}" for f, v in revert["set"].items())
        title = f'Revert {revert["commit"]}: restore {fields}'
        if revert["mode"] == "field_patch":
            title = f'Field-level revert of {revert["commit"]}: restore {fields}'
        return f'{title}\n\n{revert["reason"]}\n\n{LABEL}'

    def open_pr(self, revert: dict, action: dict) -> dict:
        """Open the PR as a branch with one commit that sets only the revert's fields (idempotent per action)."""
        branch = f'revert/{revert["commit"]}-{action["hash"][:8]}'
        if not self.branch_exists(branch):
            self.git("checkout", "-q", "-b", branch, MAIN)
            local = ((self.read_seed() or {}).get("commits") or {}).get(revert["commit"])
            if revert["mode"] == "plain_revert" and local:
                self.git("revert", "--no-edit", local)
            else:
                tree = self.read_tree(revert["path"], branch)
                for field, value in revert["set"].items():
                    if not field:
                        continue
                    set_field(tree["spec"], field, str(value))
                self.write_and_commit(revert["path"], tree, self.describe_revert(revert), None, None)
            self.git("checkout", "-q", MAIN)
        diff = self.git("diff", f"{MAIN}...{branch}")
        return {"ok": True, "pr": branch, "commit": self.head(branch), "mode": revert["mode"], "diff": diff,
                "label": LABEL, "reason": f'PR {branch} opened ({revert["mode"]}, {LABEL})'}

    def close_pr(self, pr: str) -> dict:
        """Close the PR: delete its branch (main was never changed by it)."""
        if self.branch_exists(pr):
            self.git("branch", "-q", "-D", pr)
        return {"ok": True, "reason": f"PR {pr} closed and its branch deleted"}

    # ----------------------------------------------------------------
    # STEP 3: CI
    # ----------------------------------------------------------------

    def run_ci(self, pr: str, revert: dict) -> dict:
        """Simulated CI on the PR branch: the file parses, restored fields match, kept fields are unchanged."""
        try:
            tree = self.read_tree(revert["path"], pr)
        except (RuntimeError, ValueError) as error:
            return {"ok": False, "reason": f"CI: {revert['path']} does not parse: {error}", "label": LABEL}
        checks: list[dict] = []
        for field, value in revert["set"].items():
            checks.append({"check": f"restored {field}", "ok": read_field(tree["spec"], field) == str(value)})
        for kept in revert["keep"]:
            same = read_field(tree["spec"], kept["field"]) == str(kept["value"])
            checks.append({"check": f'kept {kept["field"]} from {kept["commit"]}', "ok": same})
        failed: list[str] = []
        for check in checks:
            if not check["ok"]:
                failed.append(check["check"])
        reason = f"CI passed ({len(checks)} checks)" if not failed else "CI failed: " + ", ".join(failed)
        return {"ok": not failed, "checks": checks, "label": LABEL, "reason": reason}

    # ----------------------------------------------------------------
    # STEP 4: MERGE / UNDO THE MERGE
    # ----------------------------------------------------------------

    def merge(self, pr: str) -> dict:
        """Merge the PR into main with a merge commit (idempotent: an already merged branch is not merged again)."""
        try:
            already = subprocess.run(["git", "merge-base", "--is-ancestor", pr, MAIN], cwd=self.repo,
                                     capture_output=True, env=build_git_env(None, None), check=False,
                                     timeout=GIT_TIMEOUT_SECONDS).returncode == 0
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"git merge-base {pr} timed out after {GIT_TIMEOUT_SECONDS} s") from exc
        if not already:
            self.git("merge", "-q", "--no-ff", "-m", f"Merge PR {pr} (approved)", pr)
        revision = self.head(MAIN)
        return {"ok": True, "revision": revision, "label": LABEL, "reason": f"PR {pr} merged as {revision[:7]}"}

    def revert_merge(self, revision: str) -> dict:
        """Compensate a merge: a new commit that undoes it (history is never rewritten)."""
        self.git("revert", "--no-edit", "-m", "1", revision)
        return {"ok": True, "revision": self.head(MAIN), "reason": f"merge {revision[:7]} undone by a new commit"}

    # ----------------------------------------------------------------
    # STEP 5: SYNC
    # ----------------------------------------------------------------

    def confirm_sync(self, revision: str) -> dict:
        """Simulated sync: report the merged revision as applied (a real adapter would poll the controller)."""
        if self.head(MAIN) != revision and not self.git("branch", "--contains", revision):
            return {"ok": False, "reason": f"revision {revision[:7]} is not on {MAIN}", "label": SYNC_LABEL}
        return {"ok": True, "synced_revision": revision, "label": SYNC_LABEL,
                "reason": f"controller applied {revision[:7]} ({SYNC_LABEL})"}
