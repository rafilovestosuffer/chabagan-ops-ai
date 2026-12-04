---
description: Pre-demo safety check — walk the demo script, test fallbacks, offline mode and reset scripts
---

Read `docs/DEMO_SCRIPT.md`. Then verify, reporting PASS/FAIL with evidence for each line:

1. Backend and frontend start from a clean shell with the README commands only.
2. Seed/reset: the demo data reset command works and leaves the app in the exact starting state of the demo.
3. Hero flow: every click in the click path works, in order, twice in a row (use a browser tool if available; take a screenshot of each step).
4. AI path: the primary provider answers; with the primary key removed/blocked, the fallback provider answers; with the network off, the demo cache answers and the UI shows the cached badge.
5. Every screen in the flow has loading, empty and error states (no blank screen, no raw stack trace, no spinner > 3 s without progress text).
6. No secrets in git: `git ls-files | grep -i -E "\.env$|key|secret"` and scan for API-key patterns in tracked files.
7. Timing: total demo click-through fits inside 1:50 of the 3:00 slot.

Fix nothing silently: list each FAIL with the smallest fix and the owner.
