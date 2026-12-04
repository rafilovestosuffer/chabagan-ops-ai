"use client";
// Live observability (statement 14B): per-service indicator, platform health and the three alerts.
// Every number comes from GET /api/observability, computed by the backend from stored incidents and events; polls every 2 s.

import { TelemetryCard } from "@/components/observability/telemetry-card";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleDashed, Construction, Database, RefreshCw, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, ApiError, pct } from "@/lib/api";
import type { components } from "@/lib/api-types";

type Obs = components["schemas"]["Observability"];
type Service = components["schemas"]["ServiceRow"];
type Tier = components["schemas"]["TierBurn"];
type Alert = components["schemas"]["Alert"];
type Platform = components["schemas"]["PlatformHealth"];

const n = (x: number) => x.toLocaleString("en-US");
const burn = (x: number) => `${x >= 10 ? x.toFixed(1) : x.toFixed(2)}×`;

/** Event timestamps are UTC; show them as Bangladesh time (UTC+6). */
function bstTime(iso: string | null | undefined): string {
  if (!iso) return "never";
  const d = new Date(iso);
  const day = d.toLocaleDateString("en-GB", { timeZone: "Asia/Dhaka", day: "numeric", month: "short" });
  const time = d.toLocaleTimeString("en-GB", { timeZone: "Asia/Dhaka", hour12: false });
  return `${day}, ${time} BST`;
}

/** Scenario window bounds carry their own +06:00 offset: show the clock time only. */
function clock(iso: string): string {
  return iso.slice(11, 16);
}

