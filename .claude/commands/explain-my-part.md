---
description: Study sheet so a member can explain their own code to judges without saying "the AI wrote it"
argument-hint: "AI|FE|BE|BIZ  (or a folder path)"
---

The judges may question each team member about their own contribution and ask for technical explanations. Make a study sheet for: $ARGUMENTS

1. Find the files this member owns (AGENTS.md ownership table + `git log --author` for their commits). List them with one line each.
2. Explain the data flow through their part in plain words: input → main functions → output, with file:line references. Use a small diagram if it helps.
3. For the 5 most important functions/components: what it does, why it is written that way, one alternative we did not choose and why.
4. Write 8 likely judge questions about this part (including "why this library", "what happens if X fails", "how would this scale", "what did you build vs reuse") with short, honest answers. Never claim 100 % accuracy.
5. Point out anything in their code that is hard to explain or looks copy-pasted, and suggest a simplification the owner can make (do not edit it yourself).

Write to `docs/explain/$ARGUMENTS.md`. Plain language; the member reads it in 10 minutes.
