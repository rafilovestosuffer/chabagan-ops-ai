"use client";
// The incident's story in two forms, both built only from fields the incident already carries:
//   DecisionStrip       one row at the top: what the AI did, what the guards held, what a human decided, what ran.
//   downloadPostmortem  a Markdown report of the same story, saved with one click.

import { Bot, CheckCheck, CircleCheck, FileDown, Lock, ShieldAlert, UserCheck, Wrench } from "lucide-react";
import { bst, pct } from "@/lib/api";
import type { HistoryEvent, Incident } from "@/lib/incident";
import { shortTime } from "@/lib/ui";

type StepState = "done" | "warn" | "fail" | "waiting" | "skipped";
type Step = { key: string; label: string; icon: typeof Bot; state: StepState; who?: string; at?: string; detail?: string };

const last = (h: HistoryEvent[], types: string[], pred: (e: HistoryEvent) => boolean = () => true) =>
  [...h].reverse().find((e) => types.includes(e.event_type) && pred(e));

/** The decision steps, in order, each lit only when its event is in the history. */
export function decisionSteps(inc: Incident): Step[] {
  const h = inc.history;
  const investigated = last(h, ["cause_attributed", "cause_declined"], (e) => !e.role) ?? last(h, ["attribution_started"]);
  const proposed = last(h, ["plan_proposed"]);
  const held = last(h, ["approval_requested", "action_refused"]);
  const human = last(h, ["attribution_confirmed", "attribution_corrected", "approval_granted", "approval_rejected", "cause_declined", "plan_reevaluated"], (e) => !!e.role);
  const timedOut = last(h, ["approval_timed_out", "incident_escalated"]);
  const executed = last(h, ["action_executed"]);
  const verified = last(h, ["recovery_verified", "verified", "verification_failed"]);
  const closed = last(h, ["incident_resolved"]);
  const pretty = (t: string) => t.replace(/_/g, " ");
  const humanLabel = human
    ? { attribution_confirmed: "confirmed the cause", attribution_corrected: "corrected the intent", approval_granted: "approved the fix", approval_rejected: "rejected the fix", cause_declined: "declined the cause", plan_reevaluated: "changed the autonomy" }[human.event_type] ?? pretty(human.event_type)
    : undefined;
  return [
    { key: "ai", label: "AI investigated", icon: Bot, state: investigated ? "done" : "waiting", who: investigated?.actor, at: investigated?.ts,
      detail: inc.attribution.status === "attributed" ? "cause found" : inc.attribution.status === "correlated" ? "likely cause, needs review" : "not enough evidence" },
    { key: "plan", label: "AI proposed a fix", icon: Wrench, state: proposed ? "done" : inc.plan ? "done" : "waiting", who: proposed?.actor, at: proposed?.ts,
      detail: inc.plan?.actions[0] ? `${pretty(inc.plan.actions[0].ladder_level)} ${inc.plan.actions[0].target}` : "no plan yet" },
    { key: "guard", label: "Guard held it", icon: ShieldAlert, state: held ? (held.event_type === "action_refused" ? "fail" : "warn") : proposed ? "skipped" : "waiting", who: held?.actor, at: held?.ts,
      detail: held ? (held.event_type === "action_refused" ? "refused by a safety check" : human || timedOut ? "held for a named human" : "waiting for a named human") : proposed ? "every check passed" : undefined },
    { key: "human", label: "Human decided", icon: UserCheck, state: human ? "done" : timedOut ? "fail" : "waiting", who: human?.actor ?? (timedOut ? "nobody in time" : undefined), at: (human ?? timedOut)?.ts,
      detail: humanLabel ?? (timedOut ? "escalated, never auto-approved" : "waiting for you") },
    { key: "exec", label: "Fix applied", icon: Lock, state: executed ? "done" : "waiting", who: executed?.actor, at: executed?.ts, detail: executed ? "applied once" : undefined },
    { key: "verify", label: "Verified", icon: CheckCheck, state: verified ? (verified.event_type !== "verification_failed" ? "done" : "fail") : "waiting", at: verified?.ts,
      detail: verified ? (verified.event_type !== "verification_failed" ? "cause removed, symptom resolved" : "recovery not confirmed") : undefined },
    { key: "close", label: "Closed by a human", icon: CircleCheck, state: closed ? "done" : "waiting", who: closed?.actor, at: closed?.ts },
  ];
}

const TONE: Record<StepState, { dot: string; text: string; line: string }> = {
  done: { dot: "bg-[#10b981] text-[#022c1e] shadow-[0_0_14px_rgb(16_185_129/0.55)]", text: "text-white", line: "bg-[#10b981]/60" },
  warn: { dot: "bg-[#f59e0b] text-[#2a1a02] shadow-[0_0_14px_rgb(245_158_11/0.5)]", text: "text-white", line: "bg-[#f59e0b]/50" },
  fail: { dot: "bg-[#f43f5e] text-white shadow-[0_0_14px_rgb(244_63_94/0.5)]", text: "text-white", line: "bg-[#f43f5e]/50" },
  skipped: { dot: "bg-white/15 text-zinc-300", text: "text-zinc-300", line: "bg-white/15" },
  waiting: { dot: "bg-white/[0.06] text-zinc-500 ring-1 ring-white/10", text: "text-zinc-500", line: "bg-white/[0.07]" },
};