export default function ObservabilityPage() {
  const [data, setData] = useState<Obs | null>(null);
  const [error, setError] = useState<{ title: string; fix: string; short: string } | null>(null);
  const [updatedAt, setUpdatedAt] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());

  const refresh = useCallback(async () => {
    try {
      const d = await api<Obs>("/observability");
      setData(d); setError(null); setUpdatedAt(Date.now());
    } catch (e) {
      console.error("observability poll failed", e);
      // A 404 means a backend is running but was started before this endpoint existed (no --reload): say so.
      setError(e instanceof ApiError && e.status === 404
        ? { title: "The backend is running an older version without this page's data.", fix: "Stop it and start it again with", short: "Backend outdated" }
        : { title: "The backend did not answer.", fix: "Start it with", short: "Backend unreachable" });
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(refresh, 0);
    const poll = setInterval(refresh, 2000);
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => { clearTimeout(first); clearInterval(poll); clearInterval(tick); };
  }, [refresh]);

  const age = updatedAt ? Math.max(0, Math.round((now - updatedAt) / 1000)) : null;
  const edge = data?.services.find((s) => s.state === "measured");
  const firing = data?.alerts.filter((a) => a.state === "firing").length ?? 0;
  const evaluated = data?.alerts.filter((a) => a.state !== "not_built").length ?? 0;
  const busiest = data?.platform.traffic.routes[0];

  return (
    <div className="mx-auto w-full max-w-[1400px] p-4">
      <header className="mb-4 flex flex-wrap items-center gap-4 border-b pb-3">
        <div className="mr-auto">
          <h1 className="text-lg font-semibold">CHA-BAGAN OPS AI</h1>
          <div className="text-muted-foreground text-xs">Live observability: what users see, how the platform itself is doing, and its alerts</div>
        </div>
        <nav className="flex items-center gap-1 text-sm">
          <Link href="/" className="text-muted-foreground hover:text-foreground rounded-md px-2.5 py-1">Incidents</Link>
          <span className="bg-secondary rounded-md px-2.5 py-1 font-medium" aria-current="page">Observability</span>
          <Link href="/proof" className="text-muted-foreground hover:text-foreground rounded-md px-2.5 py-1">Proof</Link>
        </nav>
        <div className="text-xs tabular-nums" aria-live="polite">
          <span className={`mr-1 inline-block h-2 w-2 rounded-full ${error ? "bg-red-500" : updatedAt ? "bg-emerald-500" : "bg-slate-300"}`} />
          {error && data ? `${error.short}: showing data from ${age} s ago` : error ? error.short : age === null ? "Connecting…" : `Live, updated ${age} s ago`}
        </div>
      </header>

      {error && !data && (
        <div className="flex flex-col items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-6 text-sm">
          <div className="flex items-center gap-2 font-medium text-red-800"><XCircle className="h-4 w-4" />{error.title}</div>
          <div className="text-red-800">{error.fix} <code className="rounded bg-white px-1">uv run uvicorn app.main:app --port 8000</code> in <code className="rounded bg-white px-1">backend/</code>, then retry.</div>
          <Button size="sm" variant="outline" onClick={refresh}><RefreshCw className="h-3.5 w-3.5" />Retry</Button>
        </div>
      )}

      {!data && !error && <LoadingState />}

      {data && (
        <div className="space-y-4">
          <WindowLine data={data} />

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Tile label="Users getting errors" note={edge ? `${edge.id}, ${n(edge.user_visible_errors!)} of ${n(edge.user_visible_total!)} requests` : "no observation window yet"}
              value={edge ? pct(edge.user_visible_error_rate) : "–"} tone={!edge ? "none" : edge.highest_tier_firing ? "bad" : (edge.page_tier?.short_burn ?? 0) >= 1 ? "warn" : "ok"} />
            <Tile label={`Error budget left (${data.slo.window_days} days)`} note={edge ? `this window used ${pct(edge.budget_consumed)}` : "no observation window yet"}
              value={edge ? pct(edge.budget_remaining) : "–"} tone={edge ? ((edge.budget_remaining ?? 1) < 0.5 ? "warn" : "ok") : "none"} />
            <Tile label="Alerts firing" note={`${evaluated} of 3 alerts evaluated`}
              value={`${firing} of ${evaluated}`} tone={firing ? "bad" : "ok"} />
            <Tile label="Platform API traffic" note={busiest ? `p95 ${busiest.p95_ms} ms on ${busiest.method} ${busiest.route.replace(/^\/api/, "")}` : "no requests measured yet"}
              value={`${data.platform.traffic.request_rate_rps.toFixed(2)} req/s`} tone="none" />
          </div>

          <ServicesCard data={data} />

          <div className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
            <PlatformCard p={data.platform} />
            <AlertsCard alerts={data.alerts} />
          </div>

          <TelemetryCard />
        </div>
      )}
    </div>
  );
}

function LoadingState() {
  return (
    <div className="space-y-4" aria-label="Loading observability data">
      <div className="text-muted-foreground text-sm">Reading the latest observation window and platform counters…</div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      <Skeleton className="h-72" />
      <div className="grid gap-4 lg:grid-cols-2"><Skeleton className="h-64" /><Skeleton className="h-64" /></div>
    </div>
  );
}

function WindowLine({ data }: { data: Obs }) {
  const w = data.window;
  const objective = `objective ${(data.slo.objective * 100).toFixed(data.slo.objective >= 0.999 ? 1 : 0)}% over ${data.slo.window_days} days, measured at ${data.slo.measured_at}`;
  if (!w) {
    return (
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-dashed p-4 text-sm">
        <CircleDashed className="text-muted-foreground h-4 w-4" />
        <span>No observation window yet. Replay a scenario in the <Link href="/" className="font-medium underline underline-offset-2">incident console</Link> and the numbers below fill in.</span>
        <span className="text-muted-foreground">({objective})</span>
      </div>
    );
  }
  return (
    <div className="bg-muted/50 flex flex-wrap items-baseline gap-x-2 gap-y-1 rounded-xl px-4 py-2.5 text-sm">
      <span>Latest observation window: scenario <b>{w.scenario}</b> replayed as <Link href="/" className="font-medium underline underline-offset-2">{w.incident_id}</Link>,</span>
      <span className="tabular-nums">{clock(w.start)}–{clock(w.end)} BST ({w.observed_minutes} min), {w.reading} reading, earlier period assumed {data.slo.prior_period}; {objective}.</span>
    </div>
  );
}

