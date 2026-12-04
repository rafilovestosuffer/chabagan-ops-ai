// Observe card for the Part II scenarios (R8): 72 hours of 1-minute counters evaluated by backend/app/domain/slo72.py.
// It shows the four-tier ladder, the no-data alert, merchant and route breakdowns, latency and both budgeting methods.

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { bst, pct } from "@/lib/api";
import type { Slo72, Slo72Tier } from "@/lib/incident";
import { Gauge, Meter } from "@/components/incident/visuals";
import { CountUp } from "@/components/incident/extras";

const n = (x: number) => Math.round(x).toLocaleString("en-US");
const burn = (x: number | null) => (x === null || x === undefined ? "no data" : `${x.toFixed(2)}x`);

function TierTable({ tiers }: { tiers: Slo72Tier[] }) {
  return (
    <div className="overflow-x-auto"><table className="w-full min-w-[32rem] text-xs">
      <thead className="text-muted-foreground text-left">
        <tr><th>tier</th><th>windows</th><th>threshold</th><th>long burn</th><th>short burn</th><th>now</th><th>first fired</th></tr>
      </thead>
      <tbody>
        {tiers.map((t) => (
          <tr key={t.tier} className="border-t">
            <td className="py-1">{t.tier} ({t.action})</td>
            <td>{t.long_window} and {t.short_window}</td>
            <td>{t.factor}x</td>
            <td>{burn(t.long_burn)}</td>
            <td>{burn(t.short_burn)}</td>
            <td>{t.firing_now ? <b className="text-red-700">firing</b> : t.suppressed_now ? "suppressed" : "quiet"}</td>
            <td>{t.first_fired_at ? bst(t.first_fired_at) : t.suppressed_reason ? `suppressed: ${t.suppressed_reason}` : "never"}</td>
          </tr>
        ))}
      </tbody>
    </table></div>
  );
}

