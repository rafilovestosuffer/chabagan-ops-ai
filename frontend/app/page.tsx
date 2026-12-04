"use client";
// The incident console. Left: the incident queue and "Simulate an incident". Right: the selected incident, led by the
// four answers (burning, broken, to do, handled) and the one decision that needs the operator, then the stage cards
// as evidence. Polls every 2 s, so either API instance can serve it. The selected incident is kept in ?incident=.

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Power } from "lucide-react";
import { AppHeader } from "@/components/app-header";
import { ConfirmButton } from "@/components/confirm-button";
import { Hint } from "@/components/hint";
import { CardBoundary } from "@/components/incident/card-boundary";
import { ActionPanel, SummaryTiles } from "@/components/incident/action-panel";
import { CandidatesCard } from "@/components/incident/candidates-card";
import { ControlsCard, RemediationCard } from "@/components/incident/controls-card";
import { AgentCard, AttributeCard, DecideCard, HistoryCard, ObserveCard, VerifyCard } from "@/components/incident/cards";
import { ScenarioDialog, SimulateButton } from "@/components/incident/scenario-dialog";
import { Slo72Card } from "@/components/incident/slo72-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { Action, Incident, IncidentRow } from "@/lib/incident";
import { ACTORS, AUTONOMY_LABEL, explainError, NEEDS_HUMAN, REASONING_LABEL, ROLE_LABEL, ROLES, severityChip, STATUS_LABEL, statusTone } from "@/lib/ui";

type Status = { instance: string; state_store: boolean; autonomy_level: string; kill_switch: boolean; reasoning_adapter: string; llm_key_configured: boolean; incidents_open: number };

function initialIncident(): string | null {
  if (typeof window === "undefined") return null;
  return new URLSearchParams(window.location.search).get("incident");
}

