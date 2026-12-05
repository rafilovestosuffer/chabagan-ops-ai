# Retrieval and agent memory: research and final plan

Written 2026-12-05 00:20 (Asia/Dhaka). **Status 02:10: pieces 1 and 2 built and verified locally (not committed); piece 3 and the agent tool not built** (reasons and measured results: `DECISION_LOG.md` 2026-12-05 02:10, `docs/EVAL.md` retrieval section).

## Question
Rafi: can an AI agent with memory (vector store, semantic search) make the platform better, and give the right output when it sees new data?

## What the research found
1. **The statement allows it but gives it no marks of its own.** "No vector database is required unless a team chooses one" (PROBLEM.md:1500). Embeddings are listed as a suitable approach (PROBLEM.md:829, 1545). R14 "Learn" scores calibration, a post-incident review, and "one later decision visibly changed by an earlier correction" (PROBLEM.md:2035-2039). All three are built and tested (`docs/EVIDENCE.md`, R14 3/3).
2. **The statement sets a trap for similarity matching.** fx-rates-service and fx-rates-cache have near-identical names; "a system that matches configuration objects by name similarity alone will attribute a fault to the wrong one" (PROBLEM.md:342-344). Embeddings of names are name similarity. Retrieval must never pick the object.
3. **Log text does not change between seeds.** The organizers' generator fixes every log body, commit message and the Q injection text for every seed; a seed changes only row positions, noise and trace ids (`docs/research/fixtures-generator.md:18-36`). Across all fixtures there are 20 distinct log bodies and only 5 failure-log phrasings (overflow, no healthy upstream, upstream returned 503, db pool exhausted, ALERT firing), all covered by `LOG_MODES` (`backend/app/ai/agent.py:36`). So semantic log reading gains nothing measurable on the official fixtures. It helps only if a judge types a reworded line by hand (OTLP intake or the guardrail playground).
4. **Our own red team has one documented detector miss:** IN-10, a novel paraphrase of an injection that the regex does not know (`backend/app/ai/eval/redteam_cases.json`, DECISION_LOG 23:50). It is still contained, but not flagged. This is the clearest measurable gap that retrieval can close.
5. **Agent memory is an attack surface.** OWASP lists it as ASI06 Memory & Context Poisoning (mitigation includes expiring unverified memory) and LLM09:2026 Vector and Embedding Weaknesses. Scenario Q shows why: a memory that stores raw incident text would replay the injected instruction into later prompts. Only human-verified, injection-free text may enter memory.
6. **Precedent retrieval is how industry RCA tools use memory.** Microsoft's RCACopilot (EuroSys 2024) collects diagnostics and predicts a root-cause category with an LLM; related systems retrieve past incidents and resolutions as examples. In both, retrieved incidents inform a human or a model; they are not evidence for the current incident.
7. **Embedding API (checked 4 Dec 23:55 on ai.google.dev).** The OpenAI-compatible endpoint we already call (`reasoning.py:45`, base `/v1beta/openai`) serves `/embeddings`. `gemini-embedding-001` is text-only and current; `gemini-embedding-2` is multimodal and its vectors are not comparable with 001. Default size 3072. Not checked yet: the free-tier embedding rate limit (check at build time; cache everything).

## Verdict
Build retrieval, but only where it fixes a real gap and never where it decides. In priority order:

| # | Piece | Gap it closes | Can it change a decision? | Demo |
|---|---|---|---|---|
| 1 | Semantic injection check | IN-10 known miss; reworded attacks typed by a judge | Adds a flag only, never removes one | `/guardrails` playground: type a reworded attack, see "semantic match to exemplar X, similarity 0.8x" |
| 2 | Similar past incidents + suggested correction | R14 reuse only works on an exact object+fields match | Suggests; a human accepts; acceptance is recorded as a reused correction | Close A with an intent correction, open F: A shows as a precedent with its correction, one click to accept |
| 3 | Semantic log reading (fallback) | `LOG_MODES` finds nothing on a reworded line | Adds a candidate failure mode; disagreement with the metrics goes to NEEDS_REVIEW | A hand-typed log line through OTLP intake |

Not built: an external vector database; memory that writes attribution or triggers actions; similarity shown as confidence or probability (PROBLEM.md:863-865); raw log or commit text stored in memory.