function Tile({ label, value, note, tone }: { label: string; value: string; note: string; tone: "ok" | "warn" | "bad" | "none" }) {
  const bar = { ok: "bg-emerald-500", warn: "bg-amber-500", bad: "bg-red-500", none: "bg-slate-300" }[tone];
  return (
    <div className="relative overflow-hidden rounded-xl border p-3 pl-4">
      <span className={`absolute inset-y-0 left-0 w-1 ${bar}`} aria-hidden />
      <div className="text-muted-foreground text-xs">{label}</div>
      <div className="text-xl font-semibold tabular-nums">{value}</div>
      <div className="text-muted-foreground truncate text-xs" title={note}>{note}</div>
    </div>
  );
}

const STATE_ICON = {
  measurement_point: Database,
  downstream: CircleDashed,
  internal_only: CircleDashed,
  no_window: CircleDashed,
};

const RULE_LABEL: Record<string, string> = { "canary-route": "Canary", "mesh-local-rate-limit": "Mesh-rejected", "retried-attempt": "Retried attempts" };

function ServicesCard({ data }: { data: Obs }) {
  const rules = data.services[0]?.exclusions ?? [];
  const pageTier = data.services.find((s) => s.page_tier)?.page_tier;
  return (
    <Card className="gap-2">
      <CardHeader>
        <CardTitle>
          <div className="text-base font-semibold">Services</div>
          <div className="text-muted-foreground text-xs font-normal">
            User-visible indicator per service after the exclusion rules. Burn is shown on the first page tier: both windows must reach {pageTier ? burn(pageTier.factor) : "the factor"} to page.
          </div>
        </CardTitle>
      </CardHeader>
      <CardContent className="px-0 sm:px-6">
        <p className="text-muted-foreground px-4 pb-1 text-xs sm:hidden">Swipe the table sideways for burn, budget and exclusion columns.</p>
        <Table className="tabular-nums">
          <TableHeader>
            <TableRow>
              <TableHead rowSpan={2} className="pl-4 sm:pl-2">Service</TableHead>
              <TableHead rowSpan={2} className="text-right">Request rate</TableHead>
              <TableHead rowSpan={2} className="text-right">User-visible errors</TableHead>
              <TableHead rowSpan={2} className="min-w-44">Burn rate {pageTier ? `${pageTier.long_window} / ${pageTier.short_window}` : ""}</TableHead>
              <TableHead rowSpan={2} className="text-right">Budget left</TableHead>
              <TableHead colSpan={rules.length} className="h-7 border-l text-center">Removed by exclusion rule</TableHead>
            </TableRow>
            <TableRow>
              {rules.map((r, i) => <TableHead key={r.id} className={`h-7 text-right text-xs ${i === 0 ? "border-l" : ""}`} title={r.description}>{RULE_LABEL[r.id] ?? r.id}</TableHead>)}
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.services.map((s) => s.state === "measured" ? <MeasuredRow key={s.id} s={s} /> : <NoteRow key={s.id} s={s} span={4 + rules.length} />)}
          </TableBody>
        </Table>
        <p className="text-muted-foreground mt-2 px-4 text-xs sm:px-2">
          Request rate counts first attempts at the edge over the observation window; retried attempts are the last column. Counts come from the stored request observations of the latest window, so changing the objective or an exclusion recomputes them.
        </p>
      </CardContent>
    </Card>
  );
}

function ServiceName({ s }: { s: Service }) {
  return (
    <TableCell className="pl-4 sm:pl-2">
      <div className="font-medium">{s.id}</div>
      <div className="text-muted-foreground text-xs">{s.owner}{s.edge_path ? "" : ", off the edge path"}</div>
    </TableCell>
  );
}