export default function Home() {
  // "Acting as" starts from the signed-in demo account; picking another role in the header overrides it for this tab.
  const session = useSession();
  const [pickedRole, setRole] = useState<string | null>(null);
  const role = pickedRole ?? session?.role ?? "sre";
  const [status, setStatus] = useState<Status | null>(null);
  const [rows, setRows] = useState<IncidentRow[] | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [inc, setInc] = useState<Incident | null>(null);
  const [missing, setMissing] = useState(false);
  const [scenarios, setScenarios] = useState<{ id: string; title: string }[]>([]);
  const [part2, setPart2] = useState<{ id: string; title: string; variant: boolean }[]>([]);
  const [reading, setReading] = useState("corrected");
  const [commitMessage, setCommitMessage] = useState("");
  const [logMessage, setLogMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [working, setWorking] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const [simOpen, setSimOpen] = useState(false);
  const who = { actor: ACTORS[role], role };

  const select = useCallback((id: string | null) => {
    setSelected(id); setMissing(false);
    if (id === null) setInc(null);
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("incident", id); else url.searchParams.delete("incident");
    window.history.replaceState(null, "", url);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [s, list] = await Promise.all([api<Status>("/status"), api<{ incidents: IncidentRow[] }>("/incidents")]);
      setStatus(s); setRows(list.incidents); setOffline(false);
      if (selected) {
        if (list.incidents.some((r) => r.id === selected)) setInc(await api<Incident>(`/incidents/${selected}`));
        else { setInc(null); setMissing(true); }
      }
    } catch {
      setOffline(true);
    }
  }, [selected]);

  useEffect(() => {
    api<{ scenarios: { id: string; title: string }[]; part2: { id: string; title: string; variant: boolean }[] }>("/scenarios")
      .then((d) => { setScenarios(d.scenarios); setPart2(d.part2 ?? []); })
      .catch(() => setOffline(true));
    // The URL is read after mount (not during render) so the server HTML and the first client render match.
    const fromUrl = setTimeout(() => setSelected(initialIncident()), 0);
    return () => clearTimeout(fromUrl);
  }, []);
  useEffect(() => {
    const first = setTimeout(refresh, 0);
    const t = setInterval(refresh, 2000);
    return () => { clearTimeout(first); clearInterval(t); };
  }, [refresh]);

  async function act(fn: () => Promise<unknown>, ok?: string, doing?: string) {
    setBusy(true); setWorking(doing ?? "Working…");
    try {
      const r = await fn();
      if (ok) toast.success(ok);
      await refresh();
      return r;
    } catch (e) {
      const { text, code } = explainError(e);
      toast.error(text, { description: code, duration: 9000 });
    } finally {
      setBusy(false); setWorking(null);
    }
  }

  const run = (id: string) => act(async () => {
    const r = await api<Incident>(`/scenarios/${id}/run`, { body: { reading, commit_message: commitMessage || null, log_message: logMessage || null, actor: who.actor } });
    select(r.id); setInc(r);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, `Scenario ${id} replayed`, `Starting scenario ${id}: measuring the errors and finding the cause${status?.reasoning_adapter === "llm" ? ", then asking the Gemini model (usually 10–25 s)" : ""}…`);
  const setConfig = (key: string, value: unknown, ok?: string) => act(() => api("/config", { body: { ...who, key, value } }), ok ?? `${key} set to ${value}`);
  const decide = (d: string, rationale: string, correction?: Record<string, string>) =>
    act(() => api(`/incidents/${inc!.id}/attribution`, { body: { ...who, decision: d, rationale, correction: correction ?? null } }),
      d === "confirm" ? "Cause confirmed" : d === "decline" ? "Cause declined" : "Correction recorded");
  const approve = (a: Action, decision: string, rationale: string, editedSet?: Record<string, string>) =>
    act(() => api(`/incidents/${inc!.id}/approvals`, {
      body: { ...who, action_id: a.id, decision, rationale, edited_args: editedSet ? { set: editedSet } : null },
    }), `${decision === "approve" ? "Approved" : "Rejected"}${editedSet ? " with the edited values" : ""}`);
  const execute = (a: Action, key: string, twice: boolean) => act(async () => {
    const body = { ...who, action_id: a.id, idempotency_key: key };
    const r1 = await api<{ replayed: boolean }>(`/incidents/${inc!.id}/actions`, { body });
    if (twice) {
      const r2 = await api<{ replayed: boolean }>(`/incidents/${inc!.id}/actions`, { body });
      toast.success("Sent twice with one key: applied once, replay recorded", { description: `first replayed=${r1.replayed}, second replayed=${r2.replayed}` });
    }
  }, twice ? undefined : "Fix executed. Next: run the verification.", "Applying the fix…");
  const verify = () => act(() => api(`/incidents/${inc!.id}/verification`, { body: who }), "Verification recorded");
  const close = (note: string) => act(() => api(`/incidents/${inc!.id}/closure`, { body: { ...who, note } }), "Incident closed");
  const command = (path: string, body: Record<string, unknown>, ok: string) =>
    act(() => api(`/incidents/${inc!.id}/${path}`, { body: { ...who, ...body } }), ok);
  const jump = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });

  const killOn = !!status?.kill_switch;
  const focus = inc ? FOCUS[inc.status] : undefined;
  const sorted = [...(rows ?? [])].sort((a, b) => Number(a.status === "RESOLVED") - Number(b.status === "RESOLVED") || b.id.localeCompare(a.id));
  const openCount = (rows ?? []).filter((r) => r.status !== "RESOLVED").length;
  const section = (id: string, children: React.ReactNode) => (
    <div id={id} className={`scroll-mt-16 rounded-xl ${focus === id ? "ring-2 ring-amber-400 ring-offset-2" : ""}`}>{children}</div>
  );

  return (
    <div className="mx-auto w-full max-w-[1400px] p-4">
      <AppHeader subtitle="Incident commander for Kolapata Pay: the AI investigates, a human decides"
        status={<><span className={`mr-1 inline-block h-2 w-2 rounded-full ${offline ? "bg-red-500" : "bg-emerald-500"}`} />{offline ? "Backend unreachable: showing last data" : "Live"}</>}>
        <div className="flex flex-wrap items-end gap-3 rounded-lg border px-3 py-1.5" role="group" aria-label="Operating mode">
          <Control label="Acting as">
            <select className="mt-0.5 cursor-pointer rounded-md border border-input bg-secondary px-1.5 py-1 text-sm transition-colors hover:border-brand/50 hover:bg-accent focus-visible:border-brand focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50" value={role} onChange={(e) => setRole(e.target.value)}>{ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select>
          </Control>
          <Control label={<>AI may <Hint term="autonomy" /></>}>
            <select className="mt-0.5 cursor-pointer rounded-md border border-input bg-secondary px-1.5 py-1 text-sm transition-colors hover:border-brand/50 hover:bg-accent focus-visible:border-brand focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50" disabled={killOn} value={killOn ? "L0" : status?.autonomy_level ?? "L1"} onChange={(e) => setConfig("autonomy_level", e.target.value, `AI may now: ${AUTONOMY_LABEL[e.target.value]}`)}>
              {Object.entries(AUTONOMY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Control>
          <Control label="AI reasoning">
            <select className="mt-0.5 cursor-pointer rounded-md border border-input bg-secondary px-1.5 py-1 text-sm transition-colors hover:border-brand/50 hover:bg-accent focus-visible:border-brand focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50" value={status?.reasoning_adapter ?? "rules"} onChange={(e) => setConfig("reasoning_adapter", e.target.value, `AI reasoning: ${REASONING_LABEL[e.target.value]}`)}>
              {Object.entries(REASONING_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Control>
          <ConfirmButton variant={killOn ? "destructive" : "outline"} disabled={busy}
            label={<><Power className="size-3.5" />{killOn ? "Kill switch ON" : "Kill switch"}</>}
            title={killOn ? "Turn the kill switch off?" : "Stop the AI now?"}
            description={killOn
              ? <>The AI goes back to the autonomy level set under &quot;AI may&quot;. Nothing runs without the usual safety checks.</>
              : <>Every incident drops to L0: the AI only watches. Queued automatic actions are not applied; they escalate to a human instead.</>}
            confirmLabel={killOn ? "Turn off" : "Stop the AI"}
            onConfirm={() => setConfig("kill_switch", !killOn, killOn ? "Kill switch off" : "Kill switch on: the AI only watches")} />
        </div>
        {status && !status.llm_key_configured && status.reasoning_adapter === "llm" && <span className="text-xs text-amber-700">No AI key: AI unavailable</span>}
      </AppHeader>

      {killOn && (
        <div role="alert" className="mb-3 flex items-center gap-2 rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800">
          <Power className="size-4" /><b>AI paused.</b> The kill switch is on: the AI only watches and every action needs a human. Turn it off in the header.
        </div>
      )}
      {working && (
        <div className="sticky top-2 z-40 mb-3 flex items-center gap-2 rounded-lg border border-sky-200 bg-sky-50 p-2 text-sm shadow-sm">
          <span className="h-3 w-3 animate-spin rounded-full border-2 border-sky-600 border-t-transparent" />{working}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <aside className="space-y-3 lg:sticky lg:top-4 lg:self-start">
          <SimulateButton disabled={busy} onClick={() => setSimOpen(true)} />
          <section aria-label="Incident queue" className="rounded-xl border p-3">
            <div className="mb-2 flex items-baseline justify-between">
              <h2 className="font-medium">Incidents</h2>
              {rows && <span className="text-muted-foreground text-xs">{openCount} open · {rows.length} total</span>}
            </div>
            {rows === null && !offline && <div className="space-y-1"><Skeleton className="h-12" /><Skeleton className="h-12" /></div>}
            {rows?.length === 0 && <div className="text-muted-foreground text-xs">No incidents yet. Click <b>Simulate an incident</b> to replay one.</div>}
            <ul className="max-h-[40vh] space-y-1 overflow-y-auto lg:max-h-[calc(100vh-12rem)]">
              {sorted.map((r) => {
                const tone = statusTone(r.status);
                return (
                  <li key={r.id}>
                    <button onClick={() => select(r.id)} aria-current={selected === r.id ? "true" : undefined}
                      className={`w-full rounded-lg border px-2.5 py-2 text-left transition-all duration-200 hover:translate-x-0.5 hover:border-brand/40 hover:bg-slate-50 hover:shadow-[-3px_0_0_rgb(16_185_129/0.7)] ${selected === r.id ? "border-brand/60 bg-slate-50 shadow-[0_0_0_1px_rgb(16_185_129/0.25)]" : ""}`}>
                      <div className="flex items-start gap-2">
                        <span className="min-w-0 flex-1 text-sm font-medium leading-snug">{r.title}</span>
                        <span className={`shrink-0 rounded border px-1.5 py-0.5 text-[12px] font-semibold ${severityChip(r.severity)}`}>{r.severity}</span>
                      </div>
                      <div className="mt-0.5 flex items-center gap-1.5 text-xs">
                        <span className={`inline-block h-2 w-2 rounded-full ${tone.dot}`} aria-hidden />
                        <span className={NEEDS_HUMAN.has(r.status) ? "font-medium" : "text-muted-foreground"}>{STATUS_LABEL[r.status] ?? r.status}</span>
                        <span className="text-muted-foreground ml-auto">{r.id} · {r.scenario}</span>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        </aside>

        <main className={`min-w-0 space-y-4 ${selected ? "order-first lg:order-none" : ""}`}>
          {!inc && missing && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm">Incident {selected} is not in this database (it may have been reset). Pick one from the queue or simulate a new one.</div>
          )}
          {!inc && selected && !missing && <div className="space-y-3"><Skeleton className="h-28" /><Skeleton className="h-40" /></div>}
          {!inc && !selected && (
            <EmptyState busy={busy} onStart={() => run("A")} onMore={() => setSimOpen(true)} hasRows={(rows?.length ?? 0) > 0} />
          )}
          {inc && (
            <>
              <section className="space-y-3 rounded-xl border p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-xl font-semibold">{inc.title}</h2>
                  <span className={`rounded border px-1.5 py-0.5 text-xs font-semibold ${severityChip(inc.severity)}`} title={inc.severity_reason}>{inc.severity}</span><Hint term="severity" />
                  <span className={`rounded border px-1.5 py-0.5 text-xs font-medium ${statusTone(inc.status).chip}`}>{STATUS_LABEL[inc.status] ?? inc.status}</span>
                  {inc.edits.map((e) => <span key={e} className="rounded border bg-slate-50 px-1.5 py-0.5 text-xs">{e}</span>)}
                  <span className="text-muted-foreground ml-auto text-xs">{inc.id} · scenario {inc.scenario}</span>
                </div>
                <Progress status={inc.status} onJump={jump} />
                <SummaryTiles inc={inc} />
              </section>
              <CardBoundary key={`${inc.id}-panel`} name="Next decision">
                <ActionPanel key={`${inc.id}-${inc.status}`} inc={inc} busy={busy} actingAs={`${ROLE_LABEL[role]} (${ACTORS[role]})`}
                  onDecision={(d, r) => decide(d, r)} onApprove={(a, d, r) => approve(a, d, r)} onExecute={execute} onVerify={verify} onClose={close} onJump={jump} />
              </CardBoundary>
              {section("observe", (
                <CardBoundary key={`${inc.id}-observe`} name="Observe">
                  {inc.observe.advanced ? (
                    <Slo72Card key={`${inc.id}-obs`} inc={{ observe: { objective: inc.observe.objective, advanced: inc.observe.advanced } }} onObjective={(v) => setConfig("objective", v, `Objective set to ${(v * 100).toFixed(2)}%`)} />
                  ) : (
                    <ObserveCard key={`${inc.id}-obs`} inc={inc} onObjective={(v) => setConfig("objective", v, `Objective set to ${(v * 100).toFixed(2)}%`)} />
                  )}
                </CardBoundary>
              ))}
              {section("attribute", <CardBoundary key={`${inc.id}-AttributeCard`} name="Attribute"><AttributeCard inc={inc} busy={busy} onDecision={decide} /></CardBoundary>)}
              <CardBoundary key={`${inc.id}-CandidatesCard`} name="Candidates"><CandidatesCard inc={inc} /></CardBoundary>
              {section("decide", <CardBoundary key={`${inc.id}-DecideCard`} name="Decide"><DecideCard inc={inc} busy={busy} onApprove={approve} onExecute={execute} /></CardBoundary>)}
              <CardBoundary key={`${inc.id}-RemediationCard`} name="Remediation"><RemediationCard inc={inc} /></CardBoundary>
              {section("verify", <CardBoundary key={`${inc.id}-VerifyCard`} name="Verify"><VerifyCard inc={inc} busy={busy} onVerify={verify} onClose={close} /></CardBoundary>)}
              {section("controls", <CardBoundary key={`${inc.id}-ControlsCard`} name="Human controls"><ControlsCard key={`${inc.id}-controls`} inc={inc} onCommand={command} /></CardBoundary>)}
              <CardBoundary key={`${inc.id}-AgentCard`} name="Agent"><AgentCard inc={inc} /></CardBoundary>
              <CardBoundary key={`${inc.id}-HistoryCard`} name="History"><HistoryCard inc={inc} /></CardBoundary>
            </>
          )}
        </main>
      </div>

      <ScenarioDialog open={simOpen} onOpenChange={setSimOpen} busy={busy} run={run} scenarios={scenarios} part2={part2}
        reading={reading} setReading={setReading} commitMessage={commitMessage} setCommitMessage={setCommitMessage} logMessage={logMessage} setLogMessage={setLogMessage} />
    </div>
  );
}

/** Which stage card holds the control for the decision panel's current question (highlighted with a ring). */
const FOCUS: Record<string, string> = { NEEDS_REVIEW: "attribute", ATTRIBUTED: "attribute", AWAITING_APPROVAL: "decide", PLANNING: "decide", ESCALATED: "decide", VERIFYING: "verify" };
const STEPS = [
  { label: "Observe", id: "observe" }, { label: "Attribute", id: "attribute" }, { label: "Decide", id: "decide" },
  { label: "Verify", id: "verify" }, { label: "Closed", id: "verify" },
];
const STEP_OF: Record<string, number> = {
  DETECTED: 1, ATTRIBUTING: 1, ATTRIBUTED: 1, NEEDS_REVIEW: 1, PLANNING: 2, AWAITING_APPROVAL: 2, ESCALATED: 2, EXECUTING: 3, VERIFYING: 3, RESOLVED: 4,
};

function Progress({ status, onJump }: { status: string; onJump: (id: string) => void }) {
  const at = STEP_OF[status] ?? 0;
  const stuck = status === "ESCALATED";
  const done = status === "RESOLVED";
  return (
    <ol className="flex items-start gap-1 text-xs" aria-label="Incident progress">
      {STEPS.map((s, i) => {
        const current = i === at && !done;
        return (
          <li key={s.label} className="flex flex-1">
            <button onClick={() => onJump(s.id)} className="flex w-full flex-col gap-1 rounded text-left focus-visible:outline-2" aria-current={current ? "step" : undefined}>
              <span className={`h-1.5 w-full rounded-full ${i < at || done ? "bg-brand" : current ? (stuck ? "bg-red-500" : "bg-amber-500") : "bg-slate-200"}`} />
              <span className={current ? "font-semibold" : "text-muted-foreground"}>
                {s.label}{current && <span className={stuck ? "text-red-700" : "text-amber-700"}> · {stuck ? "with a human" : NEEDS_HUMAN.has(status) ? "needs you" : "running"}</span>}
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

function EmptyState({ busy, onStart, onMore, hasRows }: { busy: boolean; onStart: () => void; onMore: () => void; hasRows: boolean }) {
  const steps = [
    ["Observe", "Are users really failing, and how fast is the error budget burning?"],
    ["Attribute", "Which object, field and change broke it, with evidence and ruled-out causes."],
    ["Decide", "The least invasive safe fix, checked by every safety check. Risky steps wait for you."],
    ["Verify", "Cause removed and symptom resolved, checked separately. Only a human closes."],
  ];
  return (
    <section className="space-y-5 rounded-xl border p-6">
      <div>
        <h2 className="text-xl font-semibold">No incident selected</h2>
        <p className="text-muted-foreground text-sm">{hasRows ? "Pick an incident from the queue, or replay a recorded failure." : "Replay a recorded failure to see the platform work through it."}</p>
      </div>
      <ol className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {steps.map(([t, d]) => (
          <li key={t} className="rounded-lg border bg-slate-50 p-3">
            <div className="text-sm font-semibold">{t}</div>
            <div className="text-muted-foreground text-xs">{d}</div>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2">
        <Button size="lg" disabled={busy} onClick={onStart}>Start scenario A: connection pool collapsed</Button>
        <Button size="lg" variant="outline" disabled={busy} onClick={onMore}>Choose another scenario</Button>
      </div>
    </section>
  );
}

function Control({ label, children }: { label: React.ReactNode; children: React.ReactNode }) {
  return <label className="flex flex-col text-[12px] leading-tight"><span className="text-muted-foreground">{label}</span>{children}</label>;
}
