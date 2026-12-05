// Stage cards of the incident screen: Observe, Attribute, Decide, Verify, and the folded audit trail (agent steps, history).
// Each card shows only what the operator needs to act; tables and evidence sit under "Show details".
// Every item says who produced it: [rule] computed by code, [model] read by the LLM, human confirmed, system refused.

import { useEffect, useState } from "react";
import { Check, CircleCheckBig, Clock, Eye, Layers, Pause, Play, Scale, Search, UserRound, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ConfirmButton } from "@/components/confirm-button";
import { Hint } from "@/components/hint";
import { ChangeList, PRIMARY, ReasonChips } from "@/components/incident/action-panel";
import { bst, pct } from "@/lib/api";
import { plural, shortTime } from "@/lib/ui";
import type { Action, Chain, Incident } from "@/lib/incident";
import { AiDownNote } from "@/components/incident/ai-down";
import { Gauge, Meter } from "@/components/incident/visuals";
import { BlastMap } from "@/components/incident/blast-map";
import { CountUp } from "@/components/incident/extras";

export function Tag({ kind }: { kind: "rule" | "model" | "human" | "refused" | "simulated" }) {
  const styles = {
    rule: "bg-slate-100 text-slate-700",
    model: "border border-brand/40 bg-brand/10 text-brand-soft",
    human: "bg-emerald-100 text-emerald-800",
    refused: "bg-red-100 text-red-800",
    simulated: "bg-amber-100 text-amber-800",
  };
  const label = { rule: "rule", model: "AI model", human: "human confirmed", refused: "system refused", simulated: "simulated" };
  return <span className={`rounded px-1.5 py-0.5 text-[12px] font-medium ${styles[kind]}`}>{label[kind]}</span>;
}

// Each lifecycle stage gets the same numbered icon as the stepper at the top of the incident.
const STAGE_MARK: Record<string, { n: string; icon: typeof Eye }> = {
  Observe: { n: "1", icon: Eye }, Attribute: { n: "2", icon: Search }, Decide: { n: "3", icon: Scale },
  "Verify and close": { n: "4", icon: CircleCheckBig },
};

export function Stage({ title, question, children, right, folded, open }: { title: string; question?: string; children: React.ReactNode; right?: React.ReactNode; folded?: boolean; open?: boolean }) {
  const mark = STAGE_MARK[title];
  const Icon = mark?.icon ?? Layers;
  const head = (
    <div className="flex items-start gap-3">
      <span className="relative mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg border border-brand/30 bg-brand/10 text-brand-soft" aria-hidden>
        <Icon className="size-4" />
        {mark && <span className="bg-background absolute -right-1.5 -bottom-1.5 grid size-4 place-items-center rounded-full border border-brand/40 font-mono text-[10px] font-bold">{mark.n}</span>}
      </span>
      <div>
        <div className="text-lg font-semibold tracking-tight">{title}</div>
        {question && <div className="text-muted-foreground mt-0.5 text-[13px] font-normal">{question}</div>}
      </div>
    </div>
  );
  if (folded) {
    return (
      <details className="rounded-3xl border bg-linear-to-b from-[#141518] to-[#0f1012]" open={open}>
        <summary className="flex cursor-pointer items-center justify-between gap-2 px-6 py-5">{head}{right}</summary>
        <div className="space-y-4 px-6 pb-6 text-sm leading-relaxed">{children}</div>
      </details>
    );
  }
  return (
    <Card className="gap-4 rounded-3xl bg-linear-to-b from-[#141518] to-[#0f1012] py-6 shadow-[inset_0_1px_0_rgb(255_255_255/0.04)]">
      <CardHeader className="flex flex-row items-start justify-between px-6">
        <CardTitle>{head}</CardTitle>
        {right}
      </CardHeader>
      <CardContent className="space-y-4 px-6 text-sm leading-relaxed">{children}</CardContent>
    </Card>
  );
}

/** Folded block for the supporting numbers a judge may ask about. */
export function More({ label = "Show details", children }: { label?: string; children: React.ReactNode }) {
  return (
    <details className="rounded-md border">
      <summary className="text-muted-foreground hover:text-foreground cursor-pointer select-none px-3 py-1.5 text-xs">{label}</summary>
      <div className="space-y-3 border-t p-3 text-sm">{children}</div>
    </details>
  );
}

const n = (x: number) => x.toLocaleString("en-US");

