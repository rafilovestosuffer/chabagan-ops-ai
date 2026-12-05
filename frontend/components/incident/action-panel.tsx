"use client";
// "Needs you now": the one decision the operator has to make on this incident, with its reason and buttons in one place.
// It reads only fields the incident already has and calls the same handlers as the stage cards below (no new API).
// Rules match the backend: confirm in review, approve only held actions, execute only allowed ones, close only when verified.

import { useState } from "react";
import { ArrowDown, Check, CircleAlert, CircleCheck, CircleHelp, Copy, PenLine, UserRound, X, Flame, ListChecks, Loader2, ShieldAlert, UserCheck, Wrench } from "lucide-react";
import { ConfirmButton } from "@/components/confirm-button";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { pct } from "@/lib/api";
import type { Action, Incident } from "@/lib/incident";
import { AiDownNote } from "@/components/incident/ai-down";
import { CountUp } from "@/components/incident/extras";

type Handlers = {
  busy: boolean;
  actingAs: string;
  onDecision: (d: "confirm" | "decline", rationale: string) => void;
  onApprove: (a: Action, decision: "approve" | "reject", rationale: string) => void;
  onExecute: (a: Action, key: string, twice: boolean) => void;
  onVerify: () => void;
  onClose: (note: string) => void;
  onJump: (section: string) => void;
};

const field = (f: string | null | undefined) => (f ?? "field not recorded").split(".").pop();
const human = (s: string) => s.replace(/_/g, " ");
const cap = (s: string) => { const t = human(s); return t.charAt(0).toUpperCase() + t.slice(1); };

/** Field-by-field "before → after" for an action that sets values, using the finding's current values as "before". */
export function ChangeList({ inc, action }: { inc: Incident; action: Action }) {
  const set = (action.args.set ?? {}) as Record<string, string>;
  const now = Object.fromEntries((inc.attribution.finding?.fields ?? []).map((x) => [x.field, x.current_value]));
  const keys = Object.keys(set);
  const [copied, setCopied] = useState(false);
  if (keys.length === 0) return <div><b>{cap(action.ladder_level)}</b> on <span className="font-mono">{action.target}</span>.</div>;
  const text = keys.map((k) => `- ${field(k)}: ${now[k] ?? "?"}\n+ ${field(k)}: ${set[k]}`).join("\n");
  const copy = () => { navigator.clipboard?.writeText(`${action.target}\n${text}`).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); }).catch(() => {}); };
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2"><b>{cap(action.ladder_level)}</b><span className="truncate font-mono text-xs">{action.target}</span>
        <button type="button" onClick={copy} className="text-muted-foreground hover:text-foreground ml-auto flex min-h-8 items-center gap-1 rounded-md border px-2 text-[11px]">{copied ? <Check className="size-3" /> : <Copy className="size-3" />}{copied ? "Copied" : "Copy diff"}</button>
      </div>
      <div className="overflow-x-auto rounded-xl border border-white/[0.07] bg-[#0b0c0d] font-mono text-xs leading-6">
        {keys.map((k) => (
          <div key={k}>
            <div className="flex gap-3 bg-red-500/10 px-3 text-[#fca5a5]"><span aria-hidden className="select-none">−</span><span>{field(k)}: {now[k] ?? "?"}</span></div>
            <div className="flex gap-3 bg-emerald-500/10 px-3 text-[#86efac]"><span aria-hidden className="select-none">+</span><span>{field(k)}: {set[k]}</span></div>
          </div>
        ))}
      </div>
    </div>
  );
}

/** The main "yes" button of the decision panel: solid emerald, dimmed until a reason is given. */
export const PRIMARY = "inline-flex min-h-11 items-center gap-2 rounded-lg bg-[#10b981] px-4 text-sm font-medium text-[#022c1e] transition-colors hover:bg-[#34d399] disabled:cursor-not-allowed disabled:opacity-40";

