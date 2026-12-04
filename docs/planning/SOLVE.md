# SOLVE — understand the problem, then build the solution that wins

The product is what gets judged: Functionality 20, AI integration 15, UI/UX 15, Implementation 15, Relevance 5, Innovation 5 (75 of 85). Teamwork (10) is judged at the table: all four present, each explains their own part, CP1 targets met by CP2, commits from all four. `/next` and `/push` keep git in the background (straight to `main`, no pull requests).
Times are defaults. Move them when the statement or the day demands it. Each step ends with a question to answer, not a rule.

## The flow

**10:00 Understand the statement (about 20 min)**
- All four read it silently for 5 minutes. On paper each writes a one-sentence restatement, 3 assumptions and 2 ideas (kept face down until 11:40). At 10:12 compare: every disagreement becomes a question for the organizers.
- BIZ sends the statement (text or photo) to the team chat and takes the questions to the organizers.
- Leader's Claude saves the statement word for word in `docs/PROBLEM.md`, runs `/hack-understand` → `docs/KICKOFF.md` (exact requirements R1..Rn, stakeholders, hidden constraints, organizer questions, four research lanes with English and Bangla search queries), then pushes both to `main` by about 10:20 so the lanes can read them.
- FE and BE: `/next` builds the scaffold (it does not depend on the problem) while they read the statement.
- Question: do all four describe the problem the same way, and are the open questions with the organizers?

**10:20 Problem research (about 55 min), one lane per person (swap to fit)**
- A root cause (leader): problem tree, 5 whys on the top symptoms, which cause an AI product can move in a day; 15 minutes with a problem setter or mentor.
- B evidence and data (BE): 5–8 numbers with source and date, at least one for Sylhet or the division; which datasets and APIs exist and their limits.
- C current solutions (FE): government, NGO, private apps (read their 1–2 star reviews), informal workarounds; where each fails; UI patterns worth borrowing.
- D stakeholders and people (BIZ): stakeholder map with one pain card each; 3–6 short talks with people at the venue who fit the user, in Bangla, about the last time it happened (not "would you use"); one anonymised quote each.
- Once `/next` has pushed their scaffold, each types `/research <lane>` in the same window: their Claude researches with them, writes `docs/research/<lane>.md` from the template and pushes it to `main` every ~20 minutes. Every fact gets a link and a date, or a TODO.
- Leader's Claude: `/hack-research` (problem side) runs alongside: plans questions, searches, re-opens every source to verify it, fills gaps → `docs/research/ai-problem.md`.
- Question: does every stakeholder have a pain with evidence, do we know why today's solutions fail, do we have 3 verified numbers (one local) and 2 inputs from real people?

**11:15 Problem brief (about 25 min)**
- Each lane presents for 4 minutes. Pick the primary user: the hardest realistic one (low literacy, low bandwidth, Bangla only) if the statement allows.
- Leader's Claude (Fable, one session) runs `git pull --rebase --autostash origin main`, reads the four `docs/research/<lane>.md` files and `docs/research/ai-problem.md`, and writes `docs/BRIEF.md`: the problem in one sentence with no solution in it, primary user, 3 verified numbers, root causes, stakeholder pains, gap table, constraints, 5–8 "How might we" questions, open contradictions.
- Question: one primary user, one core pain, the top 2 "How might we" questions? If a free solution already works for this user, change the user, the moment or the failure we target now.

**11:40 Solution research and choice (about 60 min)**
- Paper first: 8 ideas each in 8 minutes on the top question, then reveal the 10:00 ideas, cluster into `docs/research/ideas.md`. AI-made ideas tend to look the same across teams.
- BIZ and FE show sketches of the top 2–3 to 2–3 real people: "What would you do first? What is missing?" BE tests the riskiest assumption (data coverage, Bangla voice, API access) → `docs/research/spikes.md`.
- Leader's Claude: `/hack-research` on the solution side (size quick), then `/hack-solutions` → `docs/SOLUTION.md` (concepts from 5 angles plus our paper ideas, 4 independent judges including a sceptical user, red team on the top 3). Then one prompt on Fable at max effort: the pick, a remix, what would change the decision.
- Question: highest-scoring concept, AI essential, the wow inside a hero flow of 5 steps or fewer, spike passed or a fallback ready, every requirement mapped? No agreement by 12:45: take the top-scored concept.

