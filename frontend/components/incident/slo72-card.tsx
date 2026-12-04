// Observe card for the Part II scenarios (R8): 72 hours of 1-minute counters evaluated by backend/app/domain/slo72.py.
// It shows the four-tier ladder, the no-data alert, merchant and route breakdowns, latency and both budgeting methods.

import { useState } from "react";
import { Hint } from "@/components/hint";
import { Metric, More, Stage, Tag } from "@/components/incident/cards";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { bst, pct } from "@/lib/api";
import type { Slo72, Slo72Tier } from "@/lib/incident";

const n = (x: number) => Math.round(x).toLocaleString("en-US");
const burn = (x: number | null) => (x === null || x === undefined ? "no data" : `${x.toFixed(2)}x`);

function TierTable({ tiers }: { tiers: Slo72Tier[] }) {
  return (
    <div className="overflow-x-auto rounded-lg border"><table className="dt min-w-[40rem]">
      <thead>
        <tr><th>Tier</th><th>Windows</th><th className="num">Threshold</th><th className="num">Long burn</th><th className="num">Short burn</th><th>Now</th><th>First fired</th></tr>
      </thead>
      <tbody>
        {tiers.map((t) => (
          <tr key={t.tier} className={t.firing_now ? "bg-red-50/60" : ""}>
            <td><b className="font-semibold">{t.tier}</b> <span className="text-muted-foreground">{t.action}</span></td>
            <td>{t.long_window} and {t.short_window}</td>
            <td className="num">{t.factor}x</td>
            <td className="num">{burn(t.long_burn)}</td>
            <td className="num">{burn(t.short_burn)}</td>
            <td>{t.firing_now ? <span className="rounded-md border border-red-200 bg-red-50 px-1.5 py-0.5 text-[11px] font-semibold text-red-800">Firing</span> : t.suppressed_now ? "Suppressed" : <span className="text-muted-foreground">Quiet</span>}</td>
            <td className="text-xs">{t.first_fired_at ? bst(t.first_fired_at) : t.suppressed_reason ? `Suppressed: ${t.suppressed_reason}` : <span className="text-muted-foreground">Never</span>}</td>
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
      <h4 className="mb-2 text-[13px] font-semibold">{title}</h4>
      <div className="overflow-x-auto rounded-lg border"><table className="dt min-w-[32rem]">
        <thead><tr><th>Name</th><th className="num">Failed</th><th className="num">Requests</th><th>Alert</th></tr></thead>
        <tbody>
          {rows.map((r) => {
            const suppressed = r.tiers.find((t) => t.suppressed_reason);
            return (
              <tr key={r.name}>
                <td className="font-medium">{r.name}</td>
                <td className="num">{pct(r.error_ratio)}</td>
                <td className="num text-muted-foreground">{n(r.bad)} of {n(r.good + r.bad)}</td>
                <td className="text-xs">{r.first_fired_at ? <span className="font-medium text-red-700">Alert since {bst(r.first_fired_at)}</span> : suppressed ? `Low-traffic guard: ${suppressed.suppressed_reason}` : <span className="text-muted-foreground">No alert</span>}</td>
              </tr>
            );
          })}
        </tbody>
      </table></div>
    </div>
  );
}

export function Slo72Card({ inc, onObjective }: { inc: { observe: { objective: number; advanced: Slo72 } }; onObjective: (v: number) => void }) {
  const e = inc.observe.advanced;
  const [objective, setObjective] = useState(String(inc.observe.objective * 100));
  const firing = e.tiers.filter((t) => t.firing_now);
  const lat = e.latency;
  return (
    <Stage title="Observe: 72 hours of 1-minute counters" question={`Are users hurt? Evaluated at ${bst(e.evaluated_at)} for ${e.service}.`} right={<Tag kind="rule" />}>
      <div className="grid gap-5 sm:grid-cols-3">
        <Metric label="Failed requests (72 h)" value={pct(e.sli.error_ratio, 3)} sub={`${n(e.sli.bad)} of ${n(e.sli.total)} requests`} />
        <Metric label={<>Alert <Hint term="alert tier" /></>} value={firing.length ? `Tier ${firing.map((t) => t.tier).join(", ")} firing` : "No tier firing"} sub={`Objective ${(inc.observe.objective * 100).toFixed(2)}%`} />
        <Metric label={<>30-day error budget used <Hint term="error budget" /></>} value={pct(e.budget.consumed_fraction)} sub={e.budget.assumption} />
      </div>

      <div>
        <h4 className="mb-2 flex items-center gap-1 text-[13px] font-semibold">Alert tiers: the long and the short window must both burn <Hint term="burn rate" /></h4>
        <TierTable tiers={e.tiers} />
      </div>

      {e.no_data_alerts.map((a) => (
        <div key={a.start} className="rounded-lg border border-amber-200 bg-amber-50/70 px-4 py-3 text-[13px] text-amber-950">
          <b className="font-semibold">No-data alert.</b> Every series missed its scrape from {bst(a.start)} to {bst(a.end)}. Those minutes are not counted as healthy.
        </div>
      ))}

      <div className="grid gap-5 xl:grid-cols-2">
        <Breakdown title="Merchants (one can fail inside a healthy total)" rows={e.merchants} />
        <Breakdown title="Routes" rows={e.routes} />
      </div>

      <div className="rounded-lg border px-4 py-3 text-[13px]">
        <b className="font-semibold">Latency.</b>{" "}
        {lat.available ? (
          <>
            {pct(lat.fraction_under_threshold)} of requests finished under {lat.threshold_ms} ms (objective {pct(lat.objective, 1)}).
            {lat.degradation_onset_minute !== null && lat.degradation_onset_minute !== undefined
              ? lat.latency_before_first_5xx ? " Latency degraded before the first 503: requests were queueing." : " Latency degraded after the errors began."
              : " Latency did not degrade."}
          </>
        ) : <span className="text-muted-foreground">{lat.reason}</span>}
      </div>

      <More label="How this was measured">
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1">
            <span className="text-muted-foreground text-xs font-medium">Objective (%)</span>
            <Input className="h-8 w-24" value={objective} onChange={(x) => setObjective(x.target.value)} aria-label="objective percent" />
          </label>
          <Button size="sm" variant="outline" onClick={() => onObjective(Number(objective) / 100)}>Recompute</Button>
        </div>
        <p className="text-[13px]">{e.sli.assumption}</p>
        <p className="text-[13px]">Burn at the last minute: {e.burns.map((b) => `${b.window} ${burn(b.burn)}`).join(", ")}.</p>
        <p className="text-[13px]">
          Budgeting by occurrences: SLI {pct(e.budgeting.occurrences.sli, 3)}, burn {burn(e.budgeting.occurrences.burn)}. By timeslices:{" "}
          {n(e.budgeting.timeslices.good)} of {n(e.budgeting.timeslices.valid)} good minutes, burn {burn(e.budgeting.timeslices.burn)}.
        </p>
        <div>
          <h4 className="mb-1 text-[13px] font-semibold">Series summed</h4>
          <ul className="space-y-0.5 font-mono text-xs break-all">
            {e.series_used.map((s, i) => <li key={i}><span className="text-muted-foreground">{s.role}:</span> {s.name}{`{${Object.entries(s.labels).map(([k, v]) => `${k}="${v}"`).join(",")}}`}</li>)}
          </ul>
        </div>
        <details>
          <summary className="text-muted-foreground hover:text-foreground cursor-pointer text-xs font-medium">OpenSLO and Prometheus-rule export</summary>
          <pre className="mt-2 max-h-64 overflow-auto rounded-lg bg-[#f2f4f3] p-3 text-xs">{JSON.stringify(e.exports, null, 1)}</pre>
        </details>
      </More>
    </Stage>
  );
}