function Shell({ tone, icon, title, sub, children, footer }: { tone: "amber" | "red" | "sky" | "green" | "slate"; icon: React.ReactNode; title: string; sub?: string; children: React.ReactNode; footer?: React.ReactNode }) {
  const ring = { amber: "border-amber-300 bg-amber-50/60", red: "border-red-300 bg-red-50/60", sky: "border-sky-300 bg-sky-50/60", green: "border-emerald-300 bg-emerald-50/60", slate: "border-slate-200 bg-slate-50" }[tone];
  const label = { amber: "Needs you now", red: "Needs a human owner", sky: "In progress", green: "Done", slate: "Nothing needs you" }[tone];
  return (
    <section aria-label="Next decision" className={`space-y-4 rounded-3xl border-2 p-5 ${ring}`}>
      <div className="flex items-start gap-3">
        <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl bg-black/20">{icon}</span>
        <div className="min-w-0 flex-1">
          <div className="text-muted-foreground text-xs font-medium tracking-wide">{label}</div>
          <h3 className="text-lg font-semibold leading-snug">{title}</h3>
          {sub && <p className="text-muted-foreground mt-0.5 text-sm">{sub}</p>}
        </div>
      </div>
      <div className="space-y-3 text-sm">{children}</div>
      {footer && <div className="text-muted-foreground flex items-center gap-2 border-t pt-3 text-xs"><PenLine className="size-3.5 shrink-0" /><span>{footer}</span></div>}
    </section>
  );
}

/** One-click reasons: clicking a chip fills the reason box (it can still be edited before sending). */
export function ReasonChips({ yes, no, onPick, current }: { yes: string[]; no: string[]; onPick: (text: string) => void; current: string }) {
  const chip = (text: string, tone: "yes" | "no") => (
    <button key={text} type="button" onClick={() => onPick(text)} aria-pressed={current === text}
      className={`min-h-8 rounded-full border px-3 text-xs transition-colors ${current === text
        ? tone === "yes" ? "border-emerald-400 bg-emerald-400/20 text-[#d1fae5]" : "border-rose-400 bg-rose-400/20 text-[#ffe4e6]"
        : tone === "yes" ? "border-emerald-400/35 text-[#a7f3d0] hover:bg-emerald-400/10" : "border-rose-400/35 text-[#fecdd3] hover:bg-rose-400/10"}`}>
      {text}
    </button>
  );
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {yes.map((t) => chip(t, "yes"))}
      <span className="mx-1 h-4 w-px bg-white/15" aria-hidden />
      {no.map((t) => chip(t, "no"))}
    </div>
  );
}

