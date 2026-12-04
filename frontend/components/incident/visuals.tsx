"use client";
// Small chart pieces for the incident console: the burn ladder as bars, a half-circle gauge and a thin meter.
// They draw only numbers the incident already carries; nothing here is sample data.

import { useEffect, useState } from "react";
import { CountUp } from "@/components/incident/extras";

/** One tier of the burn ladder, from either the 5-minute reading (Part I) or the 72-hour counters (Part II). */
export type LadderTier = { tier: number; windows: string; factor: number; long: number | null; short: number | null; firing: boolean; action: string };

const fmt = (x: number | null) => (x === null ? "–" : x >= 10 ? `${x.toFixed(0)}x` : `${x.toFixed(2)}x`);

/** Bar height as a share of the column: the tier's threshold sits at 70%, so a bar past the dashed line fires. */
const height = (burn: number | null, factor: number) => (burn === null ? 0 : Math.max(2, Math.min(100, (burn / factor) * 70)));

/**
 * The four alert tiers side by side. Each column has two bars, long window and short window, scaled to that tier's
 * threshold (dashed line). A tier pages or tickets only when both bars cross it, so the picture shows why it fired.
 */
export function BurnLadder({ tiers }: { tiers: LadderTier[] }) {
  return (
    <div className="grid grid-cols-4 gap-2" role="img"
      aria-label={tiers.map((t) => `tier ${t.tier}: long ${fmt(t.long)}, short ${fmt(t.short)} against ${t.factor}x${t.firing ? ", firing" : ""}`).join("; ")}>
      {tiers.map((t) => {
        // Frosted glass bars; a firing tier gets a warm watercolour fill that glows.
        const [longWin, shortWin] = t.windows.split(" & ");
        const bar = t.firing
          ? "bg-linear-to-b from-[#fdba74]/90 via-[#f97316]/70 to-[#c2410c]/60 shadow-[0_0_18px_rgb(249_115_22/0.45)]"
          : "border border-white/15 bg-linear-to-b from-white/25 to-white/[0.06] backdrop-blur-sm";
        return (
          <div key={t.tier} className={`flex min-w-0 flex-col rounded-2xl border p-2.5 backdrop-blur-sm ${t.firing ? "border-orange-300/25 bg-orange-500/[0.08]" : "border-white/[0.08] bg-white/[0.04]"}`}>
            <div className="text-[12px] text-white/70">Tier {t.tier} · {t.action}</div>
            <div className="font-mono text-lg leading-tight font-semibold">{t.factor}x</div>
            {/* Fired or quiet, right above the bars. */}
            <div className="mt-2 flex justify-center">
              <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold tracking-wide uppercase ${t.firing ? "bg-[#f97316]/25 text-[#fed7aa] ring-1 ring-[#fdba74]/50" : "bg-white/[0.06] text-white/60 ring-1 ring-white/10"}`}>{t.firing ? "fired" : "quiet"}</span>
            </div>
            <div className="relative mt-1.5 flex h-28 items-end justify-center gap-1.5">
              <span className="absolute inset-x-0 border-t border-dashed border-white/45" style={{ bottom: "70%" }} aria-hidden />
              <span className={`w-1/3 rounded-t-md transition-[height] duration-700 ${bar}`} style={{ height: `${height(t.long, t.factor)}%` }} />
              <span className={`w-1/3 rounded-t-md transition-[height] duration-700 ${bar}`} style={{ height: `${height(t.short, t.factor)}%` }} />
            </div>
            {/* Under each bar: which window it is, its length, and its burn. */}
            <div className="mt-1.5 flex justify-center gap-1.5 text-center">
              {[["long", longWin, t.long], ["short", shortWin, t.short]].map(([label, win, burn]) => (
                <span key={label as string} className="w-1/3 min-w-0 leading-tight">
                  <span className="block font-mono text-[11px] text-white/85">{fmt(burn as number | null)}</span>
                  <span className="block text-[10px] text-white/60">{label as string}</span>
                  <span className="block text-[10px] text-white/45">{win as string}</span>
                </span>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

/** Half-circle gauge for a 0..1 value, with the figure in the middle. */
export function Gauge({ value, label, sub, tone = "brand" }: { value: number; label: string; sub?: string; tone?: "brand" | "amber" | "red" }) {
  // The arc mounts empty and fills to its value on the next frame, so the CSS transition animates it.
  const [ready, setReady] = useState(false);
  useEffect(() => { const f = requestAnimationFrame(() => setReady(true)); return () => cancelAnimationFrame(f); }, []);
  const v = ready ? Math.max(0, Math.min(1, value)) : 0;
  const color = { brand: "#10b981", amber: "#f59e0b", red: "#f43f5e" }[tone];
  // Arc length of a half circle with r = 80 is π·80 ≈ 251.
  return (
    <div className="relative mx-auto w-full max-w-[220px]">
      <svg viewBox="0 0 200 112" className="block w-full" role="img" aria-label={`${label}: ${sub ?? ""}`}>
        <path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="#26272b" strokeWidth="16" strokeLinecap="round" />
        <path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke={color} strokeWidth="16" strokeLinecap="round"
          strokeDasharray={`${v * 251} 251`} className="transition-[stroke-dasharray] duration-[900ms] ease-out" style={{ filter: `drop-shadow(0 0 6px ${color}66)` }} />
      </svg>
      <div className="absolute inset-x-0 bottom-0 text-center">
        <div className="font-mono text-2xl font-semibold leading-none"><CountUp value={label} /></div>
        {sub && <div className="text-muted-foreground mt-1 text-[12px]">{sub}</div>}
      </div>
    </div>
  );
}

/** Thin horizontal meter; `mark` draws the objective as a tick. */
export function Meter({ value, mark, tone = "brand" }: { value: number; mark?: number; tone?: "brand" | "amber" | "red" }) {
  const color = { brand: "bg-brand", amber: "bg-amber-500", red: "bg-rose-500" }[tone];
  return (
    <div className="relative h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
      <span className={`absolute inset-y-0 left-0 rounded-full transition-[width] duration-700 ${color}`} style={{ width: `${Math.max(1, Math.min(100, value * 100))}%` }} />
      {mark !== undefined && <span className="absolute inset-y-0 w-0.5 bg-white/70" style={{ left: `${Math.min(100, mark * 100)}%` }} aria-hidden />}
    </div>
  );
}

/** The ladder tiers of an incident in one shape: the 72-hour counters when the scenario has them, else the 5-minute reading. */
export function ladderOf(observe: {
  ladder: { tiers: { tier: number; long_window: string; short_window: string; factor: number; long_burn: number; short_burn: number; fires: boolean; action: string }[] };
  advanced?: { tiers: { tier: number; long_window: string; short_window: string; factor: number; action: string; long_burn: number | null; short_burn: number | null; firing_now: boolean }[] } | null;
}): LadderTier[] {
  if (observe.advanced) {
    return observe.advanced.tiers.map((t) => ({ tier: t.tier, windows: `${t.long_window} & ${t.short_window}`, factor: t.factor, long: t.long_burn, short: t.short_burn, firing: t.firing_now, action: t.action }));
  }
  return observe.ladder.tiers.map((t) => ({ tier: t.tier, windows: `${t.long_window} & ${t.short_window}`, factor: t.factor, long: t.long_burn, short: t.short_burn, firing: t.fires, action: t.action }));
}
