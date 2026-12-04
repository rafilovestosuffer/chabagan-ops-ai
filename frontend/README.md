# frontend: CHA-BAGAN OPS AI console

Next.js 16 (App Router, TypeScript), Tailwind 4, shadcn/ui. Talks only to `/api/*`, which `next.config.ts` rewrites to
the backend on 127.0.0.1:8000.

```powershell
npm install
npm run dev          # http://localhost:3000
npm run lint; npx tsc --noEmit
npm run build; npm run start   # for the demo
```

| Path | What it is |
|---|---|
| `app/` | Pages: console (`page.tsx`), `/login`, `/observability`, `/proof`, `/guardrails`. |
| `components/incident/` | Incident console cards and stage tabs. |
| `components/ui/` | shadcn/ui components. |
| `lib/api.ts` | The one typed API client (`openapi-fetch`). |
| `lib/api-types.ts` | Generated from the backend schemas by `node scripts/gen-types.mjs`; never edit by hand. |

Version-matched Next.js docs: `node_modules/next/dist/docs/` (see `AGENTS.md`). Project overview: [`../README.md`](../README.md).
