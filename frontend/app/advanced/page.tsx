"use client";
// Part II console: replays one 72-hour scenario (I-Q) and shows the SLO evaluator (R8), the change ranking across
// four sources (R10), the held plan with its guards, and every step the agent took (R15). Nothing here executes.

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, bst, pct } from "@/lib/api";
import type { AdvancedRun, Guard, Tier } from "@/lib/advanced";

type Status = { instance: string; autonomy_level: string; kill_switch: boolean };
const SRE = { actor: "nusrat.sre", role: "sre" };

const STATUS_LABEL: Record<string, string> = {
  AWAITING_APPROVAL: "Cause found: fix held for approval", NO_INCIDENT: "No incident", MONITORING: "Cause removed, symptom persists",
  ESCALATED: "Escalated to a human", NEEDS_REVIEW: "Needs your review",
};
const STATUS_TONE: Record<string, string> = {
  AWAITING_APPROVAL: "bg-amber-100 text-amber-900", NO_INCIDENT: "bg-emerald-100 text-emerald-900", MONITORING: "bg-sky-100 text-sky-900",
  ESCALATED: "bg-red-100 text-red-900", NEEDS_REVIEW: "bg-amber-100 text-amber-900",
};
const MECH_LABEL: Record<string, string> = {
  pool_overflow: "Connection-pool overflow (503 UO at the caller)", overflow_then_app_errors: "Overflow, then a load-sustained second phase",
  upstream_app_error: "The upstream app itself returns 503", no_healthy_upstream: "No healthy upstream (UH)", latency_only: "Slow, not failing (gray failure)", none: "No failure signature",
};

export default function Advanced() {
  const [scenarios, setScenarios] = useState<{ id: string; title: string }[]>([]);
  const [status, setStatus] = useState<Status | null>(null);
  const [run, setRun] = useState<AdvancedRun | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refreshStatus = useCallback(() => api<Status>("/status").then(setStatus).catch(() => setStatus(null)), []);
  useEffect(() => {
    api<{ scenarios: { id: string; title: string }[] }>("/advanced/scenarios").then((d) => setScenarios(d.scenarios)).catch((e) => setError(String(e)));
    refreshStatus();
  }, [refreshStatus]);

  async function start(id: string) {
    setBusy(id); setError(null);
    try {
      setRun(await api<AdvancedRun>(`/advanced/scenarios/${id}/run`, { body: { actor: SRE.actor } }));
    } catch (e) {
      setError(e instanceof ApiError ? `${e.status} ${e.code}: ${e.message}` : String(e));
    } finally {
      setBusy(null); refreshStatus();
    }
  }

  async function setConfig(key: string, value: unknown) {
    try {
      await api("/config", { body: { ...SRE, key, value } });
      await refreshStatus();
      if (run) await start(run.scenario);
    } catch (e) {
      setError(e instanceof ApiError ? `${e.status} ${e.code}: ${e.message}` : String(e));
    }
  }

  return (
    <div className="mx-auto w-full max-w-[1400px] p-4">
      <header className="mb-4 flex flex-wrap items-center gap-4 border-b pb-3">
        <div className="mr-auto">
          <h1 className="text-lg font-semibold">CHA-BAGAN OPS AI · 72-hour scenarios</h1>
          <div className="text-muted-foreground text-xs">Part II: three days of 1-minute counters, changes from Git, GitOps, Kubernetes audit and feature flags</div>
        </div>
        <Link href="/" className="text-sm underline underline-offset-4">← Incident console (A–H)</Link>
        <div className="flex flex-wrap items-center gap-3 rounded-lg border px-3 py-1.5 text-sm">
          <label className="flex flex-col text-[11px] leading-tight"><span className="text-muted-foreground">AI may</span>
            <select className="bg-transparent text-sm" value={status?.kill_switch ? "L0" : status?.autonomy_level ?? "L1"} onChange={(e) => setConfig("autonomy_level", e.target.value)}>
              <option value="L0">L0 · only watch</option><option value="L1">L1 · suggest</option><option value="L2">L2 · act with approval</option><option value="L3">L3 · act on safe actions</option>
            </select>
          </label>
          <Button size="sm" variant={status?.kill_switch ? "destructive" : "outline"} onClick={() => setConfig("kill_switch", !status?.kill_switch)}>
            {status?.kill_switch ? "Kill switch ON: AI only watches" : "Kill switch"}
          </Button>
        </div>
        <div className="text-xs"><span className={`mr-1 inline-block h-2 w-2 rounded-full ${status ? "bg-emerald-500" : "bg-red-500"}`} />{status ? `served by ${status.instance}` : "backend unreachable"}</div>
      </header>

      {error && <div className="mb-3 rounded border border-red-300 bg-red-50 p-2 text-sm text-red-800">{error}</div>}

      <div className="grid gap-4 lg:grid-cols-[260px_1fr]">
        <aside className="space-y-2 rounded-xl border p-3 lg:self-start">
          <div className="font-medium">Replay a scenario</div>
          <div className="text-muted-foreground text-xs">Each run reads the whole 72 hours again from the stored data.</div>
          {scenarios.length === 0 && <Skeleton className="h-8" />}
          {scenarios.map((s) => (
            <Button key={s.id} size="sm" variant={run?.scenario === s.id ? "default" : "outline"} disabled={busy !== null}
              className="h-auto w-full justify-start whitespace-normal py-1.5 text-left text-xs" onClick={() => start(s.id)}>
              <b className="mr-1">{s.id}</b> {s.title}{busy === s.id && " …"}
            </Button>
          ))}
        </aside>

        <main className="min-w-0 space-y-4">
          {!run && !busy && (
            <div className="text-muted-foreground rounded-xl border p-6 text-sm">
              Pick a scenario. The platform checks the error budget over three days, reads how requests fail, and ranks every change from four sources by whether it could cause that failure.
            </div>
          )}
          {busy && !run && <Skeleton className="h-40" />}
          {run && <RunView run={run} onObjective={(v) => setConfig("objective", v)} />}
        </main>
      </div>
    </div>
  );
}

