---
description: 10:00 decode of the problem statement in one session (fallback when /hack-understand cannot run) — requirements, stakeholders, constraints, organizer questions, research lanes; no solutions yet
argument-hint: "[path to problem statement, default docs/PROBLEM.md]"
disable-model-invocation: true
---

Prefer `/hack-understand` (several independent readers plus a quote check). Use this command when workflows are unavailable.

Read the problem statement at: $ARGUMENTS (if empty, `docs/PROBLEM.md`) line by line, plus any data or API documents the organizers gave. Do not propose solutions yet and do not write code. Team: AI lead (Python), frontend (Next.js), backend (FastAPI), business & communication; rubric /85: Relevance 5, Functionality 20, Implementation 15, UI/UX 15, AI integration 15, Teamwork 10, Innovation 5.

Write `docs/KICKOFF.md`, about two pages:
1. The statement in one sentence, and its type (broad theme, narrow spec, dataset given, API given, hardware, several tracks, not obviously AI).
2. Requirements R1..Rn: the exact words in quotes, must or should; then deliverables, submission method and deadline. Re-read the statement and check every quote word for word.
3. Hidden constraints (language, literacy, connectivity, devices, cost, privacy, regulation, given data, deployment).
4. Stakeholders: who, their situation in Bangladesh, the pain we expect (a hypothesis) and how to check it fast.
5. Questions for the organizers Q1..Qn, most important first.
6. Research lanes A root cause, B evidence and data, C current solutions, D stakeholders and people: goal, 5 questions, search queries in English and Bangla, sources to try.
7. What the judges will likely reward and what would look shallow.

Then print a 10-line summary.
