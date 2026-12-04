---
description: The teammate loop — take your next GitHub issue, build it from its brief, verify it, and push it to main with /push
argument-hint: "[issue number, optional]"
disable-model-invocation: true
---

You are working for one team member. Do the whole loop without waiting for them unless a step below says to stop.

1. **Start from the latest `main`.** `git pull --rebase --autostash origin main`. Then `gh run list --branch main --limit 1 --json databaseId,status,conclusion,displayTitle`: if the latest finished run failed, read `gh run view <id> --log-failed`. A failure in your area (job `frontend` → FE; `backend` → BE, or AI for `backend/app/ai/`; `contract` → whoever last changed `backend/app/schemas.py`) is your task now: fix it, `/push`, then continue. Someone else's failure: name it in your report and go on.
2. **Pick the task.** If `$ARGUMENTS` is an issue number, use it. Otherwise run `gh issue list --assignee @me --state open --json number,title,labels,milestone` and take the open issue with the earliest milestone and lowest number. If nothing is assigned, take the first open, unassigned issue with your area's label (`fe`, `be`, `ai`, `biz`) and assign it: `gh issue edit <n> --add-assignee @me`. Skip an issue whose brief says it waits for an issue that is still open. If there is none, say "No open task for you; ask the leader" and stop.
3. **Read the spec.** `gh issue view <n>`: the issue body is the brief (goal, files, contract, done when, how to verify). Also read `docs/DEMO_SCRIPT.md` and the endpoints you touch in `docs/API_CONTRACT.md`. Check the `Clock:` line: no feature freeze; everything stops at the 09:00 code freeze on 5 Dec. If the brief says to run `/scaffold`, follow `.claude/commands/scaffold.md` for that owner instead of steps 4–6 (it calls `/push` itself).
4. **Build.** If uncommitted files of yours are left from an earlier task, `/push` them first; leave other people's files and `docs/research/` alone. Use the matching skill: `screen` for frontend, `ai-feature` for anything in `backend/app/ai/`, the backend rules in `AGENTS.md` otherwise. Stay inside your owner's folders. If the brief needs a change in someone else's area (for example a contract change), stop and print exactly what that owner must change. If the task runs longer than about 40 minutes, `/push` each working step without the issue number.
5. **Verify like a judge.** Run it for real (dev server and the page, or `curl` against the endpoint) and check every "done when" line of the brief. For UI, have the `ui-verifier` subagent check desktop and phone width.
6. **Ship.** `/push <n>` (follow `.claude/commands/push.md`): quick checks, commit with `Closes #<n>`, pull, push to `main`.
7. **Report in four lines:** the commit hash and "pushed to main, closes #<n>"; what you verified and how; what the team member must be able to explain if a judge asks (two short points, in plain words); the next issue `/next` would pick.
