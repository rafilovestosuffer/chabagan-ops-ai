// One-sentence explanations of the terms the console shows, used by the "?" hints (components/hint.tsx).

export const GLOSSARY = {
  "error budget": "How many failed requests the objective allows over 30 days. At 99.9%, 1 in 1,000 may fail; this shows how much of that allowance is left.",
  "burn rate": "How fast the error budget is being spent compared with an even pace. 1x spends it in exactly 30 days; 14.4x spends 2% of it in one hour.",
  "alert tier": "Alerts fire only when a long and a short window both burn too fast. Tier 1 pages a human now; lower tiers open a ticket.",
  severity: "SEV-1 is the worst (users broadly failing, page now); SEV-4 is minor. The reason under the badge shows which threshold was crossed.",
  autonomy: "What the AI may do on its own. L0 only watches, L1 suggests, L2 acts after a human approves, L3 acts alone on actions the safety checks allow.",
  "failure mode": "How the proxy says requests failed, read from the Envoy response flag (for example UO = upstream overflow: a connection limit was hit).",
  "safety checks": "Every proposed action passes a chain of checks (recent human change, self-healing controller, sync window, autonomy...). Any one can hold or refuse it.",
  simulated: "This step runs against a simulated cluster, not a real one. The numbers come from the replayed data, not from a live system.",
} as const;

export type Term = keyof typeof GLOSSARY;
