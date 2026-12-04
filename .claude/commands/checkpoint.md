---
description: 30 min before a judging checkpoint — build the checkpoint card from git log, TASKS and the running app
argument-hint: "1|2|3"
disable-model-invocation: true
---

Checkpoint $ARGUMENTS is in about 30 minutes (CP1 16:00 = problem understanding, planning, initial development; CP2 22:00 = core functionality and technical progress; CP3 08:00 = feature completion, integration, testing, final status).

1. Run `git log --since="6 hours ago" --pretty=format:"%h %an %s"` and `git shortlog -sn` and summarise what changed and that all four members have commits. If a member has no commits since the last checkpoint, say so plainly.
2. Read `docs/TASKS.md`, `docs/PRD.md`, `docs/KICKOFF.md` (requirements R1..Rn) and `docs/DEMO_SCRIPT.md`.
3. Check the app actually runs: backend `/api/health`, frontend home page. If a browser tool (Playwright / Chrome DevTools MCP) is available, click through the hero flow and report any broken step with a screenshot. Do not fix anything in this command; list the fixes.
4. Write `docs/checkpoints/CP$ARGUMENTS.md` from `.claude/templates/checkpoint-card.md`:
   - 20-second opener for the business member
   - requirements coverage table (done / partial / planned, where to see it)
   - done since last checkpoint, each with a commit hash or screen as evidence
   - the exact click path to show now (only what works reliably)
   - next blocks until the next checkpoint, with owners
   - one honest known weakness and how we handle it
   - who answers which topic
5. List the top 3 things to fix in the next 25 minutes so the demo path is safe, smallest first.
5b. Update `HANDOFF.md` (checkpoint row and status), then `git add docs/checkpoints/CP$ARGUMENTS.md HANDOFF.md`, `git commit -m "docs: checkpoint $ARGUMENTS card"`, `git pull --rebase --autostash origin main`, `git push origin HEAD:main`.
6. When the leader confirms the app running from this checkout shows the hero flow, tag that commit: `git tag -a cp$ARGUMENTS -m "Checkpoint $ARGUMENTS" HEAD && git push origin cp$ARGUMENTS` (for CP3 the tag is `freeze`, made at 07:55, and the demo runs from that commit). Also print the GitHub milestone progress: `gh api repos/{owner}/{repo}/milestones --jq '.[] | "\(.title): \(.closed_issues) closed / \(.open_issues) open"'`.

Keep the card short enough to read from a phone in 60 seconds.