/** Merchants or routes as rows: name, a bar of the failure rate against the allowed rate (white tick), and the alert state. */
function Breakdown({ title, hint, rows, objective }: { title: string; hint?: string; rows: Slo72["merchants"]; objective: number }) {
  if (rows.length === 0) return null;
  // The bar's full width is 4x the allowed failure rate, so the tick sits at a quarter and anything past it is over budget.
  const scale = objective * 4;
  return (
    <div className="rounded-2xl border border-white/[0.07] bg-[#17181b] p-4">
      <div className="mb-3 flex items-baseline justify-between gap-2"><span className="font-medium">{title}</span>{hint && <span className="text-muted-foreground text-xs">{hint}</span>}</div>
      <div className="space-y-3">
        {rows.map((r) => {
          const suppressed = r.tiers.find((t) => t.suppressed_reason);
          const over = r.error_ratio > objective;
          return (
            <div key={r.name} className="space-y-1.5 text-xs">
              <div className="flex items-baseline justify-between gap-2">
                <span className="truncate font-mono" title={r.name}>{r.name}</span>
                <span className={`shrink-0 font-mono ${over ? "text-red-700" : ""}`}>{pct(r.error_ratio)}</span>
              </div>
              <Meter value={Math.min(1, r.error_ratio / scale)} mark={0.25} tone={r.first_fired_at ? "red" : over ? "amber" : "brand"} />
              <div className="text-muted-foreground" title={suppressed?.suppressed_reason ?? undefined}>
                {n(r.bad)} of {n(r.good + r.bad)} failed · {r.first_fired_at ? <span className="text-red-700">alert since {bst(r.first_fired_at)}</span> : suppressed ? "held by the low-traffic guard" : "no alert"}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function Slo72Card({ inc, onObjective }: { inc: { observe: { objective: number; advanced: Slo72 } }; onObjective: (v: number) => void }) {
  const e = inc.observe.advanced;
  const [objective, setObjective] = useState(String(inc.observe.objective * 100));
  const firing = e.tiers.filter((t) => t.firing_now);
  const lat = e.latency;
  const latNote = lat.degradation_onset_minute !== null && lat.degradation_onset_minute !== undefined
    ? lat.latency_before_first_5xx ? "degraded before the first 503: requests were queueing" : "degraded after errors began"
    : "did not degrade";
  return (
    <section className="space-y-5 rounded-3xl border bg-linear-to-b from-[#141518] to-[#0f1012] p-6 text-sm">
      <div>
        <div className="text-lg font-semibold tracking-tight">Observe: 72 hours of 1-minute counters</div>
        <div className="text-muted-foreground mt-0.5 text-[13px]">Evaluated at {bst(e.evaluated_at)} for {e.service}</div>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-2xl border border-white/[0.07] bg-[#17181b] p-4">
          <div className="text-muted-foreground text-[13px]">Failed requests · 72 h</div>
          <div className="mt-1 font-mono text-3xl font-semibold tracking-tight"><CountUp value={pct(e.sli.error_ratio, 3)} /></div>
          <div className="text-muted-foreground mt-2 text-xs">{n(e.sli.bad)} of {n(e.sli.total)}</div>
        </div>
        <div className="rounded-2xl border border-white/[0.07] bg-[#17181b] p-4">
          <div className="text-muted-foreground text-[13px]">Alert</div>
          <div className="mt-1 flex items-center gap-2">
            <span className={`size-3 rounded-full ${firing.length ? "animate-pulse bg-[#f2541b] shadow-[0_0_12px_#f2541b]" : "bg-brand"}`} aria-hidden />
            <span className="text-xl font-semibold">{firing.length ? `Tier ${firing.map((t) => t.tier).join(", ")} firing` : "No tier firing"}</span>
          </div>
          <div className="text-muted-foreground mt-2 text-xs">objective {(inc.observe.objective * 100).toFixed(2)}%</div>
        </div>
        <div className="rounded-2xl border border-white/[0.07] bg-[#17181b] p-4">
          <div className="text-muted-foreground text-[13px]">30-day budget used</div>
          <Gauge value={e.budget.consumed_fraction} label={pct(e.budget.consumed_fraction)} sub="of the month's budget"
            tone={e.budget.consumed_fraction > 0.5 ? "red" : e.budget.consumed_fraction > 0.2 ? "amber" : "brand"} />
        </div>
      </div>

      {e.no_data_alerts.map((a) => (
        <div key={a.start} className="flex items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 p-3 text-xs">
          <span className="mt-0.5 size-2 shrink-0 rounded-full bg-amber-400" aria-hidden />
          <span><b>No data</b> {bst(a.start)} – {bst(a.end)}: counted as unknown, not as healthy.</span>
        </div>
      ))}

      <div className="grid gap-3 md:grid-cols-2">
        <Breakdown title="Merchants" hint="one can fail inside a healthy total" rows={e.merchants} objective={1 - inc.observe.objective} />
        <Breakdown title="Routes" rows={e.routes} objective={1 - inc.observe.objective} />
      </div>

      {lat.available ? (
        <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-white/[0.07] bg-[#17181b] p-4">
          <div className="w-40"><Gauge value={lat.fraction_under_threshold} label={pct(lat.fraction_under_threshold)} sub={`under ${lat.threshold_ms} ms`}
            tone={lat.fraction_under_threshold >= lat.objective ? "brand" : "red"} /></div>
          <div className="min-w-0 flex-1 text-xs">
            <div className="text-base font-semibold">Latency</div>
            <div className="text-muted-foreground mt-1">objective {pct(lat.objective, 1)} · {latNote}</div>
          </div>
        </div>
      ) : (
        <div className="text-muted-foreground text-xs">Latency: {lat.reason}</div>
      )}

      <details className="rounded-2xl border">
        <summary className="text-muted-foreground cursor-pointer px-3 py-1.5 text-xs">Tier table: every window and when it first fired</summary>
        <div className="border-t p-3"><TierTable tiers={e.tiers} /></div>
      </details>

      <details className="rounded-2xl border">
        <summary className="text-muted-foreground cursor-pointer px-3 py-1.5 text-xs">Show how this was measured</summary>
        <div className="space-y-2 border-t p-3 text-xs">
          <div className="flex items-end gap-2">
            <div>
              <div className="text-muted-foreground">objective (%)</div>
              <Input className="h-8 w-24" value={objective} onChange={(x) => setObjective(x.target.value)} aria-label="objective percent" />
            </div>
            <Button size="sm" variant="outline" onClick={() => onObjective(Number(objective) / 100)}>Recompute</Button>
          </div>
          <div>{e.sli.assumption}</div>
          <div>Burn at the last minute: {e.burns.map((b) => `${b.window} ${burn(b.burn)}`).join(" · ")}</div>
          <div>
            Budgeting: Occurrences SLI {pct(e.budgeting.occurrences.sli, 3)} (burn {burn(e.budgeting.occurrences.burn)}) · Timeslices{" "}
            {n(e.budgeting.timeslices.good)} of {n(e.budgeting.timeslices.valid)} good minutes (burn {burn(e.budgeting.timeslices.burn)})
          </div>
          <div>Series summed: {e.series_used.map((s) => `${s.role}: ${s.name}{${Object.entries(s.labels).map(([k, v]) => `${k}="${v}"`).join(",")}}`).join(" · ")}</div>
          <details>
            <summary className="cursor-pointer">OpenSLO and Prometheus-rule export</summary>
            <pre className="max-h-64 overflow-auto bg-slate-50 p-2">{JSON.stringify(e.exports, null, 1)}</pre>
          </details>
        </div>
      </details>
    </section>
  );
}
