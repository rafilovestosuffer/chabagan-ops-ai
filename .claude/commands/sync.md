---
description: Leader's integration sync (every ~2 hours) — CI on main, review of what landed since the last sync, main runs the hero flow, HANDOFF and task status updated
disable-model-invocation: true
---

Goal: `main` always runs and is always demoable, and everyone knows what is next. Run this in the leader's Lead checkout. Push your own pending work first (`/push`), then `git pull --rebase --autostash origin main`.

1. **Where things stand:** `gh run list --branch main --limit 5 --json databaseId,status,conclusion,displayTitle,createdAt`, `gh issue list --state open --json number,title,assignees,labels,milestone` and `git shortlog -sn --since="2 hours ago"`. Flag: red CI on `main` (which job, whose area), open issues assigned over 2 hours ago with no commit since, members with no commits in 2 hours or nothing assigned.
2. **Review what landed:** the range is the commits since the previous sync (`git log --grep="^docs: sync" -1 --format=%H`, then `<that hash>..HEAD`; if there is none, `HEAD~15..HEAD`). Run the `reviewer` subagent on that range. For each BLOCKER: if it sits between two areas, fix it yourself (`fix(<area>): ...`, `/push`) and tell the owner in chat; otherwise open an issue for the owner with the exact fix (`gh issue create --label blocker --label <area> --assignee <owner> --title ... --body ...`).
3. **Main runs:** start the backend, and the frontend with `npm run build && npm run start` (this also catches errors that only appear in a production build). Hit `/api/health` and have the `ui-verifier` subagent click through the hero flow. Report what works now vs. the last sync. A broken hero-flow step is a `blocker` issue for its owner, or your own fix if it sits between two areas.
4. **Write it down:** update the Status column in `docs/TASKS.md` (only status) and `HANDOFF.md` (current focus, verified status with evidence, in flight, next steps, blockers, one log line); add `DECISION_LOG.md` entries for any scope cut or change of plan. `git add` those files, `git commit -m "docs: sync <HH:MM>"`, `git pull --rebase --autostash origin main`, `git push origin HEAD:main`.
5. **Tell the team:** print a 5-line update for the chat: done, doing, blocked, next sync time, scope cuts. Add one line per member with the issue `/next` will give them.
