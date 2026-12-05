"use client";
// Small interaction helpers for the console: numbers that count up, a Ctrl+K command palette,
// a "seconds since the last update" ticker and an optional chime for a new SEV-1. No API calls here.

import { useEffect, useMemo, useRef, useState } from "react";
import { Search } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";

/**
 * Shows a figure such as "14.20%" or "60x" counting up from zero when it first appears or changes.
 * Text that holds no number is shown as it is. Reduced-motion users get the final value at once.
 */
export function CountUp({ value, ms = 900 }: { value: string; ms?: number }) {
  const match = value.match(/-?\d[\d,]*(\.\d+)?/);
  const target = match ? Number(match[0].replace(/,/g, "")) : NaN;
  const decimals = match?.[1] ? match[1].length - 1 : 0;
  // Starts at zero, so the first thing on screen is 0 and the figure climbs to its value.
  const [shown, setShown] = useState(0);
  useEffect(() => {
    if (Number.isNaN(target)) return;
    let frame = 0;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      frame = requestAnimationFrame(() => setShown(target));
      return () => cancelAnimationFrame(frame);
    }
    const start = performance.now();
    const step = (t: number) => {
      const p = Math.min(1, (t - start) / ms);
      setShown(target * (1 - Math.pow(1 - p, 3)));
      if (p < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target, ms]);
  if (!match) return <>{value}</>;
  const text = shown.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  return <>{value.slice(0, match.index)}{text}{value.slice((match.index ?? 0) + match[0].length)}</>;
}

/** Re-renders every second, so "updated 3s ago" stays true without its own timer per label. */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  return now;
}

/** A short two-note chime made with Web Audio (no sound file), plus a vibration where the device has one. */
export function playChime() {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new Ctx();
    [660, 880].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = freq;
      osc.type = "sine";
      const at = ctx.currentTime + i * 0.16;
      gain.gain.setValueAtTime(0.0001, at);
      gain.gain.exponentialRampToValueAtTime(0.18, at + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.35);
      osc.connect(gain).connect(ctx.destination);
      osc.start(at);
      osc.stop(at + 0.4);
    });
    setTimeout(() => ctx.close(), 900);
    navigator.vibrate?.([120, 60, 120]);
  } catch {
    // Audio blocked by the browser: the visual alert still shows.
  }
}

export type Command = { id: string; label: string; hint?: string; group: string; run: () => void };

/** Ctrl+K palette: type to filter, arrow keys to move, Enter to run. */
export function CommandPalette({ open, onOpenChange, commands }: { open: boolean; onOpenChange: (v: boolean) => void; commands: Command[] }) {
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const listRef = useRef<HTMLUListElement>(null);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    const hits = q ? commands.filter((c) => `${c.label} ${c.hint ?? ""} ${c.group}`.toLowerCase().includes(q)) : commands;
    return hits.slice(0, 40);
  }, [commands, query]);
  const at = Math.min(index, Math.max(0, shown.length - 1));

  function close() { onOpenChange(false); setQuery(""); setIndex(0); }
  function runAt(i: number) { const c = shown[i]; if (!c) return; close(); c.run(); }
  function onKey(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") { e.preventDefault(); setIndex(Math.min(shown.length - 1, at + 1)); }
    if (e.key === "ArrowUp") { e.preventDefault(); setIndex(Math.max(0, at - 1)); }
    if (e.key === "Enter") { e.preventDefault(); runAt(at); }
  }
  useEffect(() => { listRef.current?.querySelector(`[data-i="${at}"]`)?.scrollIntoView({ block: "nearest" }); }, [at]);

  return (
    <Dialog open={open} onOpenChange={(v) => (v ? onOpenChange(true) : close())}>
      <DialogContent className="top-[20%] translate-y-0 gap-0 overflow-hidden rounded-2xl p-0 sm:max-w-xl" showCloseButton={false}>
        <DialogTitle className="sr-only">Command palette</DialogTitle>
        <DialogDescription className="sr-only">Search incidents and actions, then press Enter.</DialogDescription>
        <div className="flex items-center gap-2 border-b px-4">
          <Search className="text-muted-foreground size-4" />
          <input autoFocus value={query} onChange={(e) => { setQuery(e.target.value); setIndex(0); }} onKeyDown={onKey}
            placeholder="Search incidents, scenarios, pages…" aria-label="Search commands"
            className="h-12 min-w-0 flex-1 bg-transparent text-[15px] outline-none" />
          <kbd className="text-muted-foreground rounded border px-1.5 py-0.5 font-mono text-[11px]">Esc</kbd>
        </div>
        <ul ref={listRef} className="max-h-[50vh] overflow-y-auto p-2" role="listbox" aria-label="Commands">
          {shown.length === 0 && <li className="text-muted-foreground p-3 text-sm">Nothing matches “{query}”.</li>}
          {shown.map((c, i) => {
            const head = i === 0 || shown[i - 1].group !== c.group ? c.group : null;
            return (
              <li key={c.id}>
                {head && <div className="text-muted-foreground px-2 pt-2 pb-1 text-[11px] font-medium tracking-wide">{head}</div>}
                <button type="button" data-i={i} role="option" aria-selected={i === at} onMouseMove={() => setIndex(i)} onClick={() => runAt(i)}
                  className={`flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left text-sm ${i === at ? "bg-brand/15 text-white" : ""}`}>
                  <span className="min-w-0 flex-1 truncate">{c.label}</span>
                  {c.hint && <span className="text-muted-foreground shrink-0 font-mono text-[11px]">{c.hint}</span>}
                </button>
              </li>
            );
          })}
        </ul>
        <div className="text-muted-foreground flex gap-4 border-t px-4 py-2 text-[11px]"><span>↑↓ move</span><span>Enter run</span><span>Ctrl K open</span></div>
      </DialogContent>
    </Dialog>
  );
}
