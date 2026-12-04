---
description: Send your work straight to main — stage only your task's files, run the quick checks, commit, pull with rebase, push. /next uses it; run it by hand whenever one step works.
argument-hint: "[issue number this work closes, optional]"
disable-model-invocation: true
---

<!-- Check phases adapted from affaan-m/ECC skills/verification-loop (MIT License, Copyright (c) 2026 Affaan Mustafa). -->

Commit the current work and push it to `main`. Issue it closes: $ARGUMENTS (optional; leave it out for a part-way push). Everyone pushes to `main`; folder ownership keeps pushes from colliding. Do not ask for confirmation; stop only where a step says so.

1. **Your files.** `git status --porcelain`. Your role is the issue's label (`fe`, `be`, `ai`, `biz`) or your login (`gh api user --jq .login`) in `.github/team.json`. Stage only the files this task changed inside your area (ownership table in `AGENTS.md`), by name: never `git add -A` or `git add .`. The generated `frontend/lib/api-types.ts` and `shared/openapi.json` go with a `backend/app/schemas.py` change. Leave changed files outside your area unstaged and name their owner in the report. The leader (role AI) may stage any area: planning docs and integration fixes. `docs/research/` files are pushed only by `/research`. Nothing to stage: if `git log origin/main..HEAD --oneline` lists commits of yours, go to step 4; otherwise say "nothing to push" and stop.
2. **Quick checks**, only for the folders you staged (`git diff --cached --name-only`):
   - `frontend/`: `npm run lint` and `npx tsc --noEmit` (in `frontend/`).
   - `backend/`: `uv run ruff check --select E9,F63,F7,F82 .`, `uv run python -c "import app.main"` and `uv run pytest -q` (in `backend/`).
   - `backend/app/schemas.py` staged: `node scripts/gen-types.mjs` from the repo root, then stage `frontend/lib/api-types.ts` and `shared/openapi.json`.
   - `backend/app/ai/` staged and an eval exists: run the eval for the touched feature and keep the printed numbers for the report.
   Fix failures in your own files (at most two tries each), re-stage and re-run. Still failing: do not push; report the failure and stop. (`npm run build` runs in CI after every push and in `/sync`; it is left out here to keep this fast.)
3. **Commit.** `git commit -m "<type(scope): summary>"` with a conventional type and scope `fe`, `be`, `ai` or `docs`. With an issue number add `-m "Closes #<n>"`: the push to `main` closes the issue. Keep the co-author trailer.
4. **Pull.** `git pull --rebase --autostash origin main` (this replays only your unpushed commits on top of the latest `main`). On a conflict in your own files: resolve it, `git add` those files, `git rebase --continue`. On a conflict in someone else's files: `git rebase --abort`, stop, and say whose files and what to talk about.
5. **Push.** `git push origin HEAD:main` (the same command works on `main` and in a worktree). If it is rejected because someone pushed in the meantime, repeat step 4 once and push again. Never force-push.
6. **Report** in two lines: the commit hash, files and "pushed to main" (plus "closes #<n>"); the checks you ran and their results. CI starts on GitHub; `/next` reads its result before the next task.