/** "AI proposed → guard held → human decided → applied → verified → closed", lit as it happens. */
export function DecisionStrip({ inc }: { inc: Incident }) {
  const steps = decisionSteps(inc);
  return (
    <ol className="flex overflow-x-auto pb-1" aria-label="What the AI did and what a human decided">
      {steps.map((s, i) => {
        const t = TONE[s.state];
        const Icon = s.icon;
        return (
          <li key={s.key} className="flex min-w-[8.5rem] flex-1 flex-col">
            <div className="flex items-center">
              <span className={`grid size-8 shrink-0 place-items-center rounded-full transition-all ${t.dot}`}><Icon className="size-4" /></span>
              {i < steps.length - 1 && <span className={`mx-1.5 h-0.5 flex-1 rounded-full ${t.line}`} aria-hidden />}
            </div>
            <div className={`mt-1.5 pr-2 text-[13px] font-medium ${t.text}`}>{s.label}</div>
            {s.detail && <div className="pr-2 text-[11px] leading-snug text-zinc-400">{s.detail}</div>}
            {(s.who || s.at) && <div className="pr-2 font-mono text-[10.5px] text-zinc-500">{s.who}{s.who && s.at ? " · " : ""}{s.at ? shortTime(s.at) : ""}</div>}
          </li>
        );
      })}
    </ol>
  );
}

/** Build the postmortem text. Every line comes from the incident record; nothing is invented. */
export function postmortemMarkdown(inc: Incident): string {
  const f = inc.attribution.finding;
  const o = inc.observe;
  const lines: string[] = [];
  const add = (...l: string[]) => lines.push(...l);
  add(`# Postmortem: ${inc.title} (${inc.id})`, "",
    `- Scenario: ${inc.scenario} · Severity: ${inc.severity} · Status: ${inc.status}`,
    `- Generated: ${bst(new Date().toISOString())} by CHA-BAGAN OPS AI`, "");
  add("## Summary", "", inc.severity_reason, "");
  add("## Impact", "");
  if (o.advanced) add(`- Failed requests (72 h): ${o.advanced.sli.bad.toLocaleString("en-US")} of ${o.advanced.sli.total.toLocaleString("en-US")} (${pct(o.advanced.sli.error_ratio, 3)})`, `- 30-day error budget used: ${pct(o.advanced.budget.consumed_fraction)}`);
  else add(`- Users getting errors: ${o.indicator.errors.toLocaleString("en-US")} of ${o.indicator.total.toLocaleString("en-US")} (${pct(o.indicator.error_ratio)})`, `- Error budget used by this incident: ${pct(o.budget.consumed_fraction)}`);
  add(`- Blast radius: ${inc.impact.blast_radius.call_path.join(" → ")} (${inc.impact.blast_radius.scope})`, "");
  add("## Cause", "", `- Status: ${inc.attribution.status}${inc.attribution.mode_info ? ` · failure mode ${inc.attribution.mode_info.mode}` : ""}`);
  if (f?.object) add(`- Object: ${f.object}`);
  for (const x of f?.fields ?? []) add(`  - ${(x.field ?? "field not recorded").split(".").pop()}: ${x.previous_value} → ${x.current_value}`);
  if (f?.author) add(`- Changed by: ${f.author}${f.author_type ? ` (${f.author_type})` : ""}${f.change_event ? ` · ${f.change_event}` : ""}`);
  if (f?.statement) add(`- ${f.statement}`);
  if (inc.attribution.evidence.length) add(`- Evidence: ${inc.attribution.evidence.map((e) => e.id).join(", ")}`);
  for (const r of inc.attribution.ruled_out) add(`- Ruled out: ${r.alternative}: ${r.reason}`);
  add("");
  add("## Decisions (every human step is signed)", "");
  const human = inc.history.filter((e) => e.role);
  if (human.length === 0) add("- No human decision recorded yet.");
  for (const e of human) add(`- ${bst(e.ts)} · ${e.actor} (${e.role}) · ${e.event_type.replace(/_/g, " ")}: ${e.note}`);
  add("");
  add("## Fix", "");
  for (const a of inc.plan?.actions ?? []) add(`- ${a.id} ${a.ladder_level.replace(/_/g, " ")} on ${a.target} via ${a.channel.replace(/_/g, " ")} · verdict: ${inc.chain?.[a.id]?.verdict ?? "n/a"}`);
  for (const e of inc.executions) add(`- Executed ${e.action_id} via ${e.channel.replace(/_/g, " ")} (simulated cluster)`);
  if (!inc.plan) add("- No plan.");
  add("");
  add("## Verification and closure", "");
  const v = inc.verification;
  add(v ? `- Cause removed: ${v.cause_removed ? "yes" : "no"} · Symptom resolved: ${v.symptom_resolved ? "yes" : "no"} · errors after the fix ${pct(v.post_window.error_ratio, 3)} (simulated)` : "- Not verified yet.");
  add(inc.closure ? `- Closed by ${inc.closure.by}: ${inc.closure.note} · budget used ${pct(inc.closure.budget_consumed_fraction)}` : "- Not closed yet.", "");
  add("## Timeline", "");
  for (const e of inc.history) add(`- ${bst(e.ts)} · ${e.actor}${e.role ? ` (${e.role})` : ""} · ${e.event_type.replace(/_/g, " ")}: ${e.note}`);
  add("");
  return lines.join("\n");
}

/** Save the postmortem as a .md file in the browser (no upload, no server call). */
export function downloadPostmortem(inc: Incident) {
  const blob = new Blob([postmortemMarkdown(inc)], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `postmortem-${inc.id}.md`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function PostmortemButton({ inc }: { inc: Incident }) {
  return (
    <button type="button" onClick={() => downloadPostmortem(inc)}
      className="flex min-h-9 items-center gap-1.5 rounded-full border border-white/15 bg-white/[0.04] px-3 text-xs text-zinc-200 transition-colors hover:border-brand/50 hover:bg-brand/10 hover:text-white">
      <FileDown className="size-3.5" />Download postmortem
    </button>
  );
}
