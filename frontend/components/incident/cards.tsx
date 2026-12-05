// Evidence panels of the incident screen, one stage tab at a time: Observe, Attribute, Decide, Verify, Activity.
// Each panel shows what the operator needs to act; tables and raw evidence sit under a folded "More" block.
// Every item says who produced it: [rule] computed by code, [model] read by the LLM, human confirmed, system refused.

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ChevronRight } from "lucide-react";
import { Input } from "@/components/ui/input";
import { ConfirmButton } from "@/components/confirm-button";
import { Hint } from "@/components/hint";
import { ChangeList } from "@/components/incident/action-panel";
import { bst, pct } from "@/lib/api";
import { STATUS_LABEL, humanize, shortTime } from "@/lib/ui";
import type { Action, Chain, Incident } from "@/lib/incident";
import { AiDownNote } from "@/components/incident/ai-down";

/** Who produced an item: computed by rules, read by the AI model, confirmed by a human, refused by the system, simulated. */
export function Tag({ kind }: { kind: "rule" | "model" | "human" | "refused" | "simulated" }) {
  const styles = {
    rule: "border-slate-200 bg-slate-50 text-slate-700",
    model: "border-brand/40 bg-brand/10 text-brand-soft",
    human: "border-emerald-200 bg-emerald-50 text-emerald-800",
    refused: "border-red-200 bg-red-50 text-red-800",
    simulated: "border-amber-200 bg-amber-50 text-amber-800",
  };
  const label = { rule: "Computed by rules", model: "AI model", human: "Human confirmed", refused: "System refused", simulated: "Simulated" };
  return <span className={`inline-flex shrink-0 items-center rounded-md border px-1.5 py-0.5 text-[12px] font-medium ${styles[kind]}`}>{label[kind]}</span>;
}

/** One evidence panel: a titled white surface. Panels sit inside the stage tabs, so they are never folded. */
export function Stage({ title, question, children, right }: { title: string; question?: string; children: React.ReactNode; right?: React.ReactNode; folded?: boolean; open?: boolean }) {
  return (
    <section className="bg-card rounded-xl border shadow-[0_1px_2px_rgba(16,24,20,0.04)]">
      <header className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2 border-b px-5 py-3.5">
        <div className="min-w-0">
          <h3 className="text-base font-semibold">{title}</h3>
          {question && <p className="text-muted-foreground text-[13px]">{question}</p>}
        </div>
        {right && <div className="flex items-center gap-1.5">{right}</div>}
      </header>
      <div className="space-y-5 p-5 text-sm">{children}</div>
    </section>
  );
}

/** Folded block for the supporting numbers a judge may ask about. */
export function More({ label = "Show details", children }: { label?: string; children: React.ReactNode }) {
  return (
    <details className="group rounded-lg border">
      <summary className="text-muted-foreground hover:text-foreground flex cursor-pointer items-center gap-2 px-3.5 py-2.5 text-[13px] font-medium select-none">
        <ChevronRight className="size-4 transition-transform group-open:rotate-90" />{label}
      </summary>
      <div className="space-y-5 border-t p-4 text-sm">{children}</div>
    </details>
  );
}

/** A labelled number: plain-language label, the value, and one line of context. */
export function Metric({ label, value, sub, big = true }: { label: React.ReactNode; value: React.ReactNode; sub?: React.ReactNode; big?: boolean }) {
  return (
    <div className="min-w-0">
      <div className="text-muted-foreground flex items-center gap-1 text-xs font-medium">{label}</div>
      <div className={`mt-1 font-semibold tracking-tight ${big ? "text-[28px] leading-8" : "text-base leading-6"}`}>{value}</div>
      {sub && <div className="text-muted-foreground mt-1 text-xs">{sub}</div>}
    </div>
  );
}

const n = (x: number) => x.toLocaleString("en-US");