**12:40 Technical shaping (about 30 min)**
- All four for 15 minutes: parts, data, the AI pipeline (non-AI step, model step, trace), real vs mocked, owners, order.
- Leader's Claude: `/hack-plan` (Fable, one session): demo script backwards from the hero moment, PRD with "Problem understanding", contract, mock data, tasks with a user-story acceptance test per step, issues, and the product context in `AGENTS.md` so every Claude knows the product.
- Question: can each owner explain their first slice?

**13:10 Build in slices, test after each (Opus)**
- Order follows the demo script: hero step 1 end to end → the real AI step (schema, trace, eval cases) → the signature visual on real output → human approve/correct and the remaining steps → states, demo cache, phone width, Bangla → one bonus only if all of that is solid.
- After every slice: the Stop hook, the slice's acceptance test, `ui-verifier` for screens, the eval after any prompt or model change. BIZ tries unexpected input every hour (Bangla, messy, empty).
- `main` always runs the demo; if a push breaks it for 15 minutes, `git revert` that commit and push.
- Before checkpoints: `/hack-verify` (15:15 quick, 21:00 full, 01:30 full, 06:45 quick) → top fixes by marks per hour, then `/checkpoint N`.
- CP1 shows the understanding: persona, quote, number, gap, the decision and why, the demo script, the live skeleton with the AI step.

**When the facts change, change the plan**
Re-research with `/hack-research` (size quick, a focus, 20 minutes) and re-score the concepts when organizers clarify the scope, judges question the user or the pain, a spike fails without a fallback, data is not available by 14:00, the AI step is wrong on 3 of 5 real inputs, a free solution already does our main flow, or users would do something else first. Rough guide: user, pain and product can change until 17:00; scope until 02:00; after that only the pitch.
Unusual statements: dataset given → lane B studies the dataset itself, split before modelling, the wow is a visual of the real data. API or platform given → test access and rate limits by 11:00 and record responses into the demo cache. Hardware → simulate it behind the same interface, labelled. Not obviously AI → put the AI at the judgment step or where input is messy (voice, photo, free text), never a side chatbot. Several tracks → `/hack-understand` with the tracks, pick one by 10:35.

## The wow
- Comes from the research: the user's real moment of pain, shown going away.
- Sits inside the hero flow, not after it; it earns marks through UI/UX, AI and Functionality, not only Innovation.
- Patterns that often fit: before/after, a map or timeline of real local data, the AI's steps visible with sources, voice or photo input in Bangla, a channel people already use, a second screen for the person who acts on it.
- Avoid: chatbot wrappers, invented data, features off the flow, a demo that needs setup.

## Models, effort and ultracode
| Work | Model | Effort | How |
|---|---|---|---|
| Understand, research, brief, concepts, plan and contract (10:00–13:10) | Fable 5.2 | high | `/hack-*` workflows and one session |
| The solution choice (once, about 12:20) | Fable 5.2 | max for one prompt, then high | one session |
| Reading and checking sources inside workflows | Sonnet 5.5 | medium | set in the workflows |
| Concept generators, judges, red team | Opus 5.5 | high | inside `/hack-solutions` |
| Teammates' research lanes | their Claude: Opus 5.5 (Max) or Sonnet 5.5 (Pro) | high | one session |
| Routine frontend and backend tasks | Opus 5.5 (Sonnet 5.5 on Pro) | medium | `/next` |
| AI pipeline, contract changes, integration | Opus 5.5 | high (xhigh when stuck) | one session |
| Bug still stuck after Opus xhigh | Fable 5.2 | high, then max | fresh session with a written bug report |
| Checkpoint checks | Opus and Sonnet agents | high | `/hack-verify` |

