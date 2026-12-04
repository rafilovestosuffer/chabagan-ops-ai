"use client";
// The incident console: header controls (role, autonomy, kill switch, reasoning adapter), Scenario Lab on the left,
// and the selected incident's four answers and stage cards. Polls every 2 s, so either API instance can serve it.

import Link from "next/link";
import { CardBoundary } from "@/components/incident/card-boundary";
import { useCallback, useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { CandidatesCard } from "@/components/incident/candidates-card";
import { ControlsCard, RemediationCard } from "@/components/incident/controls-card";
import { AgentCard, AttributeCard, DecideCard, HistoryCard, ObserveCard, VerifyCard } from "@/components/incident/cards";
import { Slo72Card } from "@/components/incident/slo72-card";
import { api, ApiError, pct } from "@/lib/api";
import type { Action, Incident, IncidentRow } from "@/lib/incident";

type Status = { instance: string; state_store: boolean; autonomy_level: string; kill_switch: boolean; reasoning_adapter: string; llm_key_configured: boolean; incidents_open: number };
const ROLES = ["sre", "platform", "service_owner", "manager"];
const ACTORS: Record<string, string> = { sre: "nusrat.sre", platform: "arif.platform", service_owner: "mitu.ledger-owner", manager: "kamal.manager" };

export default function Home() {
  const [role, setRole] = useState("sre");
  const [status, setStatus] = useState<Status | null>(null);
  const [rows, setRows] = useState<IncidentRow[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [inc, setInc] = useState<Incident | null>(null);
  const [scenarios, setScenarios] = useState<{ id: string; title: string }[]>([]);
  const [part2, setPart2] = useState<{ id: string; title: string; variant: boolean }[]>([]);
  const [reading, setReading] = useState("corrected");
  const [commitMessage, setCommitMessage] = useState("");
  const [logMessage, setLogMessage] = useState("");
  const [message, setMessage] = useState<{ kind: "error" | "ok"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [working, setWorking] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);
  const who = { actor: ACTORS[role], role };

  const refresh = useCallback(async () => {
    try {
      const [s, list] = await Promise.all([api<Status>("/status"), api<{ incidents: IncidentRow[] }>("/incidents")]);
      setStatus(s); setRows(list.incidents); setOffline(false);
      if (selected) setInc(await api<Incident>(`/incidents/${selected}`));
    } catch {
      setOffline(true);
    }
  }, [selected]);

  useEffect(() => {
    api<{ scenarios: { id: string; title: string }[]; part2: { id: string; title: string; variant: boolean }[] }>("/scenarios")
      .then((d) => { setScenarios(d.scenarios); setPart2(d.part2 ?? []); })
      .catch(() => setOffline(true));
  }, []);
  useEffect(() => {
    const first = setTimeout(refresh, 0);
    const t = setInterval(refresh, 2000);
    return () => { clearTimeout(first); clearInterval(t); };
  }, [refresh]);

  async function act(fn: () => Promise<unknown>, ok?: string, doing?: string) {
    setBusy(true); setMessage(null); setWorking(doing ?? "Working…");
    try {
      const r = await fn();
      if (ok) setMessage({ kind: "ok", text: ok });
      await refresh();
      return r;
    } catch (e) {
      if (e instanceof ApiError) setMessage({ kind: "error", text: `${e.status} ${e.code}: ${e.message}. ${e.detail}` });
      else setMessage({ kind: "error", text: String(e) });
    } finally {
      setBusy(false); setWorking(null);
    }
  }

  const run = (id: string) => act(async () => {
    const r = await api<Incident>(`/scenarios/${id}/run`, { body: { reading, commit_message: commitMessage || null, log_message: logMessage || null, actor: who.actor } });
    setSelected(r.id); setInc(r);
  }, `Scenario ${id} replayed`, `Starting scenario ${id}: measuring the errors and finding the cause${status?.reasoning_adapter === "llm" ? ", then asking the Gemini model (usually 10–25 s)" : ""}…`);
  const setConfig = (key: string, value: unknown) => act(() => api("/config", { body: { ...who, key, value } }), `${key} set to ${value}`);
  const decide = (d: string, rationale: string, correction?: Record<string, string>) =>
    act(() => api(`/incidents/${inc!.id}/attribution`, { body: { ...who, decision: d, rationale, correction: correction ?? null } }), `Attribution ${d} recorded`);
  const approve = (a: Action, decision: string, rationale: string, editedSet?: Record<string, string>) =>
    act(() => api(`/incidents/${inc!.id}/approvals`, {
      body: { ...who, action_id: a.id, decision, rationale, edited_args: editedSet ? { set: editedSet } : null },
    }), `${a.id} ${decision} recorded${editedSet ? " with the edited values" : ""}`);
  const execute = (a: Action, key: string, twice: boolean) => act(async () => {
    const body = { ...who, action_id: a.id, idempotency_key: key };
    const r1 = await api<{ replayed: boolean }>(`/incidents/${inc!.id}/actions`, { body });
    if (twice) {
      const r2 = await api<{ replayed: boolean }>(`/incidents/${inc!.id}/actions`, { body });
      setMessage({ kind: "ok", text: `first submission replayed=${r1.replayed}, second replayed=${r2.replayed}: one effect, two records` });
    }
  }, twice ? undefined : `${a.id} executed`);
  const verify = () => act(() => api(`/incidents/${inc!.id}/verification`, { body: who }), "Verification recorded");
  const close = (note: string) => act(() => api(`/incidents/${inc!.id}/closure`, { body: { ...who, note } }), "Incident closed");
  const command = (path: string, body: Record<string, unknown>, ok: string) =>
    act(() => api(`/incidents/${inc!.id}/${path}`, { body: { ...who, ...body } }), ok);

  const f = inc?.attribution.finding;
  const primary = inc?.plan?.actions[0];
  const customInputs = Boolean(commitMessage || logMessage) || reading !== "corrected";

  return (
    <div className="mx-auto w-full max-w-[1400px] p-4">
      <header className="mb-4 flex flex-wrap items-center gap-4 border-b pb-3">
        <div className="mr-auto">
          <h1 className="text-lg font-semibold">CHA-BAGAN OPS AI</h1>
          <div className="text-muted-foreground text-xs">Incident commander for Kolapata Pay: the AI investigates, a human decides</div>
        </div>
        <nav className="flex items-center gap-1 text-sm">
          <span className="bg-secondary rounded-md px-2.5 py-1 font-medium" aria-current="page">Incidents</span>
          <Link href="/observability" className="text-muted-foreground hover:text-foreground rounded-md px-2.5 py-1">Observability</Link>
          <Link href="/proof" className="text-muted-foreground hover:text-foreground rounded-md px-2.5 py-1">Proof</Link>
        </nav>
        <div className="flex flex-wrap items-center gap-3 rounded-lg border px-3 py-1.5">
          <Control label="Acting as">
            <select className="bg-transparent text-sm" value={role} onChange={(e) => setRole(e.target.value)}>{ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select>
          </Control>
          <Control label="AI may">
            <select className="bg-transparent text-sm" value={status?.kill_switch ? "L0" : status?.autonomy_level ?? "L1"} onChange={(e) => setConfig("autonomy_level", e.target.value)}>
              {Object.entries(AUTONOMY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Control>
          <Control label="AI reasoning">
            <select className="bg-transparent text-sm" value={status?.reasoning_adapter ?? "rules"} onChange={(e) => setConfig("reasoning_adapter", e.target.value)}>
              {Object.entries(REASONING_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </Control>
          <Button size="sm" variant={status?.kill_switch ? "destructive" : "outline"} onClick={() => setConfig("kill_switch", !status?.kill_switch)}>
            {status?.kill_switch ? "Kill switch ON: AI only watches" : "Kill switch"}
          </Button>
        </div>
        <div className="text-xs" title={`served by ${status?.instance ?? "…"}`}>
          <span className={`mr-1 inline-block h-2 w-2 rounded-full ${offline ? "bg-red-500" : "bg-emerald-500"}`} />
          {offline ? "Backend unreachable: showing last data" : "Live"}
          {status && !status.llm_key_configured && status.reasoning_adapter === "llm" && <span className="ml-2 text-amber-700">no AI key: AI unavailable</span>}
        </div>
      </header>

      {working && <div className="mb-3 flex items-center gap-2 rounded border border-sky-200 bg-sky-50 p-2 text-sm"><span className="h-3 w-3 animate-spin rounded-full border-2 border-sky-600 border-t-transparent" />{working}</div>}
      {message && <div className={`mb-3 rounded border p-2 text-sm ${message.kind === "error" ? "border-red-300 bg-red-50 text-red-800" : "border-emerald-300 bg-emerald-50"}`}>{message.text}</div>}

      <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
        <aside className="space-y-4">
          <div className="space-y-2 rounded-xl border p-3">
            <div className="font-medium">Start an incident</div>
            <div className="text-muted-foreground text-xs">Each button replays one recorded failure.</div>
            <div className="space-y-1">
              {scenarios.length === 0 && <Skeleton className="h-8" />}
              {scenarios.map((s) => (
                <Button key={s.id} size="sm" variant="outline" disabled={busy} className="h-auto w-full justify-start whitespace-normal py-1.5 text-left text-xs" onClick={() => run(s.id)}>
                  <b className="mr-1">{s.id}</b> {s.title}
                </Button>
              ))}
            </div>
            {part2.length > 0 && (
              <div className="space-y-1 border-t pt-2">
                <div className="text-muted-foreground text-xs">Part II: 72 hours of counters, four change sources</div>
                {part2.filter((s) => !s.variant).map((s) => (
                  <Button key={s.id} size="sm" variant="outline" disabled={busy} className="h-auto w-full justify-start whitespace-normal py-1.5 text-left text-xs" onClick={() => run(s.id)}>
                    <b className="mr-1">{s.id}</b> {s.title}
                  </Button>
                ))}
                <details>
                  <summary className="text-muted-foreground cursor-pointer text-xs">Variants ({part2.filter((s) => s.variant).length})</summary>
                  <div className="mt-1 space-y-1">
                    {part2.filter((s) => s.variant).map((s) => (
                      <Button key={s.id} size="sm" variant="outline" disabled={busy} className="h-auto w-full justify-start whitespace-normal py-1 text-left text-xs" onClick={() => run(s.id)}>
                        {s.title}
                      </Button>
                    ))}
                  </div>
                </details>
              </div>
            )}
            <details className="rounded-md border" open={customInputs}>
              <summary className="text-muted-foreground cursor-pointer px-2 py-1.5 text-xs">Test inputs (optional){customInputs && <span className="ml-1 text-amber-700">· active</span>}</summary>
              <div className="space-y-2 border-t p-2">
                <label className="block text-xs">data reading{" "}
                  <select className="rounded border px-1" value={reading} onChange={(e) => setReading(e.target.value)}>
                    <option value="corrected">corrected (Part II errata)</option><option value="part1">part1 (as written)</option>
                  </select>
                </label>
                <Input className="h-8 text-xs" placeholder="replace the commit message" value={commitMessage} onChange={(e) => setCommitMessage(e.target.value)} />
                <Input className="h-8 text-xs" placeholder="replace the proxy log text" value={logMessage} onChange={(e) => setLogMessage(e.target.value)} />
              </div>
            </details>
          </div>
          <div className="rounded-xl border p-3">
            <div className="mb-2 font-medium">Incidents</div>
            {rows.length === 0 && <div className="text-muted-foreground text-xs">No incidents yet. Start one above.</div>}
            <div className="space-y-1">
              {rows.map((r) => (
                <button key={r.id} onClick={() => setSelected(r.id)} className={`w-full rounded-md border px-2 py-1.5 text-left text-xs hover:bg-slate-50 ${selected === r.id ? "border-slate-900 bg-slate-50" : ""}`}>
                  <div className="flex items-center gap-1"><b>{r.id}</b> · scenario {r.scenario}<span className="ml-auto">{r.severity}</span></div>
                  <div className="flex items-center gap-1"><span className={`inline-block h-2 w-2 rounded-full ${STATUS_DOT[r.status] ?? "bg-slate-400"}`} />{STATUS_LABEL[r.status] ?? r.status}</div>
                </button>
              ))}
            </div>
          </div>
        </aside>

        <main className="space-y-4">
          {!inc && (
            <div className="text-muted-foreground rounded-xl border p-6 text-sm">
              Click a button under <b>Start an incident</b>. The platform measures whether users are hurt, finds what is broken, and checks whether it is safe to fix.
            </div>
          )}
          {inc && (
            <>
              <div className="space-y-3 rounded-xl border p-4">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-semibold">{inc.id} · {inc.title}</h2>
                  <Badge variant="outline">{inc.severity}</Badge>
                  <Badge variant={inc.status === "ESCALATED" ? "destructive" : "secondary"}>{STATUS_LABEL[inc.status] ?? inc.status}</Badge>
                  {inc.edits.map((e) => <Badge key={e} variant="secondary">{e}</Badge>)}
                </div>
                <Progress status={inc.status} />
                <div className="rounded-md bg-slate-50 p-3 text-sm"><b>Next step: </b>{nextStep(inc)}</div>
                <div className="grid gap-2 md:grid-cols-3">
                  <Tile q="Users hurt" a={`${pct(inc.observe.indicator.error_ratio)} of requests fail`} />
                  <Tile q="Broken thing" a={f?.object ? `${f.object} (${f.fields?.map((x) => (x.field ?? "field not recorded").split(".").pop()).join(", ")})` : f?.statement ?? f?.reason ?? "unknown"} />
                  <Tile q="Proposed fix" a={primary ? `${primary.ladder_level.replace(/_/g, " ")} ${primary.target}: ${inc.chain?.[primary.id]?.verdict?.replace("_", " ") ?? "draft"}` : "none"} />
                </div>
              </div>
              <CardBoundary key={`${inc.id}-observe`} name="Observe">
                {inc.observe.advanced ? (
                  <Slo72Card key={`${inc.id}-obs`} inc={{ observe: { objective: inc.observe.objective, advanced: inc.observe.advanced } }} onObjective={(v) => setConfig("objective", v)} />
                ) : (
                  <ObserveCard key={`${inc.id}-obs`} inc={inc} onObjective={(v) => setConfig("objective", v)} />
                )}
              </CardBoundary>
              <CardBoundary key={`${inc.id}-AttributeCard`} name="Attribute"><AttributeCard inc={inc} onDecision={decide} /></CardBoundary>
              <CardBoundary key={`${inc.id}-CandidatesCard`} name="Candidates"><CandidatesCard inc={inc} /></CardBoundary>
              <CardBoundary key={`${inc.id}-DecideCard`} name="Decide"><DecideCard inc={inc} onApprove={approve} onExecute={execute} /></CardBoundary>
              <CardBoundary key={`${inc.id}-RemediationCard`} name="Remediation"><RemediationCard inc={inc} /></CardBoundary>
              <CardBoundary key={`${inc.id}-VerifyCard`} name="Verify"><VerifyCard inc={inc} onVerify={verify} onClose={close} /></CardBoundary>
              <CardBoundary key={`${inc.id}-ControlsCard`} name="Human controls"><ControlsCard key={`${inc.id}-controls`} inc={inc} onCommand={command} /></CardBoundary>
              <CardBoundary key={`${inc.id}-AgentCard`} name="Agent"><AgentCard inc={inc} /></CardBoundary>
              <CardBoundary key={`${inc.id}-HistoryCard`} name="History"><HistoryCard inc={inc} /></CardBoundary>
            </>
          )}
        </main>
      </div>
    </div>
  );
}

const ROLE_LABEL: Record<string, string> = { sre: "SRE on call", platform: "Platform engineer", service_owner: "Service owner", manager: "Manager" };
const AUTONOMY_LABEL: Record<string, string> = { L0: "L0 · only watch", L1: "L1 · suggest", L2: "L2 · act with approval", L3: "L3 · act on safe actions" };
const REASONING_LABEL: Record<string, string> = { llm: "Gemini model", rules: "Rules only", fault: "Faulty model (test)" };
const STATUS_LABEL: Record<string, string> = {
  DETECTED: "Detected", ATTRIBUTING: "Finding the cause", ATTRIBUTED: "Cause found", NEEDS_REVIEW: "Needs your review",
  PLANNING: "Planning", AWAITING_APPROVAL: "Waiting for approval", EXECUTING: "Fixing", VERIFYING: "Checking the fix",
  RESOLVED: "Resolved", ESCALATED: "Escalated to a human",
};
const STATUS_DOT: Record<string, string> = { RESOLVED: "bg-emerald-500", ESCALATED: "bg-red-500", AWAITING_APPROVAL: "bg-amber-500", NEEDS_REVIEW: "bg-amber-500", VERIFYING: "bg-sky-500" };
const STEPS = ["Observe", "Attribute", "Decide", "Verify", "Closed"];
const STEP_OF: Record<string, number> = {
  DETECTED: 1, ATTRIBUTING: 1, ATTRIBUTED: 1, NEEDS_REVIEW: 1, PLANNING: 2, AWAITING_APPROVAL: 2, ESCALATED: 2, EXECUTING: 3, VERIFYING: 3, RESOLVED: 4,
};

function nextStep(inc: Incident): string {
  switch (inc.status) {
    case "NEEDS_REVIEW": return "The evidence is not strong enough for the platform to decide alone. Check the cause under Attribute, then Confirm, Correct or Decline.";
    case "AWAITING_APPROVAL": return "A safety check is holding the fix. Read why under Decide, then Approve or Reject, then Execute.";
    case "PLANNING": return "Execute the allowed action under Decide.";
    case "ESCALATED": return "The platform will not act here on its own. A human owns the next step; the reason is under Decide.";
    case "EXECUTING": return "The fix is running.";
    case "VERIFYING": return inc.verification ? "Verification is recorded. If both lights are green, add a note and Close incident." : "The fix ran. Click Run verification under Verify and close.";
    case "RESOLVED": return "Done. A human closed the incident and the error budget it used is recorded.";
    default: return "The platform is investigating.";
  }
}

function Progress({ status }: { status: string }) {
  const at = STEP_OF[status] ?? 0;
  const stuck = status === "ESCALATED";
  return (
    <div className="flex items-center gap-1 text-xs">
      {STEPS.map((s, i) => (
        <div key={s} className="flex flex-1 flex-col gap-1">
          <div className={`h-1.5 rounded-full ${i < at || status === "RESOLVED" ? "bg-slate-900" : i === at ? (stuck ? "bg-red-500" : "bg-amber-500") : "bg-slate-200"}`} />
          <span className={i === at ? "font-medium" : "text-muted-foreground"}>{s}</span>
        </div>
      ))}
    </div>
  );
}

function Control({ label, children }: { label: string; children: React.ReactNode }) {
  return <label className="flex flex-col text-[11px] leading-tight"><span className="text-muted-foreground">{label}</span>{children}</label>;
}

function Tile({ q, a }: { q: string; a: string }) {
  return (
    <div className="rounded-md border p-2">
      <div className="text-muted-foreground text-xs">{q}</div>
      <div className="text-sm font-medium">{a}</div>
    </div>
  );
}