function MeasuredRow({ s }: { s: Service }) {
  const t = s.page_tier!;
  return (
    <TableRow>
      <ServiceName s={s} />
      <TableCell className="text-right">{s.request_rate_rps!.toFixed(1)} <span className="text-muted-foreground text-xs">req/s</span></TableCell>
      <TableCell className="text-right">
        <div>{pct(s.user_visible_error_rate)}</div>
        <div className="text-muted-foreground text-xs">{n(s.user_visible_errors!)} of {n(s.user_visible_total!)} req</div>
      </TableCell>
      <TableCell><BurnMeter t={t} highest={s.highest_tier_firing} /></TableCell>
      <TableCell className="text-right">
        <div>{pct(s.budget_remaining)}</div>
        <div className="text-muted-foreground text-xs">this window used {pct(s.budget_consumed)}</div>
      </TableCell>
      {s.exclusions.map((e, i) => (
        <TableCell key={e.id} className={`text-right ${i === 0 ? "border-l" : ""}`}>
          {e.enabled ? <>{n(e.removed ?? 0)} <span className="text-muted-foreground text-xs">req</span></> : <span className="text-muted-foreground text-xs">rule off ({n(e.removed ?? 0)} req)</span>}
        </TableCell>
      ))}
    </TableRow>
  );
}

/** Long and short window burn against the tier factor. The tick marks the factor; the bar saturates at twice the factor. */
function BurnMeter({ t, highest }: { t: Tier; highest: number | null }) {
  const rows = [{ w: t.long_window, v: t.long_burn }, { w: t.short_window, v: t.short_burn }];
  return (
    <div className="space-y-1">
      {rows.map((r) => {
        const over = r.v >= t.factor;
        return (
          <div key={r.w} className="flex items-center gap-2 text-xs">
            <span className="text-muted-foreground w-6">{r.w}</span>
            <div className="bg-muted relative h-1.5 w-20 rounded-full">
              <div className={`h-1.5 rounded-full ${over ? "bg-red-500" : "bg-slate-500"}`} style={{ width: `${Math.min(100, (r.v / (2 * t.factor)) * 100)}%` }} />
              <span className="bg-foreground absolute -top-0.5 left-1/2 h-2.5 w-px" aria-hidden />
            </div>
            <span className={`w-12 text-right ${over ? "font-medium text-red-700" : ""}`}>{burn(r.v)}</span>
          </div>
        );
      })}
      <div className={`text-xs ${highest ? "font-medium text-red-700" : "text-muted-foreground"}`}>
        {highest ? `tier ${highest} fires (both windows over)` : t.long_burn >= t.factor || t.short_burn >= t.factor ? "one window over: no page" : "below the page threshold"}
      </div>
    </div>
  );
}

function NoteRow({ s, span }: { s: Service; span: number }) {
  const Icon = STATE_ICON[s.state as keyof typeof STATE_ICON] ?? CircleDashed;
  const label = { measurement_point: "Measurement point", downstream: "Counted in its caller", internal_only: "Internal metrics only", no_window: "No data yet" }[s.state as string];
  return (
    <TableRow className="text-muted-foreground">
      <ServiceName s={s} />
      <TableCell colSpan={span} className="whitespace-normal">
        <span className="text-foreground mr-2 inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-xs"><Icon className="h-3 w-3" />{label}</span>
        <span className="text-xs">{s.note}</span>
      </TableCell>
    </TableRow>
  );
}

