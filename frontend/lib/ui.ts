// Shared labels and colours for the incident screens, so the queue, badges, stepper and decision panel agree.
// Also turns API errors into one plain sentence for the operator (the code stays visible in small text).

import { ApiError, bst } from "@/lib/api";

export const ROLES = ["sre", "platform", "service_owner", "manager"];
export const ACTORS: Record<string, string> = { sre: "nusrat.sre", platform: "arif.platform", service_owner: "mitu.ledger-owner", manager: "kamal.manager" };
export const ROLE_LABEL: Record<string, string> = { sre: "SRE on call", platform: "Platform engineer", service_owner: "Service owner", manager: "Manager" };
export const AUTONOMY_LABEL: Record<string, string> = { L0: "L0 · only watch", L1: "L1 · suggest", L2: "L2 · act with approval", L3: "L3 · act on safe actions" };
export const REASONING_LABEL: Record<string, string> = { auto: "Auto (Gemini when a key is set)", llm: "Gemini model", rules: "Rules only", fault: "Faulty model (test)" };

export const STATUS_LABEL: Record<string, string> = {
  DETECTED: "Detected", ATTRIBUTING: "Finding the cause", ATTRIBUTED: "Cause found", NEEDS_REVIEW: "Needs your review",
  PLANNING: "Ready to fix", AWAITING_APPROVAL: "Waiting for approval", EXECUTING: "Fixing", VERIFYING: "Checking the fix",
  RESOLVED: "Resolved", ESCALATED: "Escalated to a human",
};

/** Statuses where a human has to do something next. */
export const NEEDS_HUMAN = new Set(["NEEDS_REVIEW", "AWAITING_APPROVAL", "ESCALATED", "VERIFYING", "PLANNING", "ATTRIBUTED"]);

type Tone = { dot: string; chip: string };
const TONE: Record<string, Tone> = {
  red: { dot: "bg-red-500", chip: "border-red-200 bg-red-50 text-red-800" },
  amber: { dot: "bg-amber-500", chip: "border-amber-200 bg-amber-50 text-amber-900" },
  sky: { dot: "bg-sky-500", chip: "border-sky-200 bg-sky-50 text-sky-800" },
  green: { dot: "bg-emerald-500", chip: "border-emerald-200 bg-emerald-50 text-emerald-800" },
  slate: { dot: "bg-slate-400", chip: "border-slate-200 bg-slate-50 text-slate-700" },
};
const STATUS_TONE: Record<string, keyof typeof TONE> = {
  RESOLVED: "green", ESCALATED: "red", AWAITING_APPROVAL: "amber", NEEDS_REVIEW: "amber", PLANNING: "amber", ATTRIBUTED: "amber",
  VERIFYING: "sky", EXECUTING: "sky", ATTRIBUTING: "slate", DETECTED: "slate",
};
export const statusTone = (s: string) => TONE[STATUS_TONE[s] ?? "slate"];

const SEVERITY_CHIP: Record<string, string> = {
  "SEV-1": "border-red-500/40 bg-red-500/10 font-mono text-[#fecaca] shadow-[0_0_12px_rgb(239_68_68/0.2)]",
  "SEV-2": "border-orange-500/40 bg-orange-500/10 font-mono text-[#fed7aa]",
  "SEV-3": "border-amber-300 bg-amber-100 text-amber-900",
  "SEV-4": "border-slate-200 bg-slate-100 text-slate-700",
};
export const severityChip = (s: string) => SEVERITY_CHIP[s] ?? SEVERITY_CHIP["SEV-4"];

/** One sentence the operator can act on, from the platform's error shape. */
export function explainError(e: unknown): { text: string; code?: string } {
  if (!(e instanceof ApiError)) return { text: "The request did not reach the platform. Check that the backend is running, then try again." };
  const code = `${e.status} ${e.code}`;
  const why = e.detail || e.message;
  switch (e.code) {
    case "GUARD_REFUSED": return { text: `A safety check refuses this action, and an approval cannot override it: ${why}`, code };
    case "RECENT_HUMAN_CHANGE": return { text: `Held because a human changed this recently: ${e.message}. Approve it first if you are sure.`, code };
    case "APPROVAL_MISSING": return { text: "This action needs an approval first. Type a reason and click Approve.", code };
    case "RATIONALE_REQUIRED": return { text: "Type a reason first. Every human decision is recorded with its reason.", code };
    case "FORBIDDEN": case "UNKNOWN_ROLE": return { text: `Your role cannot do this (${e.message}). Change "Acting as" in the header.`, code };
    case "WRONG_STATUS": return { text: `This step is not open right now: ${e.message}.`, code };
    case "VERIFICATION_MISSING": return { text: "Run the verification before closing. Closing needs both lights green.", code };
    case "RUN_IN_PROGRESS": return { text: "A scenario is still being replayed. Wait for it to finish.", code };
    case "INVALID_EDIT": return { text: `That edit is not allowed: ${e.message}.`, code };
    default: return { text: `${e.message}${e.detail ? `. ${e.detail}` : ""}`, code };
  }
}

/** "1 check", "3 checks": a count with the right singular or plural word. */
export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** Short time for lists (02:05 BST); the full date goes in a title attribute. */
export function shortTime(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka", hour: "2-digit", minute: "2-digit", hour12: false }) + " BST";
}

/** Replace ISO timestamps inside backend sentences ("since 2026-12-03T01:35:00+06:00") with "3 Dec, 01:35 BST". */
const ISO = /\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})/g;
export function humanize(text: string | null | undefined): string {
  return (text ?? "").replace(ISO, (m) => bst(m)).replace(/ -> /g, " → ").replace(/ >= /g, " ≥ ").replace(/ <= /g, " ≤ ");
}
