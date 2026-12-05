"use client";
// The incident console. Left: the incident queue and "Simulate an incident". Right: the selected incident, led by the
// four answers (burning, broken, to do, handled) and the one decision that needs the operator, then the stage bar:
// progress and tabs in one, showing one stage's evidence at a time. Polls every 2 s; the incident is kept in ?incident=.

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Power } from "lucide-react";
import { AppHeader } from "@/components/app-header";
import { ConfirmButton } from "@/components/confirm-button";
import { Hint } from "@/components/hint";
import { CardBoundary } from "@/components/incident/card-boundary";
import { ActionPanel, SummaryTiles } from "@/components/incident/action-panel";
import { FOCUS, StageTabs, type TabId } from "@/components/incident/stage-tabs";
import { CandidatesCard } from "@/components/incident/candidates-card";
import { ControlsCard, RemediationCard } from "@/components/incident/controls-card";
import { AgentCard, AttributeCard, DecideCard, HistoryCard, ObserveCard, VerifyCard } from "@/components/incident/cards";
import { PrecedentsCard } from "@/components/incident/precedents-card";
import { ScenarioDialog, SimulateButton } from "@/components/incident/scenario-dialog";
import { Slo72Card } from "@/components/incident/slo72-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { Action, Incident, IncidentRow } from "@/lib/incident";
import { ACTORS, AUTONOMY_LABEL, explainError, NEEDS_HUMAN, REASONING_LABEL, ROLE_LABEL, ROLES, humanize, severityChip, STATUS_LABEL, statusTone } from "@/lib/ui";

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
  const [queueFilter, setQueueFilter] = useState<"open" | "all">("all");
  const [manualTab, setManualTab] = useState<{ key: string; tab: TabId } | null>(null);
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
  const killOn = !!status?.kill_switch;
  const sorted = [...(rows ?? [])].sort((a, b) => Number(a.status === "RESOLVED") - Number(b.status === "RESOLVED") || b.id.localeCompare(a.id));
  const openCount = (rows ?? []).filter((r) => r.status !== "RESOLVED").length;
  const shown = queueFilter === "open" ? sorted.filter((r) => r.status !== "RESOLVED") : sorted;
  // The tab follows the incident's stage until the operator picks another one; a new status resets it.
  const stageKey = inc ? `${inc.id}:${inc.status}` : "";
  const tab: TabId = manualTab?.key === stageKey ? manualTab.tab : inc ? FOCUS[inc.status] ?? "observe" : "observe";
  const pickTab = (t: TabId) => setManualTab({ key: stageKey, tab: t });
  const jump = (id: string) => {
    pickTab(id as TabId);
    setTimeout(() => document.getElementById("stage-tabs")?.scrollIntoView({ behavior: "smooth", block: "start" }), 0);
  };
  const objective = (v: number) => setConfig("objective", v, `Objective set to ${(v * 100).toFixed(2)}%`);

  return (
    <div className="mx-auto w-full max-w-[1440px] px-4 pt-4 pb-16 sm:px-6">
      <AppHeader subtitle="Incident commander for Kolapata Pay"
        status={<><span className={`mr-1.5 inline-block size-2 rounded-full ${offline ? "bg-red-500" : "bg-emerald-500"}`} />{offline ? "Backend unreachable, showing last data" : "Live"}</>}>
        <div className="flex flex-wrap items-end gap-x-4 gap-y-1" role="group" aria-label="Operating mode">
          <Control label="Acting as">
            <select className={SELECT} value={role} onChange={(e) => setRole(e.target.value)}>{ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select>
          </Control>
          <Control label={<>AI may <Hint term="autonomy" /></>}>
            <select className={SELECT} disabled={killOn} value={killOn ? "L0" : status?.autonomy_level ?? "L1"} onChange={(e) => setConfig("autonomy_level", e.target.value, `AI may now: ${AUTONOMY_LABEL[e.target.value]}`)}>
              {Object.entries(AUTONOMY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Control>
          <Control label="AI reasoning">
            <select className={SELECT} value={status?.reasoning_adapter ?? "rules"} onChange={(e) => setConfig("reasoning_adapter", e.target.value, `AI reasoning: ${REASONING_LABEL[e.target.value]}`)}>
              {Object.entries(REASONING_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Control>
          <ConfirmButton variant={killOn ? "destructive" : "outline"} disabled={busy} size="default"
            label={<><Power className="size-3.5" />{killOn ? "Kill switch on" : "Kill switch"}</>}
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
        <div role="alert" className="mb-4 flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800">
          <Power className="size-4 shrink-0" /><span><b className="font-semibold">AI paused.</b> The kill switch is on: the AI only watches and every action needs a human. Turn it off in the top bar.</span>
        </div>
      )}
      {working && (
        <div className="sticky top-2 z-20 lg:top-[4.75rem] mb-4 flex items-center gap-2.5 rounded-lg border border-sky-200 bg-sky-50 px-4 py-2.5 text-sm text-sky-900 shadow-sm">
          <span className="size-3.5 shrink-0 animate-spin rounded-full border-2 border-sky-600 border-t-transparent" />{working}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[300px_minmax(0,1fr)]">
        <aside className="space-y-3 lg:sticky lg:top-[5.75rem] lg:self-start">
          <SimulateButton disabled={busy} onClick={() => setSimOpen(true)} />
          <section aria-label="Incident queue" className="bg-card overflow-hidden rounded-xl border">
            <div className="flex items-center justify-between gap-2 border-b px-4 py-3">
              <h2 className="text-[15px] font-semibold">Incidents</h2>
              <div className="bg-muted flex rounded-md p-0.5 text-xs" role="group" aria-label="Filter incidents">
                {(["open", "all"] as const).map((f) => (
                  <button key={f} onClick={() => setQueueFilter(f)} aria-pressed={queueFilter === f}
                    className={`rounded px-2.5 py-1 font-medium ${queueFilter === f ? "bg-card shadow-sm" : "text-muted-foreground hover:text-foreground"}`}>
                    {f === "open" ? `Open ${openCount}` : `All ${rows?.length ?? 0}`}
                  </button>
                ))}
              </div>
            </div>
            {rows === null && !offline && <div className="space-y-2 p-3"><Skeleton className="h-14" /><Skeleton className="h-14" /></div>}
            {rows !== null && shown.length === 0 && (
              <div className="text-muted-foreground px-4 py-6 text-sm">{rows.length === 0 ? <>No incidents yet. Click <b className="text-foreground font-medium">Simulate an incident</b> to replay one.</> : "No open incidents. Everything is resolved."}</div>
            )}
            <ul className="max-h-[38vh] divide-y overflow-y-auto lg:max-h-[calc(100vh-14rem)]">
              {shown.map((r) => {
                const tone = statusTone(r.status);
                const on = selected === r.id;
                return (
                  <li key={r.id}>
                    <button onClick={() => select(r.id)} aria-current={on ? "true" : undefined}
                      className={`relative w-full px-4 py-3 text-left transition-colors ${on ? "bg-accent" : "hover:bg-muted/60"}`}>
                      {on && <span className="bg-brand absolute inset-y-0 left-0 w-[3px]" aria-hidden />}
                      <div className="flex items-start gap-2">
                        <span className="min-w-0 flex-1 text-sm leading-snug font-medium">{r.title}</span>
                        <SevChip sev={r.severity} small />
                      </div>
                      <div className="mt-1 flex items-center gap-1.5 text-xs">
                        <span className={`inline-block size-2 shrink-0 rounded-full ${tone.dot}`} aria-hidden />
                        <span className={NEEDS_HUMAN.has(r.status) ? "text-foreground font-medium" : "text-muted-foreground"}>{STATUS_LABEL[r.status] ?? r.status}</span>
                        <span className="text-muted-foreground ml-auto">{r.id}</span>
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
          {!inc && selected && !missing && <div className="space-y-3"><Skeleton className="h-36 bg-card" /><Skeleton className="h-28 bg-card" /><Skeleton className="h-64 bg-card" /></div>}
          {!inc && !selected && (
            <EmptyState busy={busy} onStart={() => run("A")} onMore={() => setSimOpen(true)} hasRows={(rows?.length ?? 0) > 0} />
          )}
          {inc && (
            <>
              <section className="bg-card rounded-xl border">
                <div className="space-y-2 px-5 pt-5 pb-4">
                  <div className="text-muted-foreground flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                    <span className="font-mono">{inc.id}</span>
                    <span>Scenario {inc.scenario}</span>
                    {inc.reading !== "corrected" && <span>Reading: as first written</span>}
                    {inc.edits.map((e) => <span key={e} className="rounded border px-1.5">{e}</span>)}
                  </div>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                    <h1 className="text-2xl leading-tight font-semibold">{inc.title}</h1>
                    <span className="flex items-center gap-1"><SevChip sev={inc.severity} /><Hint term="severity" /></span>
                    <span className={`rounded-md border px-2 py-0.5 text-xs font-medium ${statusTone(inc.status).chip}`}>{STATUS_LABEL[inc.status] ?? inc.status}</span>
                  </div>
                  <p className="text-muted-foreground max-w-[80ch] text-[13px] first-letter:uppercase">{humanize(inc.severity_reason)}</p>
                </div>
                <SummaryTiles inc={inc} />
              </section>

              <CardBoundary key={`${inc.id}-panel`} name="Next decision">
                <ActionPanel key={`${inc.id}-${inc.status}`} inc={inc} busy={busy} actingAs={`${ROLE_LABEL[role]} (${ACTORS[role]})`}
                  onDecision={(d, r) => decide(d, r)} onApprove={(a, d, r) => approve(a, d, r)} onExecute={execute} onVerify={verify} onClose={close} onJump={jump} />
              </CardBoundary>

              <section id="stage-tabs" className="bg-card scroll-mt-24 overflow-hidden rounded-xl border">
                <StageTabs status={inc.status} active={tab} onSelect={pickTab} />
                <div id="stage-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="space-y-4 bg-muted/40 p-4 sm:p-5">
                  {tab === "observe" && (
                    <CardBoundary key={`${inc.id}-observe`} name="Observe">
                      {inc.observe.advanced
                        ? <Slo72Card key={`${inc.id}-obs`} inc={{ observe: { objective: inc.observe.objective, advanced: inc.observe.advanced } }} onObjective={objective} />
                        : <ObserveCard key={`${inc.id}-obs`} inc={inc} onObjective={objective} />}
                    </CardBoundary>
                  )}
                  {tab === "attribute" && (
                    <>
                      <CardBoundary key={`${inc.id}-AttributeCard`} name="Attribute"><AttributeCard inc={inc} busy={busy} onDecision={decide} /></CardBoundary>
                      <CardBoundary key={`${inc.id}-CandidatesCard`} name="Candidates"><CandidatesCard inc={inc} /></CardBoundary>
                      <CardBoundary key={`${inc.id}-PrecedentsCard`} name="Similar past incidents">
                        <PrecedentsCard inc={inc} busy={busy} onAccept={(reading, rationale) => decide("correct", rationale, { intent_reading: reading })} />
                      </CardBoundary>
                    </>
                  )}
                  {tab === "decide" && (
                    <>
                      <CardBoundary key={`${inc.id}-DecideCard`} name="Decide"><DecideCard inc={inc} busy={busy} onApprove={approve} onExecute={execute} /></CardBoundary>
                      <CardBoundary key={`${inc.id}-RemediationCard`} name="Remediation"><RemediationCard inc={inc} /></CardBoundary>
                    </>
                  )}
                  {tab === "verify" && <CardBoundary key={`${inc.id}-VerifyCard`} name="Verify"><VerifyCard inc={inc} busy={busy} onVerify={verify} onClose={close} /></CardBoundary>}
                  {tab === "activity" && (
                    <>
                      <CardBoundary key={`${inc.id}-AgentCard`} name="Agent"><AgentCard inc={inc} /></CardBoundary>
                      <CardBoundary key={`${inc.id}-HistoryCard`} name="History"><HistoryCard inc={inc} /></CardBoundary>
                    </>
                  )}
                  {tab === "controls" && <CardBoundary key={`${inc.id}-ControlsCard`} name="Human controls"><ControlsCard key={`${inc.id}-controls`} inc={inc} onCommand={command} /></CardBoundary>}
                </div>
              </section>
            </>
          )}
        </main>
      </div>

      <ScenarioDialog open={simOpen} onOpenChange={setSimOpen} busy={busy} run={run} scenarios={scenarios} part2={part2}
        reading={reading} setReading={setReading} commitMessage={commitMessage} setCommitMessage={setCommitMessage} logMessage={logMessage} setLogMessage={setLogMessage} />
    </div>
  );
}

const SELECT = "h-8 cursor-pointer rounded-md border border-input bg-secondary px-2 text-[13px] font-medium transition-colors hover:border-brand/50 hover:bg-accent focus-visible:border-brand focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-60";

function SevChip({ sev, small }: { sev: string; small?: boolean }) {
  return <span className={`shrink-0 rounded-md border font-semibold ${small ? "px-1.5 py-px text-[12px]" : "px-2 py-0.5 text-xs"} ${severityChip(sev)}`}>{sev}</span>;
}

function EmptyState({ busy, onStart, onMore, hasRows }: { busy: boolean; onStart: () => void; onMore: () => void; hasRows: boolean }) {
  const steps = [
    ["Observe", "Are users really failing, and how fast is the error budget burning?"],
    ["Attribute", "Which object, field and change broke it, with the evidence and the causes ruled out."],
    ["Decide", "The least invasive safe fix. Every safety check runs; risky steps wait for you."],
    ["Verify", "Cause removed and symptom resolved, checked separately. Only a human closes."],
  ];
  return (
    <section className="bg-card space-y-6 rounded-xl border p-6 sm:p-8">
      <div className="max-w-[60ch] space-y-1.5">
        <h1 className="text-2xl font-semibold">No incident selected</h1>
        <p className="text-muted-foreground">{hasRows ? "Pick an incident from the queue, or replay a recorded failure." : "Replay a recorded failure and watch the platform work through it. The AI investigates; you decide."}</p>
      </div>
      <ol className="bg-border grid gap-px overflow-hidden rounded-lg border sm:grid-cols-2 xl:grid-cols-4">
        {steps.map(([t, d], i) => (
          <li key={t} className="bg-card p-4">
            <div className="text-muted-foreground text-xs">Step {i + 1}</div>
            <div className="text-[15px] font-semibold">{t}</div>
            <div className="text-muted-foreground mt-1 text-[13px]">{d}</div>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2">
        <Button size="lg" className="h-10 px-4" disabled={busy} onClick={onStart}>Start scenario A: connection pool collapsed</Button>
        <Button size="lg" variant="outline" className="h-10 px-4" disabled={busy} onClick={onMore}>Choose another scenario</Button>
      </div>
    </section>
  );
}

function Control({ label, children }: { label: React.ReactNode; children: React.ReactNode }) {
  return <label className="flex flex-col gap-0.5 text-[12px] leading-tight"><span className="text-muted-foreground flex items-center gap-1">{label}</span>{children}</label>;
}