export function ActionPanel({ inc, ...h }: { inc: Incident } & Handlers) {
  const [reason, setReason] = useState("");
  const actions = inc.plan?.actions ?? [];
  const fixes = actions.filter((a) => a.action !== "escalate");
  const verdict = (a: Action) => inc.chain?.[a.id]?.verdict;
  const held = fixes.find((a) => verdict(a) === "needs_approval");
  const ready = fixes.find((a) => verdict(a) === "allowed");
  const refused = fixes.filter((a) => verdict(a) === "refused");
  const approvedBy = (a: Action) => inc.approvals.find((x) => x.action_id === a.id && x.decision === "approve");
  const f = inc.attribution.finding;
  const cause = f?.object ? `${f.object} (${f.fields?.map((x) => field(x.field)).join(", ")})` : f?.statement ?? f?.reason ?? "no single cause found";
  const who = <>Signing as <b className="text-foreground">{h.actingAs}</b>. Your name, role, time and reason are saved with the decision.</>;
  const aiDown = (inc.ai.status === "unavailable" || inc.ai.status === "manual_review") && (
    <div className="rounded-md border border-amber-300 bg-card p-2 text-xs"><AiDownNote error={inc.ai.error} tail="The rules reading is shown; your input is kept." /></div>
  );

  const reasonBox = (placeholder: string, onEnter?: () => void) => (
    <form className="flex-1" onSubmit={(e) => { e.preventDefault(); if (reason.trim() && !h.busy) onEnter?.(); }}>
      <label className="sr-only" htmlFor={`reason-${inc.id}`}>Reason</label>
      <Input id={`reason-${inc.id}`} className="h-11 min-w-56 bg-card" placeholder={placeholder} value={reason} onChange={(e) => setReason(e.target.value)} />
    </form>
  );
  const needReason = !reason.trim() && <span className="text-muted-foreground text-xs">Pick a reason above or type your own to enable the buttons.</span>;
  const executeButton = (a: Action, label = "Execute the fix") => (
    <ConfirmButton
      size="default" disabled={h.busy} label={label} confirmLabel="Execute"
      title={`Execute ${human(a.ladder_level)}?`}
      description={<>
        <ChangeList inc={inc} action={a} />
        <div className="text-muted-foreground text-xs">Applied once through {human(a.channel)} (simulated cluster). {a.reversibility && `Reversibility: ${human(a.reversibility)}.`} A second click with the same key is recorded as a replay, not applied again.</div>
      </>}
      onConfirm={() => h.onExecute(a, `${inc.id}-${a.id}`, false)}
    />
  );
  const jump = (section: string, label: string) => (
    <Button variant="link" size="sm" className="h-auto p-0 text-xs" onClick={() => h.onJump(section)}>{label} <ArrowDown className="size-3" /></Button>
  );

  switch (inc.status) {
    case "NEEDS_REVIEW":
    case "ATTRIBUTED": {
      const noPlan = inc.status === "ATTRIBUTED" && !inc.plan;
      const question = inc.ai.llm?.question_for_author ?? inc.attribution.gaps[0];
      const st = inc.attribution.status;
      const badge = st === "attributed" ? ["Cause found", "bg-emerald-400/15 text-[#a7f3d0] ring-emerald-400/30"]
        : st === "correlated" ? ["Correlated, not proven", "bg-amber-400/15 text-[#fde68a] ring-amber-400/30"] : ["Platform reading", "bg-white/10 text-zinc-200 ring-white/15"];
      return (
        <Shell tone="amber" icon={<CircleAlert className="size-5 text-amber-400" />} footer={who}
          title={noPlan ? "Confirm the cause so the AI can plan a fix" : "Is this the cause?"}
          sub={noPlan ? "The cause is found, but the AI only watches at this level and did not plan a fix yet."
            : st === "attributed" ? "The evidence is clear. Check it once before anything is changed."
            : "The evidence points here but does not prove it, so the platform waits for you before changing anything."}>
          {aiDown}
          <div className="space-y-3 rounded-2xl border border-white/10 bg-black/25 p-4">
            <span className={`inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-medium ring-1 ${badge[1]}`}>{badge[0]}</span>
            <div className="font-mono text-base font-semibold break-all text-white">{f?.object ?? cause}</div>
            <div className="flex flex-wrap gap-1.5 text-xs">
              {f?.fields?.map((x) => <span key={x.field ?? "none"} className="rounded-md bg-white/[0.06] px-2 py-0.5 font-mono">{x.field ? field(x.field) : "field not recorded"}</span>)}
              {f?.author && <span className="flex items-center gap-1 rounded-md bg-white/[0.06] px-2 py-0.5"><UserRound className="size-3" />changed by <b>{f.author}</b></span>}
              {f?.change_event && <span className="rounded-md bg-white/[0.06] px-2 py-0.5 font-mono">{f.change_event}</span>}
            </div>
            {question && (
              <div className="flex gap-2 rounded-xl border border-sky-400/25 bg-sky-400/[0.07] p-3 text-xs leading-relaxed">
                <CircleHelp className="mt-0.5 size-4 shrink-0 text-[#7dd3fc]" />
                <span className="text-zinc-200"><b className="text-[#bae6fd]">Still unknown:</b> {question}</span>
              </div>
            )}
          </div>
          <div className="space-y-2">
            <div className="text-xs font-medium">Your reason</div>
            <ReasonChips current={reason} onPick={setReason}
              yes={["Timing matches the burn", "Evidence checks out", "Author confirmed it"]}
              no={["Wrong service", "Need more data"]} />
            <div className="flex flex-wrap items-center gap-2">
              {reasonBox("…or type your own reason", () => h.onDecision("confirm", reason))}
              <button type="button" className={PRIMARY} disabled={h.busy || !reason.trim()} onClick={() => h.onDecision("confirm", reason)}><Check className="size-4" />Yes, this is the cause</button>
              <Button size="lg" variant="outline" className="min-h-11" disabled={h.busy || !reason.trim()} onClick={() => h.onDecision("decline", reason)}><X className="size-4" />No, not this</Button>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3">{needReason}{jump("attribute", "See the evidence or correct the intent")}</div>
        </Shell>
      );
    }
    case "AWAITING_APPROVAL":
    case "PLANNING": {
      if (held) {
        const holds = inc.chain?.[held.id]?.decisions.filter((d) => d.decision === "REQUIRE_APPROVAL" && d.guard !== "approval") ?? [];
        return (
          <Shell tone="amber" icon={<ShieldAlert className="size-5 text-amber-600" />} footer={who} title="A safety check is holding the fix. Approve or reject it.">
            {aiDown}
            <div className="rounded-md border bg-card p-3"><ChangeList inc={inc} action={held} /></div>
            <div className="space-y-1">
              {holds.map((d) => (
                <div key={d.guard} className="rounded border border-amber-200 bg-card px-2 py-1 text-xs"><b>Held by {human(d.guard)}:</b> {d.reason}</div>
              ))}
            </div>
            <ReasonChips current={reason} onPick={setReason}
              yes={["Rollback is safe", "Owner agreed", "The change was a mistake"]}
              no={["Wait for the author", "Too risky right now"]} />
            <div className="flex flex-wrap items-center gap-2">
              {reasonBox("…or type your own reason", () => h.onApprove(held, "approve", reason))}
              <button type="button" className={PRIMARY} disabled={h.busy || !reason.trim()} onClick={() => h.onApprove(held, "approve", reason)}><Check className="size-4" />Approve</button>
              <Button size="lg" variant="outline" className="min-h-11" disabled={h.busy || !reason.trim()} onClick={() => h.onApprove(held, "reject", reason)}><X className="size-4" />Reject</Button>
            </div>
            <div className="flex flex-wrap items-center gap-3">{needReason}{jump("decide", "Edit the values or see every safety check")}</div>
          </Shell>
        );
      }
      if (ready) {
        const by = approvedBy(ready);
        return (
          <Shell tone="amber" icon={<CircleCheck className="size-5 text-emerald-600" />} footer={who}
            title={by ? `Approved by ${by.actor}. Execute the fix.` : "Every safety check passed. Execute the fix."}>
            <div className="rounded-md border bg-card p-3"><ChangeList inc={inc} action={ready} /></div>
            <div className="flex flex-wrap items-center gap-3">{executeButton(ready)}{jump("decide", "See the safety checks")}</div>
          </Shell>
        );
      }
      return (
        <Shell tone="amber" icon={<CircleAlert className="size-5 text-amber-600" />} footer={who} title="No action is allowed to run yet.">
          <div className="text-xs">{refused.map((a) => <div key={a.id}><b>{cap(a.ladder_level)}</b> refused: {inc.chain?.[a.id]?.reason}</div>)}</div>
          {jump("decide", "See the plan")}
        </Shell>
      );
    }
    case "ESCALATED": {
      const owner = actions.find((a) => a.action === "escalate")?.target;
      return (
        <Shell tone="red" icon={<ShieldAlert className="size-5 text-red-600" />} footer={who}
          title={`The platform will not act here on its own. ${owner ? `It has handed the incident to ${human(owner)}.` : "A human owns the next step."}`}>
          <div className="space-y-1">
            {refused.map((a) => (
              <div key={a.id} className="rounded border border-red-200 bg-card px-2 py-1 text-xs">
                <b>{cap(a.ladder_level)} refused by {human(inc.chain?.[a.id]?.refused_by ?? "a safety check")}:</b> {inc.chain?.[a.id]?.reason}
              </div>
            ))}
            {refused.length === 0 && <div className="text-xs">{inc.history.filter((e) => e.event_type.includes("escalat")).at(-1)?.note}</div>}
          </div>
          {held ? (
            <div className="flex flex-wrap items-center gap-2">
              {reasonBox("Reason to approve anyway (required)", () => h.onApprove(held, "approve", reason))}
              <Button disabled={h.busy || !reason.trim()} onClick={() => h.onApprove(held, "approve", reason)}>Approve {human(held.ladder_level)} instead</Button>
            </div>
          ) : null}
          <div className="flex flex-wrap gap-3">{jump("controls", "Take over or change severity")}{jump("decide", "See why")}</div>
        </Shell>
      );
    }
    case "EXECUTING":
      return (
        <Shell tone="sky" icon={<Loader2 className="size-5 animate-spin text-sky-600" />} title="Applying the fix once. This page updates by itself.">
          <div className="text-xs">The action is queued in the outbox; a worker applies it exactly once.</div>
        </Shell>
      );
    case "VERIFYING": {
      const v = inc.verification;
      const green = !!v?.cause_removed && !!v?.symptom_resolved;
      return (
        <Shell tone="amber" icon={<CircleAlert className="size-5 text-amber-600" />} footer={who}
          title={!v ? "The fix ran. Check that it worked." : green ? "Both checks are green. Close the incident." : "Recovery is not confirmed yet."}>
          {v && (
            <div className="flex flex-wrap gap-4 text-sm">
              <Light ok={v.cause_removed} label="cause removed" /><Light ok={v.symptom_resolved} label="symptom resolved" />
              <span className="text-muted-foreground text-xs">errors after the fix {pct(v.post_window.error_ratio, 3)} (simulated)</span>
            </div>
          )}
          {!v && <Button disabled={h.busy} onClick={h.onVerify}>Run verification</Button>}
          {v && green && (
            <div className="flex flex-wrap items-center gap-2">
              {reasonBox("Closure note (what fixed it)")}
              <ConfirmButton size="default" disabled={h.busy} label="Close incident" confirmLabel="Close incident" title="Close this incident?"
                description={<>Closing is a human act. The error budget this incident used is recorded, and you can reopen it later from Human controls.</>}
                onConfirm={() => h.onClose(reason.trim() || "recovery verified")} />
            </div>
          )}
        </Shell>
      );
    }
    case "RESOLVED":
      return (
        <Shell tone="green" icon={<CircleCheck className="size-5 text-emerald-600" />} title={`Resolved and closed${inc.closure ? ` by ${inc.closure.by}` : ""}.`}>
          {inc.closure && <div className="text-xs">&quot;{inc.closure.note}&quot; · error budget used by this incident <b>{pct(inc.closure.budget_consumed_fraction)}</b></div>}
          {jump("controls", "Read the post-incident review")}
        </Shell>
      );
    default:
      return (
        <Shell tone="sky" icon={<Loader2 className="size-5 animate-spin text-sky-600" />} title="The platform is measuring the errors and looking for the cause.">
          <div className="text-xs">This takes a few seconds; with the Gemini model, 10–25 s.</div>
        </Shell>
      );
  }
}

