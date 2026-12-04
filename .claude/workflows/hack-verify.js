export const meta = {
  name: 'hack-verify',
  description: 'Check the running app the way judges and users will: hero flow, break-it tests, AI quality, requirement coverage, UI walk, rubric score and the top fixes. Never edits code.',
  whenToUse: 'About 45 minutes before each checkpoint (15:15, 21:00, 06:45), at 01:30 before the feature freeze, and after a big merge. Backend and frontend must be running.',
  phases: [
    { title: 'Check', detail: 'API, break-it, AI quality, requirements (plus diff review and claims audit in full)' },
    { title: 'UI', detail: 'one browser walk at desktop and phone width' },
    { title: 'Score', detail: 'judge personas score the rubric' },
    { title: 'Write', detail: 'docs/checkpoints/verify-<label>.md' },
  ],
}

// args (all optional): { url: 'http://localhost:3000', api: 'http://localhost:8000', size: 'quick' | 'full',
//   since: 'cp1' (git ref for the diff review), label: 'cp1', outDir: 'docs/checkpoints', cheap: false, test: false }
const A = args || {}
const url = A.url || 'http://localhost:3000'
const api = A.api || 'http://localhost:8000'
const size = A.test ? 'test' : A.size === 'full' ? 'full' : 'quick'
const since = A.since || 'origin/main~10'
const label = A.label || 'latest'
const outDir = A.outDir || 'docs/checkpoints'
const tier = (t) => {
  if (A.test) return { model: 'haiku', effort: 'low' }
  if (t === 'work') return { model: 'opus', effort: 'high' }
  return { model: 'sonnet', effort: 'medium' }
}
const RULES = 'Never edit, create or delete project files, and never commit; only read, run and report. If the app is not running, say so in one line and stop. Be specific: exact input, what happened, what was expected, file and line if known.'
const CTX = `A hackathon team's app: frontend ${url}, backend ${api} (all routes under /api). Read docs/DEMO_SCRIPT.md (the hero flow), docs/API_CONTRACT.md, docs/KICKOFF.md (requirements R1..Rn) and docs/BRIEF.md (primary user and core pain) first.`

const CHECKS = [
  { key: 'hero-api', t: 'read', ask: 'Walk the hero flow through the API with curl in the order of the demo script, using realistic Bangladeshi input. Report each step: request, status, whether the response matches the contract and is non-empty and sensible.' },
  { key: 'break-it', t: 'read', ask: 'Try to break the API: empty input, very long input, Bangla and Banglish input, wrong types, the same request twice fast, and an AI request when the provider fails (check that the demo cache answers with cached: true). Report what broke.' },
  { key: 'ai-quality', t: 'work', ask: 'Judge the AI step: run the eval script in backend/app/ai/eval if it exists and report its printed numbers exactly; send 5 varied real-looking inputs and check accuracy, trace, sources and confidence; say whether the AI is essential to the product or decorative, and what would most improve it.' },
  { key: 'requirements', t: 'read', ask: 'For every requirement R1..Rn, check whether it works now (try it), and give status done, partial or missing with the evidence.' },
]
const FULL = [
  { key: 'diff-review', t: 'work', ask: `Review the code changed since ${since} (git diff ${since}...HEAD) for bugs that would break the demo, swallowed errors, secrets, and code an owner could not explain. Split the findings into frontend and backend/AI.` },
  { key: 'claims', t: 'read', ask: 'Find every number and factual claim shown in the UI, README.md, docs/checkpoints and the pitch notes. Trace each to docs/EVAL.md or to a verified row in docs/BRIEF.md or docs/research. List any claim without a source.' },
]
const checks = size === 'full' ? CHECKS.concat(FULL) : size === 'quick' ? CHECKS : CHECKS.slice(0, 1)

phase('Check')
const results = (await parallel(checks.map((c) => () => agent(`${CTX}\n\n${c.ask}\n\n${RULES}`,
  { label: `check:${c.key}`, phase: 'Check', ...tier(c.t) }).then((r) => r && `=== ${c.key} ===\n${r}`)))).filter(Boolean)

phase('UI')
let ui = 'UI walk skipped in test mode.'
if (size !== 'test') {
  ui = await agent(`${CTX}\n\nOpen ${url} and walk the hero flow from the demo script at 1440 px and at 390 px width. Check console errors, loading, empty and error states, layout breaks, Bangla text rendering, and whether the wow moment lands. Take screenshots of problems. ${RULES}`,
    { label: 'ui-walk', phase: 'UI', agentType: 'ui-verifier' }) || 'UI walk failed to run.'
}

phase('Score')
const PANEL = [
  'a Phitron instructor (CS fundamentals, clean readable code, can each member explain their own code)',
  'an industry software engineer (architecture, reliability, error handling, UX, whether the AI is genuinely useful)',
]
const panel = size === 'test' ? PANEL.slice(0, 1) : PANEL
const scores = (await parallel(panel.map((who, i) => () => agent(`${CTX}\n\nYou are ${who}, judging against other strong teams. From the check results below (do not re-run anything), score Relevance /5, Functionality /20, Implementation quality /15, UI/UX /15, AI integration & practical application /15, Innovation /5, each with a one-line reason, and name the 5 fixes that gain the most marks per hour.\n\n${results.join('\n\n')}\n\n=== ui-walk ===\n${ui}`,
  { label: `judge:${i + 1}`, phase: 'Score', ...tier('work') })))).filter(Boolean)

phase('Write')
const out = `${outDir}/verify-${label}.md`
const summary = await agent(`Write ${out} (create or overwrite it; this is the only file you may write). Sections: 1. Score estimate per rubric line (range across judges) and total /75 (teamwork is not scored here). 2. What breaks first in a live demo. 3. Top 5 fixes ranked by marks gained per hour, each with owner (AI, FE, BE or BIZ), estimated minutes and files. 4. Requirement coverage table. 5. All problems found, grouped by area, with exact repro steps. Only include problems the checks actually observed. Return the path and a 10-line summary.\n\nCHECKS:\n${results.join('\n\n')}\n\n=== ui-walk ===\n${ui}\n\nJUDGES:\n${scores.join('\n\n')}`,
  { label: 'write', phase: 'Write', ...tier('work') })

return summary
