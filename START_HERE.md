# START HERE — AI Builders Hackathon 2026 finale (4–5 Dec)

**The solution wins, so the day follows [`docs/SOLVE.md`](docs/SOLVE.md):** understand the statement, research the problem and the people, choose the solution, then build in tested slices. Everything below is setup that runs in the background.

## For every teammate: the whole workflow
1. **Type `/next`.** It takes your next GitHub issue (the issue holds the full brief), builds it, checks it and pushes it straight to `main` with `/push`, which closes the issue. Read its 4-line report, then type `/next` again. At 10:15 your first issue is the scaffold.
2. **10:20–11:15, research:** while the scaffold runs, read the statement and `docs/KICKOFF.md`. When `/next` reports, type `/research A`, `B`, `C` or `D` (your lane from `docs/SOLVE.md`) in the same window. It researches with you, writes `docs/research/<lane>.md` and pushes it to `main` for the leader. Never type `/plan` (that is Claude Code's built-in plan mode).
3. **Any time one step works:** `/push` sends it to `main` (only your own files, after the quick checks).
4. **Before each checkpoint:** `/explain-my-part` with your role, and read the sheet it writes.

Everything else runs by itself: Claude checks its own code before it finishes, secrets can't be committed, CI tests every push and `/next` tells you if your part went red, common commands don't ask for permission, and every prompt carries the time left to the next deadline. If `/next` stops and asks something, answer it or ask the leader.

---

## Tonight (3 Dec), every laptop
The leader sends `setup/check-setup.ps1` and `setup/scaffold.mjs` to the team chat.
1. `powershell -ExecutionPolicy Bypass -File check-setup.ps1` and fix every `[MISSING]`.
2. `git config --global user.email` must be an email verified on your GitHub account, or your commits won't count as yours.
3. `node scaffold.mjs warm` (about 10 minutes): downloads every package tomorrow needs, then deletes what it made.

## 08:30 check-in
Run `check-setup.ps1` on venue Wi-Fi. Ask the organizers: own laptop for the final and which projector connector; checkpoint visit length; must the repo be public?

## 10:00 — leader
```powershell
cd "C:\Users\Rafi\Desktop\hack prep"
git init -b main
git config core.hooksPath .githooks
git add -A
git status          # must NOT list any .env file
git commit -m "chore: team process kit (agent rules, checks, CI, doc templates) prepared before the event; no application code"
gh repo create <repo-name> --private --source . --remote origin --push
node setup/repo-setup.mjs --repo <your-user>/<repo-name> --ai <your-user> --fe <fe-user> --be <be-user> --biz <biz-user>
git add .github; git commit -m "chore: team usernames"; git push
node scripts/tasks-to-issues.mjs --only-block 0
```
BIZ sends the statement (text or photo) to the team chat. The leader's Claude saves it word for word in `docs/PROBLEM.md`, runs `/hack-understand`, and pushes `PROBLEM.md` and `KICKOFF.md` to `main` by about 10:20 so everyone's `/research` can read its lane. All four read the requirements together.

**Teammates at 10:00:** accept the GitHub invite → `gh repo clone <leader>/<repo-name>` → `cd` into it → `git config core.hooksPath .githooks` → `claude`. Say yes to "trust this folder" (otherwise the pre-approved commands are ignored), to the `playwright` server and to the plugins.

## 10:00–13:10 understand, research, choose (leader)
Follow `docs/SOLVE.md`: `/hack-understand` → four research lanes plus `/hack-research` → `docs/BRIEF.md` → paper ideas, `/hack-solutions` and the choice → `/hack-plan <concept>`, which writes the plan, the contract and a brief per task, merges them and creates the issues. From then on everyone runs `/next`.

## Leader's two Claude sessions
- **Lead** (this folder, stays on `main`): `claude --model fable --effort high` from 09:30 for the `/hack-*` workflows, the brief and `/hack-plan`; from 13:10 `claude --model opus --effort high` for `/sync`, `/checkpoint`, `/hack-verify` and integration fixes (`fix(...)` commits, pushed with `/push`).
- **Builder** (a new session in the Claude app with "worktree" on, Opus at high): runs `/next` for your own AI issues; `/push` sends its commits to `main` with `git push origin HEAD:main`. A worktree is a fresh copy: the first time, ask Claude to run `npm install` in `frontend/` and `uv sync` in `backend/` there. `.worktreeinclude` copies `backend/.env` into it.

## Leader's rhythm
| When | What |
|---|---|
| every ~2 h | `/sync` (also updates `HANDOFF.md` and the task status) |
| 15:15 · 21:00 · 01:30 · 06:45 | `/hack-verify` (quick, full, full, quick): rubric estimate and the top fixes |
| 15:30 · 21:30 · 07:30 | `/checkpoint 1` · `2` · `3`, then tag `cp1` · `cp2` · (`freeze` at 07:55) |
| after each checkpoint visit | BIZ writes every judge question and suggestion into `docs/FAQ.md`; cheap suggestions become issues for the next visit |
| before CP2 and CP3 | the `silent-failure-hunter` subagent |
| 02:00 and 07:30 | `/demo-check`; no new features after 02:00 |
| final demo | `npm run build && npm run start` from the `freeze` commit |

## If something breaks
- A check fails because the check itself is broken (not the code): restart Claude with `$env:SKIP_CHECKS="1"; claude` and tell the leader.
- `repo-setup` says the ruleset is not available: nothing changes for the team (it only blocks force-push and deletion of `main`, which the Claude settings also block).
- `/push` stops on a conflict in someone else's files: talk to that owner for one minute, then run `/push` again.
- A scaffold step fails on the network: switch to the hotspot and run it again.
- `main` broken near a checkpoint: demo from the last tag in a second folder.

## What is where
`AGENTS.md` + `CLAUDE.md` (rules every Claude session loads) · `HANDOFF.md` (live state) · `DECISION_LOG.md` · `docs/` (rules, problem, plan, contract, demo script, FAQ, eval) · `.claude/` (commands, workflows, reviewers, checks, settings) · `.github/` (CI) · `scripts/`, `setup/`.