function Light({ ok, label }: { ok: boolean; label: string }) {
  return <span className="flex items-center gap-1.5"><span className={`h-3 w-3 rounded-full ${ok ? "bg-emerald-500" : "bg-red-500"}`} />{label}</span>;
}

/** The statement's four questions for the SRE at 02:05: what is burning, what is broken, what to do, what is handled. */
export function SummaryTiles({ inc }: { inc: Incident }) {
  const o = inc.observe;
  const f = inc.attribution.finding;
  const primary = inc.plan?.actions.find((a) => a.action !== "escalate") ?? inc.plan?.actions[0];
  const verdict = primary ? inc.chain?.[primary.id]?.verdict : undefined;
  const lastHuman = [...inc.history].reverse().find((e) => e.role);
  const burnPct = pct(o.advanced ? o.advanced.sli.error_ratio : o.indicator.error_ratio);
  const burning = o.advanced ? "of requests fail (72 h)" : "of requests fail";
  const alert = o.ladder.page ? "paging on-call" : o.ladder.ticket ? "ticket raised" : o.minutes_to_tier1 !== null ? `page in about ${o.minutes_to_tier1} min` : "no alert";
  const handled = inc.taken_over_by ? `${inc.taken_over_by.actor} took over` : lastHuman ? `${lastHuman.actor}` : "Nobody yet";
  return (
    <div className="grid grid-cols-2 content-start gap-3">
      <Tile icon={<Flame className="size-[18px]" />} color="bg-[#f2541b] text-[#1a0a02]" q="What is burning" big={burnPct} a={burning} sub={`${inc.severity} · ${alert}`} tone={inc.severity === "SEV-1" ? "hot" : undefined} />
      <Tile icon={<Wrench className="size-[18px]" />} color="bg-[#facc15] text-[#422006]" q="What is broken" a={f?.object ? `${f.object}` : f?.statement ?? f?.reason ?? "not known yet"} sub={f?.fields?.map((x) => field(x.field)).join(", ")} />
      <Tile icon={<ListChecks className="size-[18px]" />} color="bg-brand text-[#022c1e]" q="What to do" a={primary ? `${human(primary.ladder_level)}` : "no plan yet"}
        sub={verdict ? { allowed: "safety checks passed", needs_approval: "held for your approval", refused: "refused by a safety check" }[verdict] : primary?.target} />
      <Tile icon={<UserCheck className="size-[18px]" />} color="bg-sky-400 text-[#06202e]" q="Already handled" a={handled}
        sub={lastHuman ? human(lastHuman.event_type) : "no human decision recorded"} />
    </div>
  );
}