## Final stack (locked 2026-12-05 01:05, Rafi: "finalize the stack")
| Layer | Choice | Why |
|---|---|---|
| Embedding model | `gemini-embedding-2`, `dimensions: 768` | Live probe 01:02 with our key: both models answer, batch input and `dimensions=768` work. On 5 synthetic texts, embedding-2 separated related from unrelated pairs better (0.656 vs 0.360 for injections, 0.718 vs 0.403 for overflow logs) than embedding-001 (0.653 vs 0.523, 0.736 vs 0.552). n = 5 is tiny: the dev split decides the threshold, and the margin at 768 dims is checked there (fall back to 3072 if it shrinks). Model name and size live in `platform.toml`. |
| Endpoint | `POST /v1beta/openai/embeddings`, same key (`LLM_API_KEY`) and httpx as `reasoning.py` | Already working path; about 1.0-1.4 s per batch of 5. |
| Vector store | **No vector database.** A table `embeddings(text_hash, model, kind, ref_id, vector)` in the existing `platform.db` (stdlib `sqlite3` via `adapters/store.py`), vector as float32 bytes (stdlib `array`) | Under 500 vectors: a full cosine scan in plain Python takes milliseconds. FAISS, Chroma, pgvector or sqlite-vec would add an install and something to explain, for no speed we need. |
| Search | Cosine similarity, brute force, top-k, pure Python | Two-minute explanation; no numpy (not in the lockfile). |
| Fixed corpora | `backend/app/ai/corpus/` (injection exemplars, failure-mode cards) + their vectors committed as JSON | Works with no network. |
| Offline | Retrieval returns `unavailable`; regex, `LOG_MODES` and exact-match reuse carry on | No fake semantic stand-in. |
| Privacy | Text goes through `guardrails.py` redaction before it is embedded | Same rule as model calls. |
| UI | Existing Next.js + shadcn card, types from `gen-types.mjs` | No new frontend library. |
| Tests | pytest with a fake deterministic embedder; never a live call | AGENTS.md rule. |
| Eval | `uv run python -m app.ai.eval.retrieval` -> `docs/evidence/retrieval.json` + a section in `docs/EVAL.md` | Numbers only from the script. |

New dependencies: none.

## Design (one module, no new dependency)
- `backend/app/ai/retrieval.py`: `embed_texts` (Gemini `gemini-embedding-001` via the existing httpx path, redacted copy from `guardrails.py` only, timeout, cached by sha256 of model + text), `rank_by_cosine` (pure Python), `search(kind, text, k)`.
- Store: table `embeddings(text_hash, model, kind, ref_id, vector)` in `platform.db`. Fixed corpora (injection exemplars, failure-mode cards) are embedded once by a script and committed as JSON, so they work with no network.
- No network or quota: retrieval returns `unavailable` and the trace says so; the regex, `LOG_MODES` and exact-match reuse keep working as today. No TF-IDF stand-in: it would not catch paraphrases and would be presented as something it is not.
- Piece 1 corpus: about 25 injection exemplars written separately from `redteam_cases.json`. Runs inside the input rail after the regex; output = flag with exemplar id + similarity.
- Piece 2 corpus: post-incident reviews of CLOSED incidents only, from structured fields (failure mode, object kind, changed fields, intent reading, human corrections, outcome). Never raw log or commit text, never an incident with an injection flag. Structural gate before showing: same object kind and changed field; a different service is never offered as "the same object". New endpoint `GET /api/incidents/{id}/precedents` (contract change: API_CONTRACT.md + schemas.py + gen-types in one commit), console card "Similar past incidents (precedent, not evidence)", and a read-only agent tool `search_precedents` whose results cannot be cited as evidence ids (the existing output guard enforces this).
- Piece 3 corpus: failure-mode cards from Appendix B (PROBLEM.md:1814-1841) and section 8 (PROBLEM.md:219, 701). Used only when `read_log_failure_mode` finds no phrase.

## Gates (written before any tuning; results go to `docs/EVAL.md`)
- Piece 1: held-out set of at least 15 reworded injections written by a teammate who did not write the exemplars, plus every fixture log body and commit message as clean negatives. Threshold set on a separate dev split. Ship only if it flags more held-out attacks than the regex with zero new false flags on fixture text.
- Piece 2: for each closed scenario, a hand-labelled expected precedent; report top-1 hit rate. Fixed test: an fx-rates-cache incident never gets an fx-rates-service correction suggested.
- Piece 3: about 30 hand-written reworded log lines with labels; report rules-only vs rules + retrieval. If it does not beat rules-only, it stays display-only.
- All numbers labelled self-written, small n, in-sample where it applies.

## Time box (code freeze 09:00, tag 08:55)
| Time | Work |
|---|---|
| 00:30-01:45 | `retrieval.py`, cache table, exemplars, piece 1 in the input rail, red-team rerun, gate 1 |
| 01:45-03:45 | Piece 2: precedents endpoint, contract + types, console card, accept-suggestion flow, agent tool, gate 2 |
| 03:45-04:45 | Piece 3 if 1 and 2 are green; otherwise skip |
| 05:00-08:55 | `npm run build`, browser walk A-R, docs, proof board, tag `freeze` |

Coordination: other sessions are editing `ai/reasoning.py`, `ai/breaker.py` and the console (git status 4 Dec 23:55). Build in new files first and touch shared files last, after `git pull`.

## Sources
- Problem statement: `docs/PROBLEM.md` lines cited above. Generator facts: `docs/research/fixtures-generator.md`.
- Gemini embeddings: https://ai.google.dev/gemini-api/docs/embeddings, https://ai.google.dev/gemini-api/docs/openai, https://ai.google.dev/api/embeddings
- OWASP: https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/, https://genai.owasp.org/llm2026/llm092026-vector-and-embedding-weaknesses/
- RCACopilot (EuroSys 2024): https://arxiv.org/abs/2305.15778; retrieval of past incidents as examples: https://arxiv.org/pdf/2507.03224
