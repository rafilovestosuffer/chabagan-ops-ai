---
name: ai-feature
description: The team's pattern for adding or changing an AI-powered endpoint end to end (schema, prompt file, client call with fallback, eval cases, FastAPI route, generated TS types, trace data for the UI). Use whenever a task touches backend/app/ai/, adds an endpoint that calls a model, or changes what an AI result contains.
---

# Adding an AI feature (our pattern)

Follow these steps in order. Each step leaves the repo runnable. Stay in `backend/app/ai/` and `backend/app/` unless the task says otherwise.

## 1. Contract first
- Add or change the result model in `backend/app/schemas.py` (pydantic v2). Every AI result has:
  `confidence` (0–1, where it makes sense), `sources` (doc ids / URLs / page numbers), `model` (provider that answered), `cached` (bool), and `trace`.
- `trace` is a list of steps the UI shows in the "How the AI decided" panel. Each step: `name` (e.g. "retrieve", "classify", "draft"), `detail` (one human sentence), `ms` (duration), and optional `data` (small dict: top-k chunks with scores, rule hits, token counts).
- Update `docs/API_CONTRACT.md` and post the change in the team chat. The leader approves contract changes.

## 2. Prompt as a file
- `backend/app/ai/prompts/<feature>.md`: role, the task, the output schema in words, 2–3 short examples, and what to do when unsure (lower confidence, say why). Bangla examples if the product uses Bangla.
- Never build prompts by string concatenation spread across code; load the file and fill named placeholders.

## 3. Call through the one client
- Only `backend/app/ai/reasoning.py` talks to providers. It already has: per-model timeout, chain budget, model breaker (`breaker.py`), fallback chain Gemini → Groq → rules draft, structured output into the pydantic model, and sets `model`.
- The feature module (`backend/app/ai/<feature>.py`) does: prepare input → (retrieve, if needed) → call client with the prompt file and schema → post-check the result (e.g. drop sources that were not retrieved) → build `trace`.
- Keys are read when a call is made, never at import time, so the app boots without keys.
- Put a non-LLM step in the pipeline where it adds real value (retrieval ranking, rules, a classical model, a calculation). Judges score "AI integration & practical application"; a pipeline with a checked, explainable step scores higher than one prompt.

## 4. Eval cases before polish
- Add 5–20 hand-checked cases to `backend/app/ai/eval/<feature>.jsonl` (`input`, `expected` label or key facts).
- `uv run python -m app.ai.eval <feature>` prints: n, accuracy (or match rate), mean and p95 latency, provider mix, and the same numbers for the simple baseline (keyword / rule / majority class).
- The eval script also writes `docs/EVAL.md` (date, commit hash, n, accuracy, latency, provider mix, baseline, the failed cases). README and answers to judges quote only numbers from that file.

## 5. Route
- `backend/app/routers/<feature>.py`: request model in, `response_model` out, errors in the contract's error shape, `async def` only if every call inside is async.
- Tests in `backend/tests/` use the demo cache or a fake client. Tests never call a live model.

## 6. Types for the frontend
- Run `node scripts/gen-types.mjs` from the repo root. It regenerates `frontend/lib/api-types.ts` from FastAPI's OpenAPI schema. Commit the generated file in the same commit as the schema change (`/push` does this). CI fails if they drift.

## 7. Demo safety
- Warm the demo cache for every input in `docs/DEMO_SCRIPT.md`: `uv run python -m app.ai.warm_cache` (or the equivalent you wrote).
- Turn Wi-Fi off and run the hero flow once: it must still work, and the UI must show `cached`.

## Done when
The endpoint returns a valid schema for the eval cases, the eval prints numbers, `frontend/lib/api-types.ts` is regenerated, the Stop-hook checks pass, and `/push` pushed it to `main`.