/** One answer tile: a coloured icon, the question, one short answer. `big` is a headline figure; `tone="hot"` tints it for a SEV-1. */
function Tile({ q, a, sub, big, tone, icon, color }: { q: string; a: string; sub?: string; big?: string; tone?: "hot"; icon: React.ReactNode; color: string }) {
  return (
    <div className={`min-w-0 rounded-2xl border border-white/[0.07] bg-[#17181b] p-4 transition-all duration-200 hover:-translate-y-0.5 hover:border-brand/30 ${tone === "hot" ? "bg-[radial-gradient(120%_100%_at_0%_0%,rgb(242_84_27/0.16),transparent_60%)]" : ""}`}>
      <span className={`grid size-9 place-items-center rounded-[10px] ${color}`} aria-hidden>{icon}</span>
      <div className="text-muted-foreground mt-3 text-[13px]">{q}</div>
      {big ? (
        <div className="mt-0.5 min-w-0">
          <span className={`font-mono text-3xl leading-none font-bold tracking-tight ${tone === "hot" ? "text-[#fdba74]" : ""}`}><CountUp value={big} /></span>
          <div className="truncate text-sm" title={a}>{a}</div>
        </div>
      ) : (
        <div className="mt-0.5 truncate text-lg leading-snug font-semibold" title={a}>{a}</div>
      )}
      {sub && <div className="text-muted-foreground mt-1 truncate text-xs" title={sub}>{sub}</div>}
    </div>
  );
}

