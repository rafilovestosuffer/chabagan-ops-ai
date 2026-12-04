// R7 and R13 on the 14B dashboard: what the OpenTelemetry Collector delivered, the pipeline faults found in it,
// the platform's own SLO and dead-man's switch, and each model provider's circuit breaker (R16).

import { useEffect, useState } from "react";
import { api, pct } from "@/lib/api";

type SelfView = {
  own_slo: { objective: number; requests: number; errors: number; availability: number | null; state: string };
  dead_mans_switch: { state: string; firing: boolean; note?: string; condition: string };
  degraded_mode: { active: boolean; label: string | null; components: { name: string; state: string }[] };
};
type Pipeline = {
  stored: { traces: number; logs: number; metrics: number };
  counts: { broken_traceparent: number; split_tail_sampler: number; dropped_exemplars: number; exemplar_join_gaps: number; silent_windows: number };
  degraded: { active: boolean; reason: string; windows: { start: string; end: string | null; seconds: number }[] };
};
type Providers = { adapter: string; providers: { provider: string; state: string; consecutive_failures: number; retry_in_seconds: number | null }[] };

export function TelemetryCard() {
  const [self, setSelf] = useState<SelfView | null>(null);
  const [pipe, setPipe] = useState<Pipeline | null>(null);
  const [prov, setProv] = useState<Providers | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = () =>
      Promise.all([api<SelfView>("/telemetry/self"), api<Pipeline>("/telemetry/pipeline"), api<Providers>("/ai/providers")])
        .then(([s, p, a]) => { setSelf(s); setPipe(p); setProv(a); setError(null); })
        .catch((e) => setError(String(e)));
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  if (error) return <section className="rounded-xl border p-6 text-sm text-red-700">Telemetry view did not load: {error}</section>;
  if (!self || !pipe || !prov) return <section className="text-muted-foreground rounded-xl border p-6 text-sm">Loading the platform&apos;s own telemetry…</section>;
  const c = pipe.counts;
  return (
    <section className="bg-card space-y-3 rounded-xl border p-6 text-sm">
      <div>
        <div className="text-base font-semibold">Telemetry pipeline and the platform&apos;s own health</div>
        <div className="text-muted-foreground text-xs">From the OpenTelemetry Collector (R7) and the platform&apos;s own spans, metrics and SLO (R13).</div>
      </div>
      {self.degraded_mode.active && (
        <div className="rounded-md border border-amber-200 bg-amber-50 p-2 text-xs"><b>Degraded mode:</b> {self.degraded_mode.label}</div>
      )}
      <div className="grid gap-3 text-xs sm:grid-cols-3">
        <div>
          <div className="text-muted-foreground">stored by signal</div>
          <div>{pipe.stored.traces} spans · {pipe.stored.logs} logs · {pipe.stored.metrics} metric points</div>
          <div className="text-muted-foreground">{pipe.degraded.reason}</div>
        </div>
        <div>
          <div className="text-muted-foreground">own SLO (objective {pct(self.own_slo.objective, 0)})</div>
          <div>{self.own_slo.availability === null ? "no traffic yet" : `${pct(self.own_slo.availability, 2)} of ${self.own_slo.requests} requests ok`}</div>
        </div>
        <div>
          <div className="text-muted-foreground">dead-man&apos;s switch</div>
          <div className={self.dead_mans_switch.firing ? "font-medium text-red-700" : ""}>{self.dead_mans_switch.state.replaceAll("_", " ")}</div>
          <div className="text-muted-foreground">{self.dead_mans_switch.condition}</div>
        </div>
      </div>
      <div className="text-xs">
        <b>Pipeline faults found:</b> broken traceparent {c.broken_traceparent} · split tail sampler {c.split_tail_sampler} · dropped exemplars{" "}
        {c.dropped_exemplars} · exemplar join gaps {c.exemplar_join_gaps} · silent windows (Collector outage) {c.silent_windows}
      </div>
      <div className="text-xs">
        <b>Model providers</b> (reasoning: {prov.adapter}):{" "}
        {prov.providers.length === 0
          ? "no model call made yet, so every breaker is closed"
          : prov.providers.map((p) => `${p.provider} ${p.state}${p.retry_in_seconds ? ` (retry in ${p.retry_in_seconds} s)` : ""}`).join(" · ")}
      </div>
    </section>
  );
}
