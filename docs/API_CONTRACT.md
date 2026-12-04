# API CONTRACT — single source of truth between FE, BE and AI

> Written by `/hack-plan` (about 12:40) with the leader. FE builds against `shared/mock/*.json` until the real endpoint exists; BE returns exactly these shapes; AI returns exactly these schemas.
> Change rule: post the change in the team chat, leader approves, update this file + the pydantic model, run `node scripts/gen-types.mjs` (regenerates `frontend/lib/api-types.ts`), and commit all of it in one commit. The TS block below is for reading only; the real types are generated.

Base URL (dev): `http://localhost:8000/api`
Errors: every endpoint returns `{"error": {"code": "STRING", "message": "human text"}}` with a 4xx/5xx status.

## Types (pydantic ↔ TypeScript, keep names identical)

```python
# backend/app/schemas.py
from pydantic import BaseModel, Field

class Example(BaseModel):
    id: str
    title: str
    created_at: str  # ISO 8601

class TraceStep(BaseModel):
    name: str                         # "retrieve", "classify", "draft", ...
    detail: str                       # one human sentence
    ms: int                           # duration

class AIResult(BaseModel):
    summary: str
    items: list[str]
    confidence: float = Field(ge=0, le=1)
    sources: list[str] = []          # URLs / doc ids the answer is grounded in
    model: str                        # which provider actually answered
    cached: bool = False              # true if served from the demo cache
    trace: list[TraceStep] = []     # shown in the UI's "How the AI decided" panel
```

```ts
// frontend/lib/api-types.ts is GENERATED (node scripts/gen-types.mjs). Use it like this:
import type { components } from "@/lib/api-types";
type AIResult = components["schemas"]["AIResult"];
```

## Endpoints

| Method | Path | Request | Response | Owner | Status |
|---|---|---|---|---|---|
| GET | `/health` | – | `{"ok": true}` | BE | |
| GET | `/examples` | – | `Example[]` | BE | |
| POST | `/analyze` | `{ "input": string }` | `AIResult` | AI | |
| GET | `/observability` | – | `Observability` (`backend/app/schemas.py`) | BE | built (14B dashboard) |

### Example: `POST /analyze`
Request
```json
{ "input": "..." }
```
Response
```json
{ "summary": "...", "items": ["..."], "confidence": 0.82, "sources": ["..."], "model": "gemini-...", "cached": false }
```

### `GET /observability` (statement 14B live dashboard)
Schema: `Observability` in `backend/app/schemas.py` (generated into `frontend/lib/api-types.ts`). Computed on read, nothing stored:
- `window`: the latest replayed observation window (newest incident), or `null` before any scenario has run.
- `services[]`: per service of the scenario context. `state` = `measured` (has edge request observations: request rate of first attempts, user-visible error rate, every ladder tier with long/short burn, budget remaining, requests removed per exclusion rule), `measurement_point` (gateway-edge), `downstream` (on the edge path but no requests of its own), `internal_only` (off the edge path), `no_window`. Non-measured rows carry `null` numbers and a `note`, never zeros.
- `platform`: state store, `worker`/`queue` as `{built: false, reason}` until 14A exists, action counts from history events, and the API's own request rate and per-route p50/p95 latency measured by middleware (`app/adapters/selfmetrics.py`, per instance, in memory).
- `alerts[]`: `page-burn`, `worker-stall` (`not_built`), `self-heal-revert`, each with condition, window, recovery, state and last fired/cleared times replayed from stored events.