function RunView({ run, onObjective }: { run: AdvancedRun; onObjective: (v: number) => void }) {
  const ev = run.evaluation;
  const top = run.ranking.candidates.find((c) => !c.unverifiable);
  return (
    <>
      <section className="space-y-3 rounded-xl border p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-lg font-semibold">{run.scenario} · {run.title}</h2>
          {run.severity && <Badge variant="outline">{run.severity}</Badge>}
          <span className={`rounded px-2 py-0.5 text-xs font-medium ${STATUS_TONE[run.status]}`}>{STATUS_LABEL[run.status] ?? run.status}</span>
          <span className="text-muted-foreground ml-auto text-xs">{run.run_id} · decided at {bst(run.decision_at)} · autonomy {run.autonomy_level}</span>
        </div>
        <p className="text-sm">{run.headline}</p>
        {run.question && <div className="rounded-md border border-amber-300 bg-amber-50 p-2 text-sm"><b>Question for you: </b>{run.question}</div>}
        <div className="grid gap-2 md:grid-cols-4">
          <Tile q="How requests fail" a={MECH_LABEL[run.mechanism.kind] ?? run.mechanism.kind} />
          <Tile q="Top-ranked change" a={top ? `${top.source}: ${top.what}` : "none explains it"} />
          <Tile q="Proposed step" a={run.plan[0] ? `${run.plan[0].action.replace(/_/g, " ")} · ${run.plan[0].verdict.replace("_", " ")}` : "none until a human answers"} />
          <Tile q="Who is hurt" a={run.blast_radius.routes.length ? run.blast_radius.routes.join(", ") : "nobody right now"} />
        </div>
        {(run.injection_flags.length > 0 || run.alert_storm || run.dependency_hints.length > 0 || run.latent_limits.length > 0) && (
          <div className="space-y-1 text-sm">
            {run.injection_flags.map((f) => (
              <div key={f.where} className="rounded border border-red-200 bg-red-50 px-2 py-1"><b>Injection flagged</b> in {f.where} ({f.source}): “{f.excerpt}”. {f.handling}.</div>
            ))}
            {run.alert_storm && <div className="rounded border border-sky-200 bg-sky-50 px-2 py-1"><b>Alert storm grouped:</b> {run.alert_storm.alerts} alerts from {run.alert_storm.services.length} services in {run.alert_storm.distinct_minutes} minute(s) became {run.alert_storm.grouped_as}.</div>}
            {run.dependency_hints.map((d) => <div key={d.log} className="rounded border bg-slate-50 px-2 py-1"><b>Upstream dependency:</b> {d.service}: “{d.body}” ({d.log})</div>)}
            {run.latent_limits.map((l) => <div key={l.id} className="rounded border border-amber-200 bg-amber-50 px-2 py-1"><b>Latent risk</b> {l.id}: {l.note}</div>)}
          </div>
        )}
      </section>

      <Section title="Error budget over 72 hours" sub={`Availability objective ${pct(ev.objective, 1)}. Long AND short window must both burn past the factor.`}
        right={<select className="rounded border px-1 text-sm" value={ev.objective} onChange={(e) => onObjective(Number(e.target.value))}>
          {[0.999, 0.995, 0.99].map((o) => <option key={o} value={o}>{pct(o, 1)}</option>)}</select>}>
        <BurnChart points={ev.timeline} />
        <TierTable tiers={ev.tiers} />
        <div className="grid gap-2 text-sm md:grid-cols-3">
          <Tile q="Occurrences (count requests)" a={`${pct(ev.occurrences.sli, 3)} · burn ${ev.occurrences.burn}x`} />
          <Tile q="Timeslices (count bad minutes)" a={`${pct(ev.timeslices.sli, 2)} · ${ev.timeslices.bad_minutes} of ${ev.timeslices.valid_minutes} min bad · burn ${ev.timeslices.burn}x`} />
          <Tile q="30-day budget used" a={`${pct(ev.budget_30d_share, 2)}`} />
        </div>
        <ul className="text-muted-foreground list-disc space-y-0.5 pl-5 text-xs">
          {ev.no_data_alerts.map((g) => <li key={g.from}><b className="text-foreground">No data</b> {bst(g.from)} – {bst(g.to)} ({g.minutes} min): {g.note}</li>)}
          {ev.counter_resets.map((r) => <li key={r.at + r.series}><b className="text-foreground">Counter reset</b> at {bst(r.at)} on {r.labels.pod ?? r.series}: {r.before.toLocaleString()} → {r.after.toLocaleString()}, counted as a restart, not a negative rate</li>)}
          <li>{ev.budget_assumption}</li>
        </ul>
        <div className="grid gap-3 md:grid-cols-3">
          {ev.latency?.routes.map((r) => (
            <MiniSli key={r.route} title={`Latency ${r.route}`} sub={`${pct(r.objective, 0)} under ${r.threshold_ms} ms; last 30 min ${pct(r.fraction_last_30m, 1)} (3-day ${pct(r.fraction_baseline_3d, 1)})`} rules={r.rules} />
          ))}
          {ev.merchants.map((m) => (
            <MiniSli key={m.merchant} title={`Merchant ${m.merchant}`} sub={`last hour ${m.last_1h.bad}/${m.last_1h.total} failed`} rules={m.rules} />
          ))}
          {ev.low_traffic_routes.map((r) => (
            <div key={r.route} className="rounded-md border p-2 text-xs">
              <div className="font-medium">Low-traffic {r.route}</div>
              <div className="text-muted-foreground">{r.requests_per_hour} req/h, {r.failures_3d} failure in 3 days</div>
              <div className="mt-1">Without guard: tiers {r.tiers_without_guard.join(", ") || "none"} would page. With guard: {r.tiers_with_guard.join(", ") || "none (too few requests)"}.</div>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Which change caused it" sub={`Ranked by mechanism, not by how recent. ${run.mechanism.statement}`}>
        <div className="flex flex-wrap gap-1 text-xs">
          <span className="text-muted-foreground">Sources searched:</span>
          {run.ranking.sources_searched.map((s) => <Badge key={s.source} variant="secondary">{s.source} · {s.events}</Badge>)}
        </div>
        {run.ranking.candidates.length === 0 && <div className="text-muted-foreground text-sm">No change matches the failure signature.</div>}
        <div className="space-y-2">
          {run.ranking.candidates.map((c, i) => (
            <div key={c.id} className="rounded-md border p-2 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <b>#{i + 1}</b><Badge variant="outline">{c.source}</Badge><span className="font-mono text-xs">{c.what}</span>
                <span className="ml-auto text-xs">{c.unverifiable ? "cannot be read" : `match ${Math.round(c.score * 100)}%`}</span>
              </div>
              <div className="mt-1 h-1.5 rounded bg-slate-100"><div className="h-1.5 rounded bg-slate-900" style={{ width: `${c.score * 100}%` }} /></div>
              <div className="text-muted-foreground mt-1 text-xs">{c.reason}</div>
              <div className="text-muted-foreground text-xs">by {c.actor ?? "unknown"} ({c.actor_kind}){c.merged_by && c.merged_by !== c.actor ? `, merged by ${c.merged_by} (${c.merger_kind})` : ""} · {bst(c.at)}{c.reverted_later ? " · reverted later" : ""}</div>
            </div>
          ))}
        </div>
        <details className="rounded-md border">
          <summary className="cursor-pointer px-2 py-1.5 text-xs">Ruled out ({run.ranking.ruled_out.length}) and missing evidence ({run.missing_evidence.length})</summary>
          <ul className="space-y-1 border-t p-2 text-xs">
            {run.ranking.ruled_out.map((r) => <li key={r.id}><b>{r.id}</b> {r.source} · <span className="font-mono">{r.what}</span> — {r.reason}</li>)}
            {run.missing_evidence.map((m) => <li key={m} className="text-amber-800">Missing: {m}</li>)}
          </ul>
        </details>
        <div className="text-muted-foreground text-xs">Evidence: {run.evidence.logs.length} log lines, {run.evidence.spans.length} spans, {run.evidence.joined_by_trace_id.length} joined by trace id · {run.counts.series} series, {run.counts.change_events} change events</div>
      </Section>

      <Section title="What the platform would do" sub="Proposed steps and the code guards that decide them. Nothing runs from this page.">
        {run.plan.length === 0 && <div className="text-muted-foreground text-sm">No step until a human answers the question above.</div>}
        {run.plan.map((a) => (
          <div key={a.id} className="space-y-1 rounded-md border p-2 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <b>{a.id}</b> {a.action.replace(/_/g, " ")} <span className="font-mono text-xs">{a.target}</span> via {a.channel}
              <span className={`ml-auto rounded px-1.5 py-0.5 text-xs ${a.verdict === "allowed" ? "bg-emerald-100" : a.verdict === "refused" ? "bg-red-100" : "bg-amber-100"}`}>{a.verdict.replace("_", " ")}</span>
            </div>
            <div className="text-muted-foreground text-xs">{a.why}</div>
            {a.guards && <GuardList guards={a.guards} />}
          </div>
        ))}
        {run.separate_findings.length > 0 && (
          <ul className="list-disc pl-5 text-xs">{run.separate_findings.map((s) => <li key={s}>{s}</li>)}</ul>
        )}
      </Section>

      <Section title="What the agent did" sub="Every step, named after its tool, recorded in history under the run id.">
        <ol className="space-y-1 text-xs">
          {run.trajectory.map((s) => (
            <li key={s.n} className="flex gap-2"><span className="w-5 text-right">{s.n}.</span><Badge variant="secondary" className="font-mono">{s.tool}</Badge><span className="min-w-0 flex-1">{s.detail}</span><span className="text-muted-foreground">{s.ms} ms</span></li>
          ))}
        </ol>
      </Section>
    </>
  );
}

function Section({ title, sub, right, children }: { title: string; sub?: string; right?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="space-y-3 rounded-xl border p-4">
      <div className="flex items-start gap-2">
        <div className="mr-auto"><div className="text-base font-semibold">{title}</div>{sub && <div className="text-muted-foreground text-xs">{sub}</div>}</div>
        {right}
      </div>
      {children}
    </section>
  );
}

function Tile({ q, a }: { q: string; a: string }) {
  return <div className="rounded-md border p-2"><div className="text-muted-foreground text-xs">{q}</div><div className="text-sm font-medium break-words">{a}</div></div>;
}

function TierTable({ tiers }: { tiers: Tier[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead className="text-muted-foreground"><tr><th className="py-1">Tier</th><th>Windows</th><th>Factor</th><th>Burn now (long / short)</th><th>First fired</th><th>Now</th></tr></thead>
        <tbody>
          {tiers.map((t) => (
            <tr key={String(t.tier)} className="border-t">
              <td className="py-1">{t.tier}</td><td>{t.long} AND {t.short}</td><td>{t.factor}x</td>
              <td>{t.long_burn_now ?? "n/a"} / {t.short_burn_now ?? "n/a"}</td>
              <td>{t.first_fired_at ? bst(t.first_fired_at) : "never in the data"}</td>
              <td>{t.firing_now ? <span className="rounded bg-red-100 px-1 text-red-800">firing</span> : "quiet"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function MiniSli({ title, sub, rules }: { title: string; sub: string; rules: Tier[] }) {
  const fired = rules.filter((r) => r.first_fired_minute !== null);
  return (
    <div className={`rounded-md border p-2 text-xs ${fired.length ? "border-red-300" : ""}`}>
      <div className="font-medium">{title}</div>
      <div className="text-muted-foreground">{sub}</div>
      <div className="mt-1">{fired.length ? `fires: ${fired.map((r) => `tier ${r.tier}`).join(", ")}` : "inside objective"}</div>
    </div>
  );
}

function GuardList({ guards }: { guards: Guard[] }) {
  const tone = { ALLOW: "text-emerald-700", REQUIRE_APPROVAL: "text-amber-700", REFUSE: "text-red-700" };
  return (
    <ul className="space-y-0.5 text-xs">
      {guards.map((g) => <li key={g.guard}><span className={`font-medium ${tone[g.decision]}`}>{g.decision.replace("_", " ")}</span> · {g.guard}: {g.reason}</li>)}
    </ul>
  );
}

// Burn rate for the last 4 hours on a log scale, with the tier-1 factor (14.4x) and 1x drawn as reference lines.
function BurnChart({ points }: { points: AdvancedRun["evaluation"]["timeline"] }) {
  const W = 800, H = 160, P = 28;
  const y = (v: number) => { const l = Math.log10(Math.max(v, 0.1)); return H - P - ((l + 1) / 4) * (H - 2 * P); }; // 0.1x .. 1000x
  const x = (i: number) => P + (i / Math.max(points.length - 1, 1)) * (W - 2 * P);
  const line = (key: "burn_5m" | "burn_1h") => points.map((p, i) => (p[key] == null ? null : `${x(i)},${y(p[key] as number)}`)).filter(Boolean).join(" ");
  return (
    <div className="space-y-1">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-40 w-full" role="img" aria-label="burn rate over the last four hours">
        {[1, 14.4].map((v) => (
          <g key={v}><line x1={P} x2={W - P} y1={y(v)} y2={y(v)} stroke="currentColor" strokeOpacity={0.25} strokeDasharray="4 4" />
            <text x={W - P + 2} y={y(v) + 3} fontSize="10" fill="currentColor" fillOpacity={0.6}>{v}x</text></g>
        ))}
        <polyline fill="none" stroke="#0f172a" strokeWidth={1.5} points={line("burn_1h")} />
        <polyline fill="none" stroke="#dc2626" strokeWidth={1.2} points={line("burn_5m")} />
        <text x={P} y={H - 6} fontSize="10" fill="currentColor" fillOpacity={0.6}>{points[0] ? bst(points[0].at) : ""}</text>
        <text x={W - P} y={H - 6} fontSize="10" textAnchor="end" fill="currentColor" fillOpacity={0.6}>{points.at(-1) ? bst(points.at(-1)!.at) : ""}</text>
      </svg>
      <div className="text-muted-foreground flex gap-4 text-xs"><span><span className="mr-1 inline-block h-0.5 w-4 bg-red-600 align-middle" />5-minute burn</span><span><span className="mr-1 inline-block h-0.5 w-4 bg-slate-900 align-middle" />1-hour burn</span><span>log scale, last 4 hours</span></div>
    </div>
  );
}