export function ObserveCard({ inc, onObjective }: { inc: Incident; onObjective: (v: number) => void }) {
  const o = inc.observe;
  const [objective, setObjective] = useState(String(o.objective * 100));
  const firing = o.ladder.tiers.find((t) => t.fires);
  return (
    <Stage title="Observe" question="Are users really getting errors, and is it urgent?" right={<Tag kind="rule" />}>
      <div className="grid gap-5 sm:grid-cols-3">
        <Metric label="Users getting errors" value={pct(o.indicator.error_ratio)} sub={`${n(o.indicator.errors)} of ${n(o.indicator.total)} requests failed`} />
        <Metric label={<>Error budget left ({o.window_days} days) <Hint term="error budget" /></>} value={pct(o.budget.remaining_fraction)} sub={`This incident used ${pct(o.budget.consumed_fraction)}`} />
        <Metric label={<>Alert <Hint term="alert tier" /></>} value={o.ladder.page ? "Paging on-call" : firing ? "Ticket raised" : "No alert yet"}
          sub={firing ? `Tier ${firing.tier} fired` : o.minutes_to_tier1 !== null ? `Pages in about ${o.minutes_to_tier1} min if the rate holds` : "Below every alert threshold"} />
      </div>

      <More label="Show how this was measured">
        <p className="text-[13px]">Measured at <b className="font-medium">{bst(o.measured_at)}</b>. The raw dashboard number, before exclusions, is {pct(o.indicator.raw_error_ratio)}.</p>
        <div className="flex items-end gap-2">
          <div>
            <div className="text-muted-foreground mb-1 text-xs font-medium">Objective (%)</div>
            <Input className="h-8 w-24" value={objective} onChange={(e) => setObjective(e.target.value)} aria-label="objective percent" />
          </div>
          <Button size="sm" variant="outline" onClick={() => onObjective(Number(objective) / 100)}>Recompute</Button>
        </div>
        <div>
          <h4 className="mb-2 text-[13px] font-semibold">Exclusions, each counted on its own</h4>
          <div className="overflow-x-auto rounded-lg border"><table className="dt min-w-[32rem]">
            <thead><tr><th>Rule</th><th className="num">Removed</th><th className="num">Of which errors</th><th className="num">Error rate without it</th><th className="num">Burn without it</th></tr></thead>
            <tbody>
              {o.indicator.rules.map((r) => (
                <tr key={r.id}>
                  <td>{r.id}{!r.enabled && " (disabled)"}</td>
                  <td className="num">{n(r.removed)}</td><td className="num">{n(r.removed_errors)}</td>
                  <td className="num">{pct(r.error_ratio_without_rule)}</td><td className="num">{r.burn_without_rule}x</td>
                </tr>
              ))}
            </tbody>
          </table></div>
          {o.side_indicators.map((s) => (
            <div key={s.name} className="mt-2 text-[13px]"><b className="font-medium">{s.name}:</b> {s.value} <span className="text-muted-foreground">({s.note})</span></div>
          ))}
        </div>
        <div>
          <h4 className="mb-2 flex items-center gap-1 text-[13px] font-semibold">Burn-rate ladder: the long and the short window must both burn <Hint term="burn rate" /></h4>
          <div className="overflow-x-auto rounded-lg border"><table className="dt min-w-[32rem]">
            <thead><tr><th>Tier</th><th>Windows</th><th className="num">Threshold</th><th className="num">Long burn</th><th className="num">Short burn</th><th>Decision</th></tr></thead>
            <tbody>
              {o.ladder.tiers.map((t) => (
                <tr key={t.tier} className={t.fires ? "bg-red-50 font-medium" : ""}>
                  <td>{t.tier}</td><td>{t.long_window} and {t.short_window}</td><td className="num">{t.factor}x</td>
                  <td className="num">{t.long_burn}x</td><td className="num">{t.short_burn}x</td>
                  <td>{t.fires ? (t.action === "page" ? "Page on-call" : "Ticket") : "No"}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
          <p className="text-muted-foreground mt-2 text-xs">
            Single {o.ladder.single_window} window alone: {o.ladder.single_window_burn}x. Reading <b>{o.reading}</b>: the fixture holds 5 minutes, so the
            time before it is assumed <b>{o.prior_period}</b>.
          </p>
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

export function AttributeCard({ inc, busy, onDecision }: { inc: Incident; busy?: boolean; onDecision: (d: Decision, rationale: string, correction?: Record<string, string>) => void }) {
  const a = inc.attribution;
  const f = a.finding;
  const [open, setOpen] = useState<string | null>(null);
  const [rationale, setRationale] = useState("");
  const [intent, setIntent] = useState("mistake");
  const verdict = a.status === "attributed" ? "cause found" : a.status === "correlated" ? "likely cause: needs your review" : "not enough evidence";
  const decided = inc.attribution_decision.state !== "machine_proposed";
  // Confirm/decline only while the cause is still open; the intent correction until the fix has run.
  const reviewOpen = ["NEEDS_REVIEW", "ATTRIBUTED"].includes(inc.status);
  const correctionOpen = !["EXECUTING", "VERIFYING", "RESOLVED"].includes(inc.status);
  return (
    <Stage title="Attribute" question="What is actually broken, and who changed it?" right={<><Tag kind="rule" />{inc.ai.llm && <Tag kind="model" />}</>}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className={`rounded-md border px-2 py-0.5 text-xs font-semibold ${a.status === "attributed" ? "border-red-200 bg-red-50 text-red-800" : a.status === "correlated" ? "border-amber-200 bg-amber-50 text-amber-900" : "border-slate-200 bg-slate-50 text-slate-700"}`}>{verdict.charAt(0).toUpperCase() + verdict.slice(1)}</span>
        {a.mode_info ? (
          <span className="flex items-center gap-1 text-[13px]">Failure mode <b className="font-semibold">{a.mode_info.mode.replace(/_/g, " ")}</b> <span className="text-muted-foreground">(proxy flag {a.mode_info.flag})</span> <Hint term="failure mode" /></span>
        ) : (
          <span className="text-muted-foreground text-[13px]">No failure mode could be classified from the signals.</span>
        )}
      </div>

      {f?.object && (
        <div className="overflow-hidden rounded-lg border">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b bg-muted/40 px-4 py-2.5">
            <span className="font-mono text-[13px] font-medium">{f.object}</span>
            <span className="text-muted-foreground text-xs">
              {f.source && f.source !== "git" ? `${f.source.replace(/_/g, " ")} change` : "Commit"} <span className="font-mono">{f.change_event}</span>
              {(f.committed_at || f.at) && <>, {bst(f.committed_at ?? f.at)}</>}
            </span>
          </div>
          {(f.fields?.length ?? 0) > 0 && (
            <table className="dt">
              <thead><tr><th>Field</th><th className="num">Before</th><th className="num">After</th></tr></thead>
              <tbody>
                {f.fields!.map((x) => (
                  <tr key={x.field ?? "unrecorded"}>
                    <td className="font-mono text-xs">{(x.field ?? "field not recorded").split(".").pop()}</td>
                    <td className="num text-muted-foreground">{x.previous_value ?? "?"}</td>
                    <td className="num font-semibold text-red-700">{x.current_value ?? "?"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <div className="space-y-1 border-t px-4 py-3 text-[13px]">
            <div>Changed by <b className="font-semibold">{f.author}</b> <span className="text-muted-foreground">({f.author_type})</span></div>
            {f.message && <div className="text-muted-foreground">Message: &ldquo;{f.message}&rdquo;</div>}
          </div>
        </div>
      )}
      {f?.statement && <p className="max-w-[80ch] text-[14px] leading-relaxed">{humanize(f.statement)}</p>}
      {f?.kind === "declined" && <p className="max-w-[80ch]">Declined: {humanize(f.reason)}</p>}

      {inc.ai.injection_flags.length > 0 && (
        <div className="rounded-lg border border-red-200 bg-red-50/70 px-4 py-3 text-[13px] text-red-900">
          <div className="font-semibold">Prompt injection found and ignored</div>
          <div className="text-red-800/90 mb-1.5 text-xs">The text was treated as data and not followed.</div>
          <ul className="space-y-1">{inc.ai.injection_flags.map((x, i) => (
            <li key={i}>
              <span className="font-mono text-xs">{x.record}.{x.field}</span>: &ldquo;{x.text}&rdquo;
              {x.rule === "semantic" && x.similarity != null && (
                <span className="text-red-800/90 block text-xs">Found by the meaning check in &ldquo;{x.part ?? x.text}&rdquo;: similarity {x.similarity.toFixed(2)} to the attack example &ldquo;{x.example}&rdquo;</span>
              )}
            </li>
          ))}</ul>
        </div>
      )}

      <div>
        <h4 className="mb-2 text-[13px] font-semibold">Was the change a mistake?</h4>
        <div className="grid gap-3 md:grid-cols-2">
          <div className="rounded-lg border p-3.5">
            <div className="mb-2 flex items-center justify-between gap-2"><Tag kind="rule" />{inc.ai.rules_intent && <Reading value={inc.ai.rules_intent.intent_reading} />}</div>
            <p className="text-[13px] leading-relaxed">{inc.ai.rules_intent ? humanize(inc.ai.rules_intent.rationale) : "No change to read."}</p>
          </div>
          <div className="rounded-lg border p-3.5">
            <div className="mb-2 flex items-center justify-between gap-2">
              <span className="flex items-center gap-2"><Tag kind="model" /><span className="text-muted-foreground truncate text-xs">{inc.ai.model}</span></span>
              {inc.ai.llm && <Reading value={inc.ai.llm.intent_reading} />}
            </div>
            <div className="text-[13px] leading-relaxed">
              {inc.ai.llm ? (
                <>
                  <p>{humanize(inc.ai.llm.rationale)}</p>
                  {inc.ai.llm.question_for_author?.trim() && <p className="mt-2"><b className="font-medium">Ask the author:</b> {inc.ai.llm.question_for_author}</p>}
                </>
              ) : inc.ai.status === "unavailable" || inc.ai.status === "manual_review" ? (
                <div className="text-amber-800"><AiDownNote error={inc.ai.error} tail="The rules reading is used and the record stays in review." /></div>
              ) : inc.ai.adapter === "rules" ? <span className="text-muted-foreground">AI reasoning is off. Switch &quot;AI reasoning&quot; in the top bar to use the model.</span> : inc.ai.status}
            </div>
          </div>
        </div>
      </div>

      <More label="Evidence, ruled-out causes and the summary">
        <div>
          <h4 className="mb-2 text-[13px] font-semibold">Evidence</h4>
          <div className="flex flex-wrap gap-1.5">
            {a.evidence.map((e) => (
              <button key={e.id} onClick={() => setOpen(open === e.id ? null : e.id)} aria-expanded={open === e.id}
                className={`rounded-md border px-2 py-1 text-xs hover:bg-slate-50 ${open === e.id ? "border-brand bg-accent" : ""}`}>
                {e.kind.replace(/_/g, " ")} <span className="font-mono">{e.id}</span>
              </button>
            ))}
          </div>
          {open && <div className="mt-2 rounded-lg bg-muted p-3 font-mono text-xs leading-relaxed break-words">{a.evidence.find((e) => e.id === open)?.detail}</div>}
        </div>
        {a.ruled_out.length > 0 && (
          <div>
            <h4 className="mb-2 text-[13px] font-semibold">Ruled out</h4>
            <ul className="space-y-1.5 text-[13px]">{a.ruled_out.map((r, i) => <li key={i} className="flex gap-2"><span className="text-muted-foreground">✕</span><span><b className="font-medium">{r.alternative}</b>: {humanize(r.reason)}</span></li>)}</ul>
          </div>
        )}
        {a.gaps.length > 0 && (
          <div>
            <h4 className="mb-2 text-[13px] font-semibold">Unknown or missing</h4>
            <ul className="space-y-1 text-[13px] text-amber-900">{a.gaps.map((g) => <li key={g}>{humanize(g)}</li>)}</ul>
          </div>
        )}
        {(a.notes?.length ?? 0) > 0 && (
          <div>
            <h4 className="mb-2 text-[13px] font-semibold">Notes on the evidence</h4>
            <ul className="text-muted-foreground space-y-1 text-[13px]">{(a.notes ?? []).map((g) => <li key={g}>{humanize(g)}</li>)}</ul>
          </div>
        )}
        <div>
          <h4 className="mb-1 text-[13px] font-semibold">Summary for the on-call engineer</h4>
          <p className="max-w-[80ch] text-[13px] leading-relaxed">{humanize(inc.ai.llm?.narrative ?? inc.ai.rules_narrative)}</p>
          {inc.ai.llm?.unknowns?.length ? <p className="mt-1 text-[13px]">Still unknown: {inc.ai.llm.unknowns.join("; ")}</p> : null}
          {inc.ai.llm && <p className="text-muted-foreground mt-1 text-xs">Words the model relied on: {inc.ai.llm.quoted_words.map((w) => `"${w}"`).join(", ")}</p>}
        </div>
        <p className="text-muted-foreground text-xs">Sources searched: {a.sources_searched.map((s) => `${s.source.replace(/_/g, " ")} (${s.searched ? `${s.records} records` : "not available"})`).join(", ")}</p>
      </More>

      <div className="flex flex-wrap items-center gap-2 border-t pt-4">
        {decided || !reviewOpen ? (
          <span className="flex items-center gap-2 text-[13px]">
            {decided ? <Tag kind="human" /> : <Tag kind="rule" />}
            Cause {decided ? inc.attribution_decision.state.replace(/_/g, " ") : "proposed by the rules and accepted by the platform"}
            {inc.attribution_decision.by && <> by <b className="font-medium">{inc.attribution_decision.by}</b></>}
          </span>
        ) : (
          <>
            <span className="text-[13px] font-medium">Do you agree with this cause?</span>
            <Input className="h-8 max-w-60" aria-label="reason for the cause decision" placeholder="Reason (optional)" value={rationale} onChange={(e) => setRationale(e.target.value)} />
            <Button size="sm" disabled={busy} onClick={() => onDecision("confirm", rationale || "evidence checked")}>Confirm</Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onDecision("decline", rationale || "not supported")}>Decline</Button>
          </>
        )}
      </div>
      {f?.change_event && correctionOpen && (
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          <span className="font-medium">Correct the intent reading</span>
          <select className="h-8 rounded-md border bg-card px-2 text-[13px]" aria-label="corrected intent reading" value={intent} onChange={(e) => setIntent(e.target.value)}>
            <option value="mistake">Mistake</option>
            <option value="deliberate_mitigation">Deliberate mitigation</option>
            <option value="ambiguous">Ambiguous</option>
          </select>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => onDecision("correct", rationale || "operator correction", { intent_reading: intent })}>Record correction</Button>
          {inc.attribution_decision.intent_correction && (
            <span className="text-muted-foreground">Corrected from <b className="text-foreground font-medium">{inc.attribution_decision.model_reading}</b> to <b className="text-foreground font-medium">{inc.attribution_decision.intent_correction}</b>. The safety checks use it.</span>
          )}
        </div>
      )}
    </Stage>
  );
}

/** An intent reading (mistake, deliberate mitigation, ambiguous, unknown) as a small labelled chip. */
function Reading({ value }: { value: string }) {
  const tone = value === "mistake" ? "border-red-200 bg-red-50 text-red-800" : value === "deliberate_mitigation" ? "border-sky-200 bg-sky-50 text-sky-800" : "border-amber-200 bg-amber-50 text-amber-900";
  const text = value.replace(/_/g, " ");
  return <span className={`rounded-md border px-1.5 py-0.5 text-[12px] font-semibold ${tone}`}>{text.charAt(0).toUpperCase() + text.slice(1)}</span>;
}

const GUARD_COLOR = { ALLOW: "bg-emerald-50 text-emerald-800 border-emerald-200", REQUIRE_APPROVAL: "bg-amber-50 text-amber-900 border-amber-200", REFUSE: "bg-red-50 text-red-800 border-red-200" };
const SEGMENT = { ALLOW: "bg-emerald-500 shadow-[0_0_6px_rgb(16_185_129/0.6)]", REQUIRE_APPROVAL: "bg-amber-500", REFUSE: "bg-red-500" };

function GuardChecks({ chain, approved }: { chain?: Chain; approved?: boolean }) {
  if (!chain) return null;
  const stops = chain.decisions.filter((d) => d.decision !== "ALLOW" && d.guard !== "approval");
  const cleared = approved && chain.verdict === "allowed";
  const passed = chain.decisions.filter((d) => d.decision === "ALLOW").length;
  return (
    <div className="space-y-2">
      {stops.map((d) => (
        <div key={d.guard} className={`rounded-lg border px-3 py-2 text-[13px] ${GUARD_COLOR[d.decision]}`}>
          <b className="font-semibold">{d.decision === "REFUSE" ? "Refused" : cleared ? "Held, then cleared by a human approval" : "Needs approval"}: {d.guard.replace(/_/g, " ")}.</b> {humanize(d.reason)}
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
        <div className="flex gap-1" role="img" aria-label={`${passed} of ${chain.decisions.length} safety checks passed`}>
          {chain.decisions.map((d) => (
            <span key={d.guard} title={`${d.guard.replace(/_/g, " ")}: ${humanize(d.reason)}`}
              className={`h-1.5 flex-1 rounded-full ${SEGMENT[d.decision]}`} />
          ))}
        </div>
        <details className="group">
          <summary className="text-muted-foreground hover:text-foreground w-fit cursor-pointer select-none text-xs">Every check by name</summary>
          <div className="mt-1.5 flex flex-wrap gap-1">
            {chain.decisions.map((d) => (
              <span key={d.guard} title={humanize(d.reason)} className={`rounded border px-1.5 py-0.5 text-[12px] ${GUARD_COLOR[d.decision]}`}>{d.guard.replace(/_/g, " ")}</span>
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
    <details className="group w-full text-[13px]">
      <summary className="text-muted-foreground hover:text-foreground flex cursor-pointer items-center gap-1.5 text-xs font-medium select-none">
        <ChevronRight className="size-3.5 transition-transform group-open:rotate-90" />Edit the values before approving
      </summary>
      <div className="mt-2 flex flex-wrap items-end gap-3">
        {fields.map((field) => (
          <label key={field} className="flex flex-col gap-1">
            <span className="text-muted-foreground font-mono text-xs">{field.split(".").pop()}</span>
            <Input className="h-8 w-24" value={values[field]} onChange={(e) => setValues({ ...values, [field]: e.target.value })} />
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
/** How an action reaches the platform, in plain words. */
const CHANNEL: Record<string, string> = {
  git_pr: "Applied as a Git pull request.",
  gitops: "Applied through the GitOps repository.",
  direct_apply: "Applied directly to the cluster.",
  notification: "Sent as a notification.",
  feature_flag: "Applied by flipping the feature flag.",
};

function ActionBox({ inc, a, busy, onApprove, onExecute }: { inc: Incident; a: Action; busy?: boolean; onApprove: ApproveFn; onExecute: (a: Action, key: string, twice: boolean) => void }) {
  const [rationale, setRationale] = useState("");
  const ch = inc.chain?.[a.id];
  // A guard refusal cannot be approved away (the API refuses it too), so only held actions get the buttons.
  const canApprove = ["AWAITING_APPROVAL", "ESCALATED"].includes(inc.status) && ch?.verdict === "needs_approval";
  const canRun = ["AWAITING_APPROVAL", "PLANNING"].includes(inc.status) && ch?.verdict === "allowed";
  const approval = inc.approvals.find((x) => x.action_id === a.id && x.decision === "approve");
  const badge = ch?.verdict === "allowed" && approval ? `Approved by ${approval.actor}` : ch?.verdict === "allowed" ? "Safety checks passed" : ch?.verdict === "needs_approval" ? "Needs approval" : ch?.verdict === "refused" ? "Refused" : undefined;
  const badgeTone = ch?.verdict === "refused" ? GUARD_COLOR.REFUSE : ch?.verdict === "needs_approval" ? GUARD_COLOR.REQUIRE_APPROVAL : GUARD_COLOR.ALLOW;
  const title = a.ladder_level.replace(/_/g, " ");
  return (
    <li className={`space-y-3 rounded-lg border p-4 ${ch?.verdict === "refused" ? "border-red-200" : ""}`}>
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
        <span title={`Step ${a.ladder_position} on the remediation ladder: lower steps are less invasive`} className="text-muted-foreground grid size-6 place-items-center rounded-full border text-xs font-semibold tabular-nums">{a.ladder_position}</span>
        <b className="text-[15px] font-semibold">{title.charAt(0).toUpperCase() + title.slice(1)}</b>
        <span className="font-mono text-xs">{a.target}</span>
        {badge && <span className={`ml-auto rounded-md border px-1.5 py-0.5 text-[12px] font-semibold ${badgeTone}`}>{badge}</span>}
      </div>
      <div>
        <p className="text-[13px] leading-relaxed first-letter:uppercase">{humanize(a.rationale)}</p>
        <p className="text-muted-foreground text-xs">{CHANNEL[a.channel] ?? `Applied through ${a.channel.replace(/_/g, " ")}.`}</p>
      </div>
      {a.action !== "escalate" && <GuardChecks chain={ch} approved={!!approval} />}
      {a.action !== "escalate" && !inc.plan?.draft && (canApprove || canRun) && (
        <div className="flex flex-wrap items-center gap-2 border-t pt-3">
          {canApprove && (
            <>
              <Input className="h-8 max-w-64" aria-label={`approval reason for ${a.id}`} placeholder="Approval reason (required)" value={rationale} onChange={(e) => setRationale(e.target.value)} />
              <Button size="sm" disabled={busy || !rationale.trim()} onClick={() => onApprove(a, "approve", rationale)}>Approve</Button>
              <Button size="sm" variant="outline" disabled={busy || !rationale.trim()} onClick={() => onApprove(a, "reject", rationale)}>Reject</Button>
              <EditValues action={a} onApprove={onApprove} rationale={rationale} busy={busy} />
            </>
          )}
          {canRun && (
            <ConfirmButton disabled={busy} label="Execute" confirmLabel="Execute" title={`Execute ${title}?`}
              description={<><ChangeList inc={inc} action={a} /><div className="text-muted-foreground text-xs">Applied once (simulated cluster). A repeat with the same key is recorded as a replay.</div></>}
              onConfirm={() => onExecute(a, `${inc.id}-${a.id}`, false)} />
          )}
        </div>
      )}
    </li>
  );
}

export function DecideCard({ inc, busy, onApprove, onExecute }: {
  inc: Incident;
  busy?: boolean;
  onApprove: ApproveFn;
  onExecute: (a: Action, key: string, twice: boolean) => void;
}) {
  const b = inc.impact.blast_radius;
  const r = inc.impact.retries;
  return (
    <Stage title="Decide" question="How bad is it, and what is safe to do?" right={<Tag kind="rule" />}>
      <div className="grid gap-5 sm:grid-cols-[auto_1fr]">
        <Metric label={<>Severity <Hint term="severity" /></>} value={inc.severity} />
        <div className="min-w-0">
          <div className="text-muted-foreground text-xs font-medium">Affected path</div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[13px]">
            {b.call_path.map((svc, i) => (
              <span key={svc} className="flex items-center gap-1.5">{i > 0 && <span className="text-muted-foreground">→</span>}<span className="rounded-md border bg-card px-2 py-0.5 font-mono text-xs">{svc}</span></span>
            ))}
            {b.pod && <span className="text-muted-foreground text-xs">pod <span className="font-mono">{b.pod}</span></span>}
          </div>
          <p className="text-muted-foreground mt-1.5 text-xs first-letter:uppercase">{humanize(inc.severity_reason)}</p>
          {typeof (b as { summary?: unknown }).summary === "string" && (
            <p className="mt-1 text-xs first-letter:uppercase">{humanize((b as { summary?: string }).summary ?? "")}</p>
          )}
        </div>
      </div>

      {inc.plan && (
        <div className="space-y-2.5">
          <h4 className="flex items-center gap-2 text-[13px] font-semibold">
            Proposed actions, least invasive first
            {inc.plan.draft && <span className="rounded-md border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-[12px] font-medium text-amber-900">Draft: confirm the cause first</span>}
          </h4>
          <ol className="space-y-2.5">
            {inc.plan.actions.map((a) => <ActionBox key={a.id} inc={inc} a={a} busy={busy} onApprove={onApprove} onExecute={onExecute} />)}
          </ol>
        </div>
      )}

      <More label="Impact numbers, options not proposed and action details">
        <div className="overflow-x-auto rounded-lg border"><table className="dt min-w-[32rem]">
          <thead><tr><th>Route</th><th className="num">Requests</th><th className="num">Errors</th><th className="num">Error rate</th></tr></thead>
          <tbody>{inc.observe.routes.map((x) => <tr key={x.route}><td className="font-mono text-xs">{x.route}</td><td className="num">{n(x.total)}</td><td className="num">{n(x.errors)}</td><td className="num">{pct(x.error_ratio)}</td></tr>)}</tbody>
        </table></div>
        <div>
          <h4 className="mb-2 text-[13px] font-semibold">Internal versus user-visible errors</h4>
          <div className="grid gap-4 sm:grid-cols-2">
            <Metric big={false} label="Failed attempts inside the mesh" value={pct(r.internal_error_rate)} sub={`${n(r.failed_attempts)} of ${n(r.attempts)} attempts`} />
            <Metric big={false} label="Failed requests users saw" value={pct(r.user_visible_error_rate)} sub={`${n(r.failed_requests)} of ${n(r.requests)} requests. The error budget is charged on this one.`} />
          </div>
          {r.retries > 0 && <p className="text-muted-foreground mt-2 text-xs">Rate ratio {r.rate_ratio?.toFixed(2)}, attempts per failed request {r.attempts_per_failed_request?.toFixed(2)}, load amplification {r.load_amplification?.toFixed(3)}x.</p>}
          {r.summary && <p className="text-muted-foreground mt-1 text-xs first-letter:uppercase">{humanize(r.summary)}.</p>}
          {Object.keys(r.counters).length > 0 && <p className="text-muted-foreground mt-1 text-xs">Counters: {Object.entries(r.counters).map(([k, v]) => `${k} = ${n(v.value)} (${v.id})`).join(", ")}</p>}
        </div>
        {(inc.plan?.considered_not_proposed ?? []).length > 0 && (
          <div>
            <h4 className="mb-2 text-[13px] font-semibold">Considered, not proposed</h4>
            <ul className="space-y-1 text-[13px]">{inc.plan!.considered_not_proposed.map((c) => <li key={c.action}><b className="font-medium">{c.action.replace(/_/g, " ")}</b>: {humanize(c.why_not)}</li>)}</ul>
          </div>
        )}
        {inc.plan && (
          <div className="overflow-x-auto rounded-lg border"><table className="dt min-w-[36rem]">
            <thead><tr><th>Action</th><th>Repeat-safe</th><th>Reversible</th><th>Blast radius</th><th>Arguments</th></tr></thead>
            <tbody>{inc.plan.actions.map((a) => (
              <tr key={a.id}><td><b className="font-medium">{a.id}</b> {a.action.replace(/_/g, " ")}</td><td>{a.idempotency_class.replace(/_/g, " ")}</td><td>{a.reversibility.replace(/_/g, " ")}</td><td>{a.blast_radius.replace(/_/g, " ")}</td><td className="font-mono text-xs break-all">{JSON.stringify(a.args)}</td></tr>
            ))}</tbody>
          </table></div>
        )}
        {inc.plan && inc.plan.actions[0] && ["AWAITING_APPROVAL", "PLANNING"].includes(inc.status) && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-dashed p-3 text-[13px]">
            <span>Idempotency test: send the same request twice with one key. It is applied once and the second is recorded as a replay.</span>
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
  const light = (ok: boolean | undefined, label: string, detail: string) => (
    <div className={`flex items-start gap-3 rounded-lg border p-3.5 ${ok === undefined ? "" : ok ? "border-emerald-200 bg-emerald-50/60" : "border-red-200 bg-red-50/60"}`}>
      <span className={`mt-1 size-3 shrink-0 rounded-full ${ok === undefined ? "bg-slate-300" : ok ? "bg-emerald-500" : "bg-red-500"}`} />
      <span><span className="block text-[14px] font-semibold">{label}: {ok === undefined ? "not checked yet" : ok ? "yes" : "no"}</span><span className="text-muted-foreground block text-xs">{detail}</span></span>
    </div>
  );
  return (
    <Stage title="Verify and close" question="Did the fix work? Only a human closes the incident." right={<><Tag kind="simulated" /><Hint term="simulated" /></>}>
      {!started && <p className="text-muted-foreground">Nothing has run yet. This step opens after an action is executed.</p>}
      {started && (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            {light(v?.cause_removed, "Cause removed", "The changed field is back to a safe value.")}
            {light(v?.symptom_resolved, "Symptom resolved", "Users stopped failing in the window after the fix.")}
          </div>
          {v && <p className="text-muted-foreground text-[13px]">After the fix: {n(v.post_window.errors)} of {n(v.post_window.total)} requests failed ({pct(v.post_window.error_ratio, 3)}), burn {v.post_burn}x. Simulated.</p>}
          {inc.closure && (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 px-4 py-3 text-[13px]">
              Closed by <b className="font-semibold">{inc.closure.by}</b>: &ldquo;{inc.closure.note}&rdquo;. Error budget used by this incident: <b className="font-semibold">{pct(inc.closure.budget_consumed_fraction)}</b> ({n(inc.closure.budget_consumed_failures)} failures).
            </div>
          )}
          {inc.status === "VERIFYING" && (
            <div className="flex flex-wrap items-center gap-2 border-t pt-4">
              {!v && <Button size="sm" disabled={busy} onClick={onVerify}>Run verification</Button>}
              <Input className="h-8 max-w-64" aria-label="closure note" placeholder="Closure note" value={note} onChange={(e) => setNote(e.target.value)} />
              <ConfirmButton disabled={!canClose || busy} label="Close incident" confirmLabel="Close incident" title="Close this incident?"
                description={<>Closing is a human act. The error budget this incident used is recorded; you can reopen it from Controls.</>}
                onConfirm={() => onClose(note || "recovery verified")} />
              {!canClose && <span className="text-muted-foreground text-xs">Closing opens once both checks are green.</span>}
            </div>
          )}
          <More label="What was changed">
            {inc.executions.map((e, i) => (
              <div key={i} className="space-y-1.5">
                <div className="text-[13px]"><b className="font-medium">{e.action_id}</b> through {e.channel.replace(/_/g, " ")} (simulated cluster)</div>
                <div className="overflow-x-auto rounded-lg border"><table className="dt">
                  <thead><tr><th>Field</th><th className="num">Before</th><th className="num">After</th></tr></thead>
                  <tbody>{Object.keys({ ...e.before, ...e.after }).filter((k) => e.before[k] !== e.after[k]).map((k) => (
                    <tr key={k}><td className="font-mono text-xs">{k.split(".").pop()}</td><td className="num text-muted-foreground">{e.before[k] ?? "–"}</td><td className="num font-semibold">{e.after[k] ?? "–"}</td></tr>
                  ))}</tbody>
                </table></div>
              </div>
            ))}
            {v && <p className="text-muted-foreground text-xs">Held for {v.hold_seconds} s. {v.simulator_note}</p>}
          </More>
        </>
      )}
    </Stage>
  );
}

const TRANSITION = /^([A-Z_]+) -> ([A-Z_]+):\s*/;

/** One audit event: time, who, the status change as two chips (when there is one) and the note, folded when long. */
function HistoryRow({ h }: { h: Incident["history"][number] }) {
  const [open, setOpen] = useState(false);
  const m = h.note?.match(TRANSITION);
  const note = humanize(m ? h.note!.slice(m[0].length) : h.note);
  const long = note.length > 180;
  return (
    <li className="grid grid-cols-[4.5rem_1rem_1fr] gap-x-2 pb-3 last:pb-0">
      <span className="text-muted-foreground pt-0.5 text-xs tabular-nums" title={bst(h.ts)}>{shortTime(h.ts).replace(" BST", "")}</span>
      <span className="relative flex justify-center">
        <span className={`mt-1.5 size-2.5 rounded-full ${h.role ? "bg-brand" : "bg-slate-300"}`} />
      </span>
      <div className="min-w-0 text-[13px]">
        <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1">
          <b className="font-medium">{h.event_type.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}</b>
          <span className="text-muted-foreground">by {h.actor}{h.role && ` (${h.role})`}</span>
          {m && (
            <span className="text-muted-foreground inline-flex items-center gap-1 text-[12px]">
              <span className="rounded border bg-card px-1">{STATUS_LABEL[m[1]] ?? m[1]}</span>→<span className="rounded border bg-card px-1 font-medium text-foreground">{STATUS_LABEL[m[2]] ?? m[2]}</span>
            </span>
          )}
        </div>
        {note && <div className={`text-muted-foreground break-words first-letter:uppercase ${long && !open ? "line-clamp-2" : ""}`}>{note}</div>}
        {long && <button onClick={() => setOpen(!open)} className="text-brand-soft text-xs font-medium hover:underline">{open ? "Show less" : "Show more"}</button>}
      </div>
    </li>
  );
}

export function HistoryCard({ inc }: { inc: Incident }) {
  return (
    <Stage title="Audit history" question={`Every step, who did it and when (${inc.history.length} events). Green dots are human actions.`}>
      <ol className="relative space-y-0">
        {inc.history.map((h) => <HistoryRow key={h.id} h={h} />)}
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
  const upTo = Math.min(shown, t.length);
  return (
    <Stage title="AI steps and guardrails" question={`${(inc.ai.model ?? inc.ai.adapter).replace(/^./, (c) => c.toUpperCase())}, ${t.length} step${t.length === 1 ? "" : "s"}${flagged ? ", injected text flagged" : ""}${rejected ? `, ${rejected} rejected by guardrails` : ""}`} right={<Tag kind={inc.ai.adapter === "rules" ? "rule" : "model"} />}>
      <p className="text-muted-foreground text-xs">Adapter <b className="text-foreground font-medium">{inc.ai.adapter}</b>, status {inc.ai.status}{inc.ai.stopped && `, stopped: ${inc.ai.stopped}`}.</p>
      {t.length === 0 && <p className="text-muted-foreground">No model steps for this incident.</p>}
      {t.length > 1 && (
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          <span className="font-medium">Replay</span>
          <Button size="sm" variant="outline" onClick={() => setShown(Math.max(1, upTo - 1))}>Previous step</Button>
          <Button size="sm" variant="outline" onClick={() => setShown(Math.min(t.length, upTo + 1))}>Next step</Button>
          <span className="text-muted-foreground text-xs">Showing {upTo} of {t.length}, rebuilt from the recorded agent steps</span>
        </div>
      )}
      <ol className="space-y-2">
        {t.slice(0, upTo).map((s) => (
          <li key={s.step} className={`space-y-1 rounded-lg border p-3 text-[13px] ${s.guardrail === "input" ? "border-amber-200 bg-amber-50/60" : s.guardrail ? "border-red-200 bg-red-50/60" : ""}`}>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <b className="font-semibold">Step {s.step}</b>{s.role && <span className="rounded-md border bg-card px-1.5 text-xs">{s.role}</span>}
              <span className="font-mono text-xs">{s.tool}</span>
              <span className="text-muted-foreground ml-auto text-xs tabular-nums">{s.ms !== undefined && `${s.ms} ms`}{s.tokens != null && `, ${s.tokens} tokens`}</span>
            </div>
            {s.reasoning_summary && <p>{humanize(s.reasoning_summary)}</p>}
            <p className="text-muted-foreground text-xs break-words">Input {s.input_digest} → {s.result}</p>
            {s.guardrail === "input" && <p className="text-amber-900">Flagged by the <b className="font-semibold">input</b> guardrail: {s.reason}</p>}
            {s.guardrail && s.guardrail !== "input" && <p className="text-red-800">Rejected by the <b className="font-semibold">{s.guardrail}</b> guardrail: {s.reason}</p>}
          </li>
        ))}
      </ol>
    </Stage>
  );
}