- **Ultracode:** the four `/hack-*` commands are saved workflows; they fan out to many agents whether or not ultracode is on, exactly where multi-agent work pays. Keep session-wide ultracode off: with it on every request becomes a workflow, so quick questions during team talks get slow and use the limit faster. For a one-off fan-out, write the word `ultracode` in that prompt. With Opus, use workflows only for `/hack-verify`, bugs that cross frontend and backend, and re-research. No workflow writes app code: each owner must explain their own code.
- **Effort:** Fable at high (Anthropic advises starting there; low and medium stop early on long tasks; an independent benchmark showed no gain at xhigh). Opus at medium for routine work, high for the AI pipeline, xhigh for hard bugs, never max. Fast mode off: on a subscription it bills usage credits at twice the price.
- **Launch (leader):** `claude --model fable --effort high` at 09:30 for the thinking window; `claude --model opus --effort high` from 13:10. Your user settings start Opus 5.5 at effort "low", so always pass `--effort`.
- **Workflows on this laptop** run at most 2 agents at once by default (4 CPUs); `.claude/settings.json` raises it to 6.

## Second opinions: Codex and Antigravity (leader's laptop only)
- Helpers, never the main worker. They read and critique; they never write app code or edit the repo (each owner must explain their own code). The leader's Claude compares their answers with its own, checks every source, and writes the result. A disagreement is a reason to check, not to average.
- Run them through hive, read-only, at the highest tier, in the background: `/c/Users/Rafi/tools/hive.cmd fan <spec>` with `"tier": "max"` (Codex GPT-6.2 Astra at xhigh, Antigravity Gemini 4 Neon at xhigh). Results land in `.hive/runs/<id>/summary.md` (git-ignored). Just say "get a second opinion from Codex and Antigravity on <X>". Max-tier jobs take minutes: never wait on them.
- Where they pay off:

| When | Ask both | Why |
|---|---|---|
| about 10:05, while `/hack-understand` runs | decode `docs/PROBLEM.md` on their own: requirements with exact quotes, deliverables, constraints | a missed requirement costs Relevance and Functionality; another model family misses different things |
| about 11:50, alongside `/hack-solutions` | 3 concepts each from `docs/BRIEF.md`, then a red team of the top pick in `docs/SOLUTION.md` | other model families give other ideas, so ours look less like the other teams' |
| a bug that survives Opus at xhigh | Codex: root-cause hypotheses from the failing log and files | a second model family often sees what one misses |
| 21:00 and 06:45, with `/hack-verify` | Codex: review of the diff since the last tag | one more reviewer before CP2 and CP3 |

- Never send keys, `.env` files or anything people told us at the venue. If a helper fails (quota, login), carry on without it.

## Usage limits
- Checked 3 Dec: the weekly limit of the leader's account resets on 4 Dec at 08:59 Dhaka, so the event starts fresh. Fable also has its own weekly limit.
- Every workflow agent counts. Check `/usage` at each step. If the 5-hour bar is past 60% before `/hack-solutions`, run it with size quick. If Fable runs out: `/model opus`, `/effort xhigh`, continue.
- At the 5-hour limit Claude Code waits for the reset. A running workflow pauses and resumes only in a desktop-app Code session; in a terminal, check `/usage` before each workflow and do not count on auto-resume. Meanwhile do the human work (talks, testing, the card); urgent code goes to a teammate as a written brief.
- Send one short message around 08:00 so the 5-hour window rolls over near 13:00, when the build starts (an inference: check the reset time in `/usage`).
- Teammates use their own accounts.

## Running the workflows
- Say the options in words: "run /hack-research on the solution side, size quick, focus on Bangla voice input". Claude passes them to the workflow.
- At each step boundary (10:20, 11:15, 11:40, 12:40) say "commit and push the docs you wrote": your files reach `main` with `/push` (or the git lines in the command), nothing waits for review.

## What Claude needs from you
- The statement word for word, and every organizer clarification with its time.
- Quotes from real people (anonymised) and what you saw them do; the AI cannot produce these.
- A decision at each step's question. Prompt: "Check the <step> question against the files, list what is missing, update HANDOFF.md and DECISION_LOG.md, and give me your pick with one alternative."
- `/clear` between steps once the files are saved; the files carry the state.
- The leader's laptop on power: a running workflow stops if Claude Code closes.
