// Observe card for the Part II scenarios (R8): 72 hours of 1-minute counters evaluated by backend/app/domain/slo72.py.
// It shows the four-tier ladder, the no-data alert, merchant and route breakdowns, latency and both budgeting methods.

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { bst, pct } from "@/lib/api";
import type { Slo72, Slo72Tier } from "@/lib/incident";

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

function Breakdown({ title, rows }: { title: string; rows: Slo72["merchants"] }) {
  if (rows.length === 0) return null;
  return (
    <div>
      <div className="mb-1 font-medium">{title}</div>
      {rows.map((r) => {
        const suppressed = r.tiers.find((t) => t.suppressed_reason);
        return (
          <div key={r.name} className="text-xs">
            <b>{r.name}</b>: {pct(r.error_ratio)} failed ({n(r.bad)} of {n(r.good + r.bad)}) ·{" "}
            {r.first_fired_at ? <span className="text-red-700">alert since {bst(r.first_fired_at)}</span> : suppressed ? `low-traffic guard: ${suppressed.suppressed_reason}` : "no alert"}
          </div>
        );
      })}
    </div>
  );
}

export function Slo72Card({ inc, onObjective }: { inc: { observe: { objective: number; advanced: Slo72 } }; onObjective: (v: number) => void }) {
  const e = inc.observe.advanced;
  const [objective, setObjective] = useState(String(inc.observe.objective * 100));
  const firing = e.tiers.filter((t) => t.firing_now);
  const lat = e.latency;
  return (
    <section className="bg-card space-y-3 rounded-xl border p-6 text-sm">
      <div>
        <div className="text-base font-semibold">Observe: 72 hours of 1-minute counters</div>
        <div className="text-muted-foreground text-xs">Is it burning? Evaluated at {bst(e.evaluated_at)} for {e.service}.</div>
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <div className="text-muted-foreground text-xs">failed requests (72 h)</div>
          <div className="text-2xl font-semibold">{pct(e.sli.error_ratio, 3)}</div>
          <div className="text-muted-foreground text-xs">{n(e.sli.bad)} of {n(e.sli.total)}</div>
        </div>
        <div>
          <div className="text-muted-foreground text-xs">alert</div>
          <div className="text-base font-semibold">{firing.length ? `Tier ${firing.map((t) => t.tier).join(", ")} firing` : "No tier firing"}</div>
          <div className="text-muted-foreground text-xs">objective {(inc.observe.objective * 100).toFixed(2)}%</div>
        </div>
        <div>
          <div className="text-muted-foreground text-xs">30-day budget used</div>
          <div className="text-2xl font-semibold">{pct(e.budget.consumed_fraction)}</div>
          <div className="text-muted-foreground text-xs">{e.budget.assumption}</div>
        </div>
      </div>

      <TierTable tiers={e.tiers} />

      {e.no_data_alerts.map((a) => (
        <div key={a.start} className="rounded-md border border-amber-200 bg-amber-50 p-2 text-xs">
          <b>No-data alert</b>: every series missed its scrape from {bst(a.start)} to {bst(a.end)}. Those minutes are not counted as healthy.
        </div>
      ))}

      <Breakdown title="Merchants (a merchant can fail inside a healthy total)" rows={e.merchants} />
      <Breakdown title="Routes" rows={e.routes} />

      {lat.available ? (
        <div className="text-xs">
          <b>Latency</b>: {pct(lat.fraction_under_threshold)} of requests under {lat.threshold_ms} ms (objective {pct(lat.objective, 1)}).
          {lat.degradation_onset_minute !== null && lat.degradation_onset_minute !== undefined
            ? lat.latency_before_first_5xx ? " Latency degraded before the first 503: requests were queueing." : " Latency degraded after errors began."
            : " Latency did not degrade."}
        </div>
      ) : (
        <div className="text-muted-foreground text-xs">Latency: {lat.reason}</div>
      )}

      <details className="rounded-md border">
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