/** Long model or rule text: two lines by default, the rest one click away, so the card stays readable. */
function Clamped({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  if (text.length < 180) return <p className="text-zinc-300">{text}</p>;
  return (
    <div>
      <p className={`text-zinc-300 ${open ? "" : "line-clamp-2"}`}>{text}</p>
      <button type="button" onClick={() => setOpen(!open)} className="text-brand-soft mt-1 text-xs hover:underline">{open ? "Show less" : "Read the full explanation"}</button>
    </div>
  );
}

export function ObserveCard({ inc, onObjective }: { inc: Incident; onObjective: (v: number) => void }) {
  const o = inc.observe;
  const [objective, setObjective] = useState(String(o.objective * 100));
  const firing = o.ladder.tiers.find((t) => t.fires);
  return (
    <Stage title="Observe" question="Are users really getting errors, and is it urgent?" right={<Tag kind="rule" />}>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-2xl border border-white/[0.07] bg-[#17181b] p-4">
          <div className="text-muted-foreground text-[13px]">Users getting errors</div>
          <div className="mt-1 font-mono text-3xl font-semibold tracking-tight"><CountUp value={pct(o.indicator.error_ratio)} /></div>
          <div className="mt-3"><Meter value={o.indicator.error_ratio * 10} tone={o.ladder.page ? "red" : "amber"} /></div>
          <div className="text-muted-foreground mt-2 text-xs">{n(o.indicator.errors)} of {n(o.indicator.total)} requests</div>
        </div>
        <div className="rounded-2xl border border-white/[0.07] bg-[#17181b] p-4">
          <div className="text-muted-foreground flex items-center gap-1 text-[13px]">Error budget left · {o.window_days} days <Hint term="error budget" /></div>
          <div className="mt-2"><Gauge value={o.budget.remaining_fraction} label={pct(o.budget.remaining_fraction)} sub={`this incident used ${pct(o.budget.consumed_fraction)}`}
            tone={o.budget.remaining_fraction < 0.25 ? "red" : o.budget.remaining_fraction < 0.6 ? "amber" : "brand"} /></div>
        </div>
        <div className="rounded-2xl border border-white/[0.07] bg-[#17181b] p-4">
          <div className="text-muted-foreground flex items-center gap-1 text-[13px]">Alert <Hint term="alert tier" /></div>
          <div className="mt-1 flex items-center gap-2">
            <span className={`size-3 rounded-full ${o.ladder.page ? "animate-pulse bg-[#f2541b] shadow-[0_0_12px_#f2541b]" : firing ? "bg-amber-400" : "bg-brand"}`} aria-hidden />
            <span className="text-xl font-semibold">{o.ladder.page ? "Paging on-call" : firing ? "Ticket" : "No alert yet"}</span>
          </div>
          <div className="text-muted-foreground mt-2 text-xs">
            {firing ? `tier ${firing.tier} fired` : o.minutes_to_tier1 !== null ? `page in about ${o.minutes_to_tier1} min if the rate holds` : "below every alert threshold"}
          </div>
        </div>
      </div>

      <More label="Show how this was measured">
        <div className="text-xs">Measured at <b>{o.measured_at}</b>. Raw dashboard number {pct(o.indicator.raw_error_ratio)}.</div>
        <div className="flex items-end gap-2">
          <div>
            <div className="text-muted-foreground text-xs">objective (%)</div>
            <Input className="h-8 w-24" value={objective} onChange={(e) => setObjective(e.target.value)} aria-label="objective percent" />
          </div>
          <Button size="sm" variant="outline" onClick={() => onObjective(Number(objective) / 100)}>Recompute</Button>
        </div>
        <div>
          <div className="mb-1 font-medium">Exclusions (each counted on its own)</div>
          <div className="overflow-x-auto"><table className="w-full min-w-[28rem] text-xs">
            <thead className="text-muted-foreground text-left"><tr><th>rule</th><th>removed</th><th>of which errors</th><th>error rate without it</th><th>burn without it</th></tr></thead>
            <tbody>
              {o.indicator.rules.map((r) => (
                <tr key={r.id} className="border-t">
                  <td className="py-1">{r.id}{!r.enabled && " (disabled)"}</td>
                  <td>{n(r.removed)}</td><td>{n(r.removed_errors)}</td>
                  <td>{pct(r.error_ratio_without_rule)}</td><td>{r.burn_without_rule}x</td>
                </tr>
              ))}
            </tbody>
          </table></div>
          {o.side_indicators.map((s) => (
            <div key={s.name} className="mt-1 text-xs"><b>{s.name}:</b> {s.value} <span className="text-muted-foreground">({s.note})</span></div>
          ))}
        </div>
        <div>
          <div className="mb-1 flex items-center gap-1 font-medium">Burn-rate ladder (long and short window must both burn) <Hint term="burn rate" /></div>
          <div className="overflow-x-auto"><table className="w-full min-w-[28rem] text-xs">
            <thead className="text-muted-foreground text-left"><tr><th>tier</th><th>windows</th><th>threshold</th><th>long burn</th><th>short burn</th><th>decision</th></tr></thead>
            <tbody>
              {o.ladder.tiers.map((t) => (
                <tr key={t.tier} className={`border-t ${t.fires ? "bg-red-50 font-medium" : ""}`}>
                  <td className="py-1">{t.tier}</td><td>{t.long_window} + {t.short_window}</td><td>{t.factor}x</td>
                  <td>{t.long_burn}x</td><td>{t.short_burn}x</td>
                  <td>{t.fires ? (t.action === "page" ? "PAGE" : "ticket recorded") : "no"}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
          <div className="text-muted-foreground mt-1 text-xs">
            Single {o.ladder.single_window} window alone: {o.ladder.single_window_burn}x. Reading <b>{o.reading}</b>: the fixture holds 5 minutes, so the
            time before it is assumed <b>{o.prior_period}</b>.
          </div>
        </div>
        {o.metric_path && (
          <div className="text-xs">
            <b>Second, independent count from the metric series:</b> {n(o.metric_path.errors)} / {n(o.metric_path.total)} = {pct(o.metric_path.error_ratio)}, burn {o.metric_path.burn}x
            {o.metric_path.removed.length > 0 && <> · removed {o.metric_path.removed.join("; ")}</>} · series {o.metric_path.series.join(", ")}
          </div>
        )}
      </More>
    </Stage>
  );
}

type Decision = "confirm" | "correct" | "decline";

/** Plain-language verdict pill for an intent reading (rules or model). */
const INTENT_PILL: Record<string, string> = {
  mistake: "bg-[#f43f5e]/15 text-[#fecdd3] ring-[#f43f5e]/35",
  deliberate_mitigation: "bg-[#10b981]/15 text-[#a7f3d0] ring-[#10b981]/35",
  ambiguous: "bg-[#f59e0b]/15 text-[#fde68a] ring-[#f59e0b]/35",
  unknown: "bg-white/10 text-zinc-200 ring-white/15",
};
const intentPill = (reading: string) => (
  <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ring-1 ${INTENT_PILL[reading] ?? INTENT_PILL.unknown}`}>{reading.replace(/_/g, " ")}</span>
);

export function AttributeCard({ inc, busy, onDecision }: { inc: Incident; busy?: boolean; onDecision: (d: Decision, rationale: string, correction?: Record<string, string>) => void }) {
  const a = inc.attribution;
  const f = a.finding;
  const [open, setOpen] = useState<string | null>(null);
  const [rationale, setRationale] = useState("");
  const [intent, setIntent] = useState("mistake");
  const decided = inc.attribution_decision.state !== "machine_proposed";
  // Confirm/decline only while the cause is still open; the intent correction until the fix has run.
  const reviewOpen = ["NEEDS_REVIEW", "ATTRIBUTED"].includes(inc.status);
  const correctionOpen = !["EXECUTING", "VERIFYING", "RESOLVED"].includes(inc.status);
  const status = a.status === "attributed" ? ["Cause found", "bg-[#10b981]/15 text-[#a7f3d0] ring-[#10b981]/35"]
    : a.status === "correlated" ? ["Likely cause · needs your review", "bg-[#f59e0b]/15 text-[#fde68a] ring-[#f59e0b]/35"]
    : ["Not enough evidence", "bg-white/10 text-zinc-200 ring-white/15"];
  const when = f?.committed_at ?? f?.at;
  const chip = "flex items-center gap-1 rounded-md bg-white/[0.06] px-2 py-0.5";
  return (
    <Stage title="Attribute" question="What is actually broken, and who changed it?" right={<div className="flex gap-1"><Tag kind="rule" />{inc.ai.llm && <Tag kind="model" />}</div>}>
      {/* Status and failure mode in one line. */}
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded-full px-3 py-1 text-xs font-semibold ring-1 ${status[1]}`}>{status[0]}</span>
        {a.mode_info ? (
          <span className="flex items-center gap-1.5 rounded-full bg-white/[0.05] px-3 py-1 text-xs">
            failure mode <b className="font-mono">{a.mode_info.mode}</b>
            {a.mode_info.flag && a.mode_info.flag !== "-" && <span className="text-muted-foreground">· Envoy flag {a.mode_info.flag}</span>}
            <Hint term="failure mode" />
          </span>
        ) : (
          <span className="text-muted-foreground text-xs">no failure mode found in the signals</span>
        )}
      </div>

      {/* What changed: the object, a before/after diff, then who, where and when. */}
      {f?.object && (
        <div className="space-y-3 rounded-2xl border border-white/10 bg-black/25 p-4">
          <div className="text-muted-foreground text-xs">What changed</div>
          <div className="font-mono text-base font-semibold break-all text-white">{f.object}</div>
          {(f.fields?.length ?? 0) > 0 && (
            <div className="overflow-x-auto rounded-xl border border-white/[0.07] bg-[#0b0c0d] font-mono text-xs leading-6">
              {f.fields!.map((x) => (
                <div key={x.field ?? "unrecorded"}>
                  <div className="flex gap-3 bg-red-500/10 px-3 text-[#fca5a5]"><span aria-hidden>−</span><span>{(x.field ?? "field not recorded").split(".").pop()}: {x.previous_value}</span></div>
                  <div className="flex gap-3 bg-emerald-500/10 px-3 text-[#86efac]"><span aria-hidden>+</span><span>{(x.field ?? "field not recorded").split(".").pop()}: {x.current_value}</span></div>
                </div>
              ))}
            </div>
          )}
          <div className="flex flex-wrap gap-1.5 text-xs">
            {f.author && <span className={chip}><UserRound className="size-3" />changed by <b>{f.author}</b>{f.author_type && <span className="text-muted-foreground">({f.author_type.replace(/_/g, " ")})</span>}</span>}
            <span className={chip}>{f.source && f.source !== "git" ? `${f.source.replace(/_/g, " ")} change` : "git commit"}</span>
            {f.change_event && <span className={`${chip} font-mono`}>{f.change_event}</span>}
            {when && <span className={chip}><Clock className="size-3" />{bst(when)}</span>}
          </div>
          {f.message && <div className="rounded-lg border-l-2 border-white/20 pl-3 text-xs text-zinc-300 italic">&quot;{f.message}&quot;</div>}
        </div>
      )}
      {f?.statement && <Clamped text={f.statement} />}
      {f?.kind === "declined" && <div>Declined: {f.reason}</div>}

      {inc.ai.injection_flags.length > 0 && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs">
          <b>Prompt injection found and ignored</b> (treated as data, not followed):
          {inc.ai.injection_flags.map((x, i) => (
            <div key={i}>
              {x.record}.{x.field}: &quot;{x.text}&quot;
              {x.rule === "semantic" && x.similarity != null && (
                <span className="block opacity-90">Found by the meaning check in &ldquo;{x.part ?? x.text}&rdquo;: similarity {x.similarity.toFixed(2)} to the attack example &ldquo;{x.example}&rdquo;</span>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Was the change a mistake? The rules' reading and the model's reading side by side. */}
      <div>
        <div className="mb-2 text-sm font-medium">Was the change a mistake?</div>
        <div className="grid gap-2 md:grid-cols-2">
          <div className="space-y-2 rounded-xl border border-white/10 bg-white/[0.03] p-3 text-xs">
            <div className="flex items-center justify-between gap-2"><span className="text-muted-foreground">Rules say</span>{inc.ai.rules_intent && intentPill(inc.ai.rules_intent.intent_reading)}</div>
            <div className="leading-relaxed text-zinc-300">{inc.ai.rules_intent ? inc.ai.rules_intent.rationale : "no change to read"}</div>
          </div>
          <div className="space-y-2 rounded-xl border border-white/10 bg-white/[0.03] p-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="text-muted-foreground">AI model says <span className="text-zinc-500">· {inc.ai.model}</span></span>
              {inc.ai.llm && intentPill(inc.ai.llm.intent_reading)}
            </div>
            {inc.ai.llm ? (
              <div className="space-y-1 leading-relaxed text-zinc-300">
                <div>{inc.ai.llm.rationale}</div>
                <div><b className="text-zinc-100">Ask the author:</b> {inc.ai.llm.question_for_author}</div>
              </div>
            ) : inc.ai.status === "unavailable" || inc.ai.status === "manual_review" ? (
              <div className="text-amber-800"><AiDownNote error={inc.ai.error} tail="The rules reading is used and the record stays in review." /></div>
            ) : <div className="text-zinc-400">{inc.ai.adapter === "rules" ? "AI reasoning is off right now (rules only)." : inc.ai.status}</div>}
          </div>
        </div>
      </div>

      <More label="Show evidence, ruled-out causes and the AI summary">
        <div>
          <div className="mb-1 font-medium">Evidence (click to open)</div>
          <div className="flex flex-wrap gap-1">
            {a.evidence.map((e) => (
              <button key={e.id} onClick={() => setOpen(open === e.id ? null : e.id)} className="rounded border px-2 py-0.5 font-mono text-xs hover:bg-slate-50">
                {e.kind.replace("_", " ")} {e.id}
              </button>
            ))}
          </div>
          {open && <div className="mt-1 rounded bg-slate-50 p-2 font-mono text-xs">{a.evidence.find((e) => e.id === open)?.detail}</div>}
        </div>
        {a.ruled_out.length > 0 && (
          <div><div className="font-medium">Ruled out</div>
            <ul className="list-disc pl-5 text-xs">{a.ruled_out.map((r, i) => <li key={i}><b>{r.alternative}</b>: {r.reason}</li>)}</ul></div>
        )}
        {a.gaps.length > 0 && (
          <div className="text-xs text-amber-800">{a.gaps.map((g) => <div key={g}>Unknown / missing: {g}</div>)}</div>
        )}
        {(a.notes?.length ?? 0) > 0 && (
          <div className="text-muted-foreground text-xs">{(a.notes ?? []).map((g) => <div key={g}>Note on the evidence: {g}</div>)}</div>
        )}
        <div className="text-xs"><b>Summary for the on-call engineer:</b> {inc.ai.llm?.narrative ?? inc.ai.rules_narrative}
          {inc.ai.llm?.unknowns?.length ? <div>Still unknown: {inc.ai.llm.unknowns.join("; ")}</div> : null}</div>
        {inc.ai.llm && <div className="text-xs">Words the model relied on: {inc.ai.llm.quoted_words.map((w) => `"${w}"`).join(", ")}</div>}
        <div className="text-muted-foreground text-xs">Sources searched: {a.sources_searched.map((s) => `${s.source} (${s.searched ? s.records + " records" : "not available"})`).join(" · ")}</div>
      </More>

      {/* Your call: agree or not, then optionally correct the intent. */}
      <div className="space-y-3 border-t pt-4">
        {decided || !reviewOpen ? (
          <span className="flex items-center gap-2 text-xs">
            {decided ? <Tag kind="human" /> : <Tag kind="rule" />}
            Cause <b>{decided ? inc.attribution_decision.state.replace("_", " ") : "proposed by the rules and accepted by the platform"}</b>
            {inc.attribution_decision.by && ` by ${inc.attribution_decision.by}`}
          </span>
        ) : (
          <div className="space-y-2">
            <div className="text-sm font-medium">Do you agree with this cause?</div>
            <ReasonChips current={rationale} onPick={setRationale}
              yes={["Timing matches the burn", "Evidence checks out", "Author confirmed it"]}
              no={["Wrong service", "Need more data"]} />
            <div className="flex flex-wrap items-center gap-2">
              <Input className="h-11 min-w-56 flex-1" aria-label="reason for the cause decision" placeholder="…or type your own reason (optional)" value={rationale} onChange={(e) => setRationale(e.target.value)} />
              <button type="button" className={PRIMARY} disabled={busy} onClick={() => onDecision("confirm", rationale || "evidence checked")}><Check className="size-4" />Yes, this is the cause</button>
              <Button size="lg" variant="outline" className="min-h-11" disabled={busy} onClick={() => onDecision("decline", rationale || "not supported")}><X className="size-4" />No, not this</Button>
            </div>
          </div>
        )}
        {f?.change_event && correctionOpen && (
          <div className="space-y-2">
            <div className="text-sm font-medium">Correct the intent reading</div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex rounded-xl border border-white/10 bg-white/[0.03] p-1" role="group" aria-label="corrected intent reading">
                {(["mistake", "deliberate_mitigation", "ambiguous"] as const).map((k) => (
                  <button key={k} type="button" aria-pressed={intent === k} onClick={() => setIntent(k)}
                    className={`min-h-9 rounded-lg px-3 text-xs transition-colors ${intent === k ? "bg-white/15 font-medium text-white" : "text-muted-foreground hover:text-foreground"}`}>{k.replace(/_/g, " ")}</button>
                ))}
              </div>
              <Button size="lg" variant="outline" className="min-h-11" disabled={busy} onClick={() => onDecision("correct", rationale || "operator correction", { intent_reading: intent })}>Save correction</Button>
            </div>
            {inc.attribution_decision.intent_correction && (
              <div className="text-xs text-zinc-300">Corrected from <b>{inc.attribution_decision.model_reading}</b> to <b>{inc.attribution_decision.intent_correction}</b>; the safety checks below use it.</div>
            )}
          </div>
        )}
      </div>
    </Stage>
  );
}

const GUARD_COLOR = { ALLOW: "bg-emerald-50 text-emerald-800 border-emerald-200", REQUIRE_APPROVAL: "bg-amber-50 text-amber-900 border-amber-200", REFUSE: "bg-red-50 text-red-800 border-red-200" };
const SEGMENT = { ALLOW: "bg-emerald-500 shadow-[0_0_6px_rgb(16_185_129/0.6)]", REQUIRE_APPROVAL: "bg-amber-500", REFUSE: "bg-red-500" };

function GuardChecks({ chain, approved }: { chain?: Chain; approved?: boolean }) {
  if (!chain) return null;
  const stops = chain.decisions.filter((d) => d.decision !== "ALLOW" && d.guard !== "approval");
  const cleared = approved && chain.verdict === "allowed";
  const passed = chain.decisions.filter((d) => d.decision === "ALLOW").length;
  return (
    <div className="space-y-1">
      {stops.map((d) => (
        <div key={d.guard} className={`rounded border px-2 py-1 text-xs ${GUARD_COLOR[d.decision]}`}>
          <b>{d.decision === "REFUSE" ? "Refused" : cleared ? "Held, then cleared by a human approval" : "Needs approval"}: {d.guard.replace(/_/g, " ")}</b> · {d.reason}
        </div>
      ))}
      {/* One segment per safety check: green passed, amber held for a human, red refused. */}
      <div className="space-y-1.5 pt-1">
        <div className="flex items-center justify-between gap-2 text-xs">
          <span className="text-muted-foreground flex items-center gap-1">
            <b className="text-foreground font-mono text-sm">{passed}/{chain.decisions.length}</b> safety checks passed <Hint term="safety checks" />
          </span>
          {stops.length > 0 && <span className="text-amber-700 truncate">held by {stops.map((d) => d.guard.replace(/_/g, " ")).join(", ")}</span>}
        </div>
        {/* The chain as a pipeline: one node per check, joined in order. A held or refused node jumps to the decision panel. */}
        <ol className="flex items-start pt-1" aria-label={`${passed} of ${chain.decisions.length} safety checks passed`}>
          {chain.decisions.map((d, i) => (
            <li key={d.guard} className="flex min-w-0 flex-1 items-start last:flex-none">
              <span className="flex flex-col items-center gap-1">
                <button type="button" title={`${d.guard.replace(/_/g, " ")}: ${d.reason}`} aria-label={`${d.guard.replace(/_/g, " ")}: ${d.decision.toLowerCase().replace("_", " ")}`}
                  onClick={() => d.decision !== "ALLOW" && document.getElementById("next-decision")?.scrollIntoView({ behavior: "smooth", block: "start" })}
                  className={`grid size-7 shrink-0 place-items-center rounded-full font-mono text-[10px] font-bold text-[#0b0b0c] transition-transform hover:scale-110 ${SEGMENT[d.decision]} ${d.decision !== "ALLOW" ? "ring-2 ring-offset-2 ring-offset-[#0f1012] " + (d.decision === "REFUSE" ? "ring-red-400" : "ring-amber-300 animate-pulse") : ""}`}>
                  {d.decision === "ALLOW" ? "✓" : d.decision === "REFUSE" ? "✕" : "!"}
                </button>
                <span className="text-muted-foreground hidden w-14 truncate text-center text-[10px] xl:block" title={d.guard.replace(/_/g, " ")}>{d.guard.replace(/_/g, " ")}</span>
              </span>
              {i < chain.decisions.length - 1 && <span className={`mt-3.5 h-0.5 min-w-1 flex-1 rounded-full ${d.decision === "ALLOW" ? "bg-emerald-500/60" : "bg-white/10"}`} aria-hidden />}
            </li>
          ))}
        </ol>
        <details className="group">
          <summary className="text-muted-foreground hover:text-foreground w-fit cursor-pointer select-none text-xs">Every check by name</summary>
          <div className="mt-1.5 flex flex-wrap gap-1">
            {chain.decisions.map((d) => (
              <span key={d.guard} title={d.reason} className={`rounded border px-1.5 py-0.5 text-[12px] ${GUARD_COLOR[d.decision]}`}>{d.guard.replace(/_/g, " ")}</span>
            ))}
          </div>
        </details>
      </div>
    </div>
  );
}

type ApproveFn = (a: Action, decision: "approve" | "reject", rationale: string, editedSet?: Record<string, string>) => void;

/** Edit the values an action will set before approving it. The backend refuses new fields and records the edit. */
function EditValues({ action, onApprove, rationale, busy }: { action: Action; rationale: string; onApprove: ApproveFn; busy?: boolean }) {
  const current = (action.args.set ?? {}) as Record<string, string>;
  const [values, setValues] = useState<Record<string, string>>(current);
  const fields = Object.keys(current);
  if (fields.length === 0) return null;
  return (
    <details className="w-full text-xs">
      <summary className="cursor-pointer select-none">Edit the values before approving</summary>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {fields.map((field) => (
          <label key={field} className="flex items-center gap-1 font-mono">
            {field.split(".").pop()}
            <Input className="h-8 w-20" value={values[field]} onChange={(e) => setValues({ ...values, [field]: e.target.value })} />
          </label>
        ))}
        <Button size="sm" variant="outline" disabled={busy} onClick={() => onApprove(action, "approve", rationale || "approved with an edit", values)}>
          Approve with these values
        </Button>
      </div>
    </details>
  );
}

/** One proposed action with its own reason box, so typing a reason for one action never fills another's. */
function ActionBox({ inc, a, busy, onApprove, onExecute }: { inc: Incident; a: Action; busy?: boolean; onApprove: ApproveFn; onExecute: (a: Action, key: string, twice: boolean) => void }) {
  const [rationale, setRationale] = useState("");
  const ch = inc.chain?.[a.id];
  // A guard refusal cannot be approved away (the API refuses it too), so only held actions get the buttons.
  const canApprove = ["AWAITING_APPROVAL", "ESCALATED"].includes(inc.status) && ch?.verdict === "needs_approval";
  const canRun = ["AWAITING_APPROVAL", "PLANNING"].includes(inc.status) && ch?.verdict === "allowed";
  const approval = inc.approvals.find((x) => x.action_id === a.id && x.decision === "approve");
  const badge = ch?.verdict === "allowed" && approval ? `approved by ${approval.actor}` : ch?.verdict === "allowed" ? "safety checks passed" : ch?.verdict === "needs_approval" ? "needs approval" : ch?.verdict === "refused" ? "refused" : undefined;
  const badgeTone = ch?.verdict === "refused" ? GUARD_COLOR.REFUSE : ch?.verdict === "needs_approval" ? GUARD_COLOR.REQUIRE_APPROVAL : GUARD_COLOR.ALLOW;
  return (
    <div className={`space-y-2 rounded-md border p-3 ${ch?.verdict === "refused" ? "border-red-300" : ""}`}>
      <div className="flex flex-wrap items-center gap-2">
        <b className="capitalize">{a.ladder_level.replace(/_/g, " ")}</b>
        <span className="font-mono text-xs">{a.target}</span>
        <span className="text-muted-foreground text-xs">via {a.channel.replace(/_/g, " ")}</span>
        {badge && <span className={`rounded border px-1.5 py-0.5 text-[12px] font-medium ${badgeTone}`}>{badge}</span>}
      </div>
      <div className="text-xs">{a.rationale}</div>
      {a.action !== "escalate" && <GuardChecks chain={ch} approved={!!approval} />}
      {a.action !== "escalate" && !inc.plan?.draft && (canApprove || canRun) && (
        <div className="flex flex-wrap gap-2 border-t pt-2">
          {canApprove && (
            <>
              <Input className="h-8 max-w-56" aria-label={`approval reason for ${a.id}`} placeholder="approval reason (required)" value={rationale} onChange={(e) => setRationale(e.target.value)} />
              <Button size="sm" disabled={busy || !rationale.trim()} onClick={() => onApprove(a, "approve", rationale)}>Approve</Button>
              <Button size="sm" variant="outline" disabled={busy || !rationale.trim()} onClick={() => onApprove(a, "reject", rationale)}>Reject</Button>
              <EditValues action={a} onApprove={onApprove} rationale={rationale} busy={busy} />
            </>
          )}
          {canRun && (
            <ConfirmButton variant="secondary" disabled={busy} label="Execute" confirmLabel="Execute" title={`Execute ${a.ladder_level.replace(/_/g, " ")}?`}
              description={<><ChangeList inc={inc} action={a} /><div className="text-muted-foreground text-xs">Applied once (simulated cluster). A repeat with the same key is recorded as a replay.</div></>}
              onConfirm={() => onExecute(a, `${inc.id}-${a.id}`, false)} />
          )}
        </div>
      )}
    </div>
  );
}

export function DecideCard({ inc, busy, onApprove, onExecute }: {
  inc: Incident;
  busy?: boolean;
  onApprove: ApproveFn;
  onExecute: (a: Action, key: string, twice: boolean) => void;
}) {
  const r = inc.impact.retries;
  return (
    <Stage title="Decide" question="How bad is it, and what is safe to do?" right={<Tag kind="rule" />}>
      <div className="flex flex-wrap items-start gap-6">
        <div><div className="text-muted-foreground text-xs">severity</div><div className="text-xl font-semibold">{inc.severity}</div></div>
        <div className="min-w-0 flex-1">
          <div className="text-muted-foreground text-xs">why this severity</div>
          <div className="text-sm text-zinc-300">{inc.severity_reason}</div>
          {typeof (inc.impact.blast_radius as { summary?: unknown }).summary === "string" && (
            <div className="mt-1 text-xs text-zinc-300">{(inc.impact.blast_radius as { summary?: string }).summary}</div>
          )}
        </div>
      </div>
      <div className="rounded-2xl border border-white/[0.07] bg-[#17181b] p-4"><BlastMap inc={inc} /></div>

      {inc.plan && (
        <div className="space-y-2">
          <div className="font-medium">Proposed actions {inc.plan.draft && <Badge variant="secondary">draft: confirm the cause first</Badge>}</div>
          {inc.plan.actions.map((a) => <ActionBox key={a.id} inc={inc} a={a} busy={busy} onApprove={onApprove} onExecute={onExecute} />)}
        </div>
      )}

      <More label="Show impact numbers, rejected options and action details">
        <div className="overflow-x-auto"><table className="w-full min-w-[28rem] text-xs">
          <thead className="text-muted-foreground text-left"><tr><th>route</th><th>requests</th><th>errors</th><th>error rate</th></tr></thead>
          <tbody>{inc.observe.routes.map((x) => <tr key={x.route} className="border-t"><td className="py-1">{x.route}</td><td>{n(x.total)}</td><td>{n(x.errors)}</td><td>{pct(x.error_ratio)}</td></tr>)}</tbody>
        </table></div>
        <div className="text-xs">
          <b>Internal vs user-visible:</b> failed attempts {n(r.failed_attempts)} / {n(r.attempts)} = {pct(r.internal_error_rate)} · failed requests {n(r.failed_requests)} / {n(r.requests)} = {pct(r.user_visible_error_rate)}
          {r.retries > 0 && <> · rate ratio {r.rate_ratio?.toFixed(2)} · attempts per failed request {r.attempts_per_failed_request?.toFixed(2)} · load amplification {r.load_amplification?.toFixed(3)}x</>}
          {r.summary && <div>{r.summary}.</div>}
          {Object.keys(r.counters).length > 0 && <div>counters: {Object.entries(r.counters).map(([k, v]) => `${k} = ${n(v.value)} (${v.id})`).join(" · ")}</div>}
          <div className="text-muted-foreground">The error budget is charged on the user-visible rate only.</div>
        </div>
        {(inc.plan?.considered_not_proposed ?? []).map((c) => <div key={c.action} className="text-xs">Not proposed: <b>{c.action}</b>: {c.why_not}</div>)}
        {inc.plan?.actions.map((a) => (
          <div key={a.id} className="text-xs">
            <b>{a.id}</b> {a.action}: {a.idempotency_class} · {a.reversibility} · blast radius {a.blast_radius} · args <span className="font-mono">{JSON.stringify(a.args)}</span>
          </div>
        ))}
        {inc.plan && inc.plan.actions[0] && ["AWAITING_APPROVAL", "PLANNING"].includes(inc.status) && (
          <div className="flex items-center gap-2 text-xs">
            Idempotency test: send the same request twice with one key.
            <Button size="sm" variant="outline" onClick={() => onExecute(inc.plan!.actions[0], `${inc.id}-${inc.plan!.actions[0].id}`, true)}>Submit twice</Button>
          </div>
        )}
      </More>
    </Stage>
  );
}

export function VerifyCard({ inc, busy, onVerify, onClose }: { inc: Incident; busy?: boolean; onVerify: () => void; onClose: (note: string) => void }) {
  const v = inc.verification;
  const [note, setNote] = useState("");
  const started = inc.executions.length > 0 || ["VERIFYING", "RESOLVED"].includes(inc.status);
  // The backend refuses closure without a verified recovery; the button follows the same rule instead of failing on click.
  const canClose = inc.status === "VERIFYING" && !!v?.cause_removed && !!v?.symptom_resolved;
  const light = (ok: boolean | undefined, label: string) => (
    <div className="flex items-center gap-2"><span className={`h-3 w-3 rounded-full ${ok === undefined ? "bg-slate-300" : ok ? "bg-emerald-500" : "bg-red-500"}`} />{label}</div>
  );
  return (
    <Stage title="Verify and close" question="Did the fix work? Only a human closes the incident." right={<span className="flex items-center gap-1"><Tag kind="simulated" /><Hint term="simulated" /></span>}>
      {!started && <div className="text-muted-foreground text-xs">Nothing has run yet. This step opens after an action is executed.</div>}
      {started && (
        <>
          <div className="flex gap-6">{light(v?.cause_removed, "cause removed")}{light(v?.symptom_resolved, "symptom resolved")}</div>
          {v && <div className="text-muted-foreground text-xs">after the fix: {n(v.post_window.errors)} / {n(v.post_window.total)} = {pct(v.post_window.error_ratio, 3)} errors, burn {v.post_burn}x (simulated)</div>}
          {inc.closure && <div className="rounded bg-emerald-50 p-2 text-xs">Closed by {inc.closure.by}: {inc.closure.note}. Error budget used by this incident: <b>{pct(inc.closure.budget_consumed_fraction)}</b> ({n(inc.closure.budget_consumed_failures)} failures).</div>}
          {inc.status === "VERIFYING" && (
            <div className="flex flex-wrap gap-2">
              {!v && <Button size="sm" variant="secondary" disabled={busy} onClick={onVerify}>Run verification</Button>}
              <Input className="h-8 max-w-56" aria-label="closure note" placeholder="closure note" value={note} onChange={(e) => setNote(e.target.value)} />
              <ConfirmButton disabled={!canClose || busy} label="Close incident" confirmLabel="Close incident" title="Close this incident?"
                description={<>Closing is a human act. The error budget this incident used is recorded; you can reopen it from Human controls.</>}
                onConfirm={() => onClose(note || "recovery verified")} />
              {!canClose && <span className="text-muted-foreground self-center text-xs">Closing opens once both lights are green.</span>}
            </div>
          )}
          <More label="Show what was changed">
            {inc.executions.map((e, i) => (
              <div key={i} className="space-y-0.5 text-xs">
                <div><b>{e.action_id}</b> via {e.channel.replace(/_/g, " ")} (simulated cluster)</div>
                {Object.keys({ ...e.before, ...e.after }).filter((k) => e.before[k] !== e.after[k]).map((k) => (
                  <div key={k} className="font-mono">{k.split(".").pop()}: <span className="text-muted-foreground">{e.before[k] ?? "–"}</span> → <b>{e.after[k] ?? "–"}</b></div>
                ))}
              </div>
            ))}
            {v && <div className="text-xs">hold {v.hold_seconds} s · {v.simulator_note}</div>}
          </More>
        </>
      )}
    </Stage>
  );
}

export function HistoryCard({ inc }: { inc: Incident }) {
  return (
    <Stage folded title={`Audit history (${inc.history.length} events)`} question="Every step, who did it and when">
      <ol className="space-y-1 text-xs">
        {inc.history.map((h) => (
          <li key={h.id} className="border-l-2 pl-2">
            <span className="text-muted-foreground tabular-nums" title={bst(h.ts)}>{shortTime(h.ts)}</span> · <b>{h.event_type.replace(/_/g, " ")}</b> · {h.actor}{h.role && ` (${h.role})`}
            <div>{h.note}</div>
          </li>
        ))}
      </ol>
    </Stage>
  );
}

export function AgentCard({ inc }: { inc: Incident }) {
  const t = inc.ai.trajectory;
  // The input rail flags data (step 0); every other guardrail entry is a rejected model step.
  const flagged = t.filter((s) => s.guardrail === "input").length;
  const rejected = t.filter((s) => s.guardrail && s.guardrail !== "input").length;
  const [shown, setShown] = useState(t.length);
  const [playing, setPlaying] = useState(false);
  const upTo = Math.min(shown, t.length);
  // Auto-play: one step every 0.9 s, stopping at the last step.
  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => setShown((n) => { if (n >= t.length) { setPlaying(false); return n; } return n + 1; }), 900);
    return () => clearInterval(timer);
  }, [playing, t.length]);
  return (
    <Stage folded open={rejected + flagged > 0} title="AI steps and guardrails" question={`${inc.ai.model} · ${plural(t.length, "step")}${flagged ? " · injected text flagged" : ""}${rejected ? ` · ${rejected} rejected by guardrails` : ""}`} right={<Tag kind="model" />}>
      <div className="text-xs">adapter <b>{inc.ai.adapter}</b> · status {inc.ai.status}{inc.ai.stopped && ` · stopped: ${inc.ai.stopped}`}</div>
      {t.length === 0 && <div className="text-muted-foreground text-xs">No model steps for this incident.</div>}
      {t.length > 1 && (
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            <Button size="sm" variant={playing ? "secondary" : "default"} onClick={() => { if (!playing && upTo >= t.length) setShown(1); setPlaying(!playing); }}>
              {playing ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}{playing ? "Pause" : "Replay the agent"}
            </Button>
            <span className="text-muted-foreground text-xs">step {upTo} of {t.length}, rebuilt from the agent_step events</span>
          </div>
          {/* Horizontal timeline: one stop per step; red = rejected by a guardrail, amber = flagged input. Click a stop to jump. */}
          <ol className="flex items-center overflow-x-auto pb-1" aria-label="Agent steps">
            {t.map((s, i) => {
              const tone = s.guardrail === "input" ? "bg-amber-400 text-[#2a1a02]" : s.guardrail ? "bg-rose-500 text-white" : "bg-brand text-[#022c1e]";
              const reached = i < upTo;
              return (
                <li key={s.step} className="flex shrink-0 items-center">
                  <button type="button" onClick={() => { setPlaying(false); setShown(i + 1); }} title={`${s.tool}${s.guardrail ? ` · ${s.guardrail}` : ""}`}
                    className={`flex min-h-9 items-center gap-1.5 rounded-full px-2.5 font-mono text-[11px] transition-all ${reached ? tone : "bg-white/[0.06] text-zinc-400"} ${i === upTo - 1 ? "ring-2 ring-white/60" : ""}`}>
                    {s.step}<span className="max-w-28 truncate">{s.tool}</span>
                  </button>
                  {i < t.length - 1 && <span className={`h-0.5 w-4 ${i < upTo - 1 ? "bg-brand/60" : "bg-white/10"}`} aria-hidden />}
                </li>
              );
            })}
          </ol>
        </div>
      )}
      <ol className="space-y-1 text-xs">
        {t.slice(0, upTo).map((s) => (
          <li key={s.step} className={`space-y-0.5 rounded border p-1.5 ${s.guardrail === "input" ? "border-amber-200 bg-amber-50" : s.guardrail ? "border-red-200 bg-red-50" : ""}`}>
            <div className="flex flex-wrap items-center gap-x-2">
              <b>Step {s.step}</b>{s.role && <span className="rounded bg-slate-100 px-1">{s.role}</span>}
              <span className="font-mono">{s.tool}</span>
              <span className="text-muted-foreground ml-auto tabular-nums">{s.ms !== undefined && `${s.ms} ms`}{s.tokens != null && ` · ${s.tokens} tokens`}</span>
            </div>
            {s.reasoning_summary && <div>{s.reasoning_summary}</div>}
            <div className="text-muted-foreground">input {s.input_digest} → {s.result}</div>
            {s.guardrail === "input" && <div className="text-amber-800">Flagged by the <b>input</b> guardrail: {s.reason}</div>}
            {s.guardrail && s.guardrail !== "input" && <div className="text-red-800">Rejected by the <b>{s.guardrail}</b> guardrail: {s.reason}</div>}
          </li>
        ))}
      </ol>
    </Stage>
  );
}