function PlatformCard({ p }: { p: Platform }) {
  const t = p.traffic;
  const a = p.actions;
  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle>
          <div className="text-base font-semibold">Platform health</div>
          <div className="text-muted-foreground text-xs font-normal">The incident platform itself (instance {t.instance}, up {fmtUptime(t.uptime_seconds)})</div>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <div className="divide-y rounded-lg border">
          <HealthRow label="State store" status={p.state_store ? "ok" : "bad"} value={p.state_store ? "reachable" : "unreachable"} />
          <HealthRow
            label="Worker"
            status={p.worker.stalled ? "bad" : "ok"}
            value={p.worker.mode === "inline" ? "inline (in the API)" : p.worker.stalled ? "stalled" : `${p.worker.workers.length} running`}
            note={p.worker.note}
          />
          <HealthRow
            label="Action queue depth and age"
            status={p.queue.depth > 0 && (p.queue.oldest_age_seconds ?? 0) > 60 ? "bad" : "ok"}
            value={`${p.queue.depth} due, oldest ${p.queue.oldest_age_seconds ?? 0} s`}
            note={`${p.queue.done} jobs done through the outbox`}
          />
          <HealthRow label="Incidents" status="none" value={`${n(p.incidents_open)} open of ${n(p.incidents_total)}`} />
        </div>

        <div>
          <div className="mb-1.5 text-sm font-medium">Remediation actions (all incidents)</div>
          <div className="grid grid-cols-2 gap-2 tabular-nums sm:grid-cols-3">
            <Count label="executed" value={a.executed} />
            <Count label="recovery verified" value={a.verified} tone="ok" />
            <Count label="refused by a guard" value={a.refused} tone={a.refused ? "warn" : undefined} />
            <Count label="verification failed" value={a.verification_failed} tone={a.verification_failed ? "bad" : undefined} />
            <Count label="duplicates suppressed" value={a.duplicates_suppressed} />
          </div>
          {a.executed + a.refused + a.verification_failed + a.duplicates_suppressed === 0 && (
            <p className="text-muted-foreground mt-1.5 text-xs">No remediation has been executed or refused yet: these count history events across every incident.</p>
          )}
        </div>

        <div>
          <div className="mb-1.5 flex flex-wrap items-baseline justify-between gap-2">
            <span className="text-sm font-medium">Platform API requests and latency</span>
            <span className="text-muted-foreground text-xs tabular-nums">{t.request_rate_rps.toFixed(2)} req/s over the last {t.rate_window_seconds} s, {n(t.server_errors_in_rate_window)} server errors</span>
          </div>
          {t.routes.length === 0 ? (
            <div className="text-muted-foreground rounded-lg border border-dashed p-3 text-xs">No API requests completed in the last {t.latency_window_seconds} s.</div>
          ) : (
            <>
            <p className="text-muted-foreground pb-1 text-xs sm:hidden">Swipe sideways for p95, requests and concurrency.</p>
            <Table className="tabular-nums text-xs">
              <TableHeader>
                <TableRow>
                  <TableHead className="h-8">Route</TableHead>
                  <TableHead className="h-8 text-right">p50</TableHead>
                  <TableHead className="h-8 text-right">p95</TableHead>
                  <TableHead className="h-8 text-right">Requests</TableHead>
                  <TableHead className="h-8 text-right" title="most requests in flight at once">Max conc.</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {t.routes.map((r) => (
                  <TableRow key={r.method + r.route}>
                    <TableCell className="font-mono sm:whitespace-normal sm:break-all" title={`${r.method} ${r.route}`}>{r.method} {r.route.replace(/^\/api/, "")}</TableCell>
                    <TableCell className="text-right">{r.p50_ms} ms</TableCell>
                    <TableCell className="text-right">{r.p95_ms} ms</TableCell>
                    <TableCell className="text-right">{n(r.samples)}</TableCell>
                    <TableCell className="text-right">{r.max_concurrency}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            </>
          )}
          <p className="text-muted-foreground mt-2 text-xs">
            How measured: {t.method}. Window: the last {t.latency_window_seconds} s. Includes this page&apos;s own 2 s polling.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}

function fmtUptime(s: number): string {
  if (s < 90) return `${s} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  return `${(s / 3600).toFixed(1)} h`;
}

function HealthRow({ label, value, status, note }: { label: string; value: string; status: "ok" | "bad" | "not_built" | "none"; note?: string }) {
  const icon = {
    ok: <CheckCircle2 className="h-4 w-4 text-emerald-600" />,
    bad: <XCircle className="h-4 w-4 text-red-600" />,
    not_built: <Construction className="text-muted-foreground h-4 w-4" />,
    none: <CircleDashed className="text-muted-foreground h-4 w-4" />,
  }[status];
  return (
    <div className="flex items-start gap-2 px-3 py-2">
      <span className="mt-0.5">{icon}</span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-baseline justify-between gap-x-2">
          <span>{label}</span>
          <span className={`tabular-nums ${status === "not_built" ? "text-muted-foreground" : "font-medium"}`}>{value}</span>
        </div>
        {note && <div className="text-muted-foreground text-xs">{note}</div>}
      </div>
    </div>
  );
}

function Count({ label, value, tone }: { label: string; value: number; tone?: "ok" | "warn" | "bad" }) {
  const color = tone && value ? { ok: "text-emerald-700", warn: "text-amber-700", bad: "text-red-700" }[tone] : "";
  return (
    <div className="rounded-lg border px-3 py-2">
      <div className={`text-lg font-semibold ${color}`}>{n(value)}</div>
      <div className="text-muted-foreground text-xs">{label}</div>
    </div>
  );
}

const ALERT_STATE = {
  firing: { word: "Firing", Icon: AlertTriangle, cls: "border-red-300 bg-red-50 text-red-800" },
  clear: { word: "Clear", Icon: CheckCircle2, cls: "border-emerald-300 bg-emerald-50 text-emerald-800" },
  not_built: { word: "Not built yet", Icon: Construction, cls: "border-slate-300 bg-slate-50 text-slate-600" },
};

function AlertsCard({ alerts }: { alerts: Alert[] }) {
  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle>
          <div className="text-base font-semibold">Alerts</div>
          <div className="text-muted-foreground text-xs font-normal">Evaluated on read from stored incidents and events, with the current configuration</div>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {alerts.map((a) => <AlertItem key={a.id} a={a} />)}
      </CardContent>
    </Card>
  );
}

function AlertItem({ a }: { a: Alert }) {
  const st = ALERT_STATE[a.state];
  return (
    <div className={`rounded-lg border ${a.state === "firing" ? "border-red-300" : ""}`}>
      <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
        <span className="mr-auto font-medium">{a.name}</span>
        <span className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-medium ${st.cls}`}><st.Icon className="h-3.5 w-3.5" />{st.word}</span>
      </div>
      <dl className="grid gap-x-4 gap-y-1.5 px-3 py-2 text-xs sm:grid-cols-[7rem_1fr]">
        <dt className="text-muted-foreground">Condition</dt><dd>{a.condition}</dd>
        <dt className="text-muted-foreground">Window</dt><dd>{a.window}</dd>
        <dt className="text-muted-foreground">Recovers when</dt><dd>{a.recovery}</dd>
        {a.state === "not_built" ? (
          <><dt className="text-muted-foreground">State</dt><dd>{a.reason}</dd></>
        ) : (
          <>
            <dt className="text-muted-foreground">Last fired</dt><dd className="tabular-nums">{bstTime(a.last_fired_at)}</dd>
            <dt className="text-muted-foreground">Last cleared</dt><dd className="tabular-nums">{a.last_fired_at && !a.last_cleared_at ? "not yet" : bstTime(a.last_cleared_at)}</dd>
            {a.evidence.length > 0 && (
              <><dt className="text-muted-foreground">Evidence</dt><dd className="space-y-0.5 tabular-nums">{a.evidence.map((e) => <div key={e}>{e}</div>)}</dd></>
            )}
            {a.reason && <><dt className="text-muted-foreground">Note</dt><dd>{a.reason}</dd></>}
          </>
        )}
      </dl>
    </div>
  );
}
