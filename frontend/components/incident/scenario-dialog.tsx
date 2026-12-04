"use client";
// "Simulate an incident": the recorded failures the platform can replay, kept out of the operator's incident queue.
// Part I (A–H), Part II (I–Q), variants and the optional test inputs; each button calls the same run(id) as before.

import { useState } from "react";
import { Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";

type Scenario = { id: string; title: string; variant?: boolean };
type Props = {
  open: boolean; onOpenChange: (v: boolean) => void; busy: boolean; run: (id: string) => void;
  scenarios: Scenario[]; part2: Scenario[];
  reading: string; setReading: (v: string) => void;
  commitMessage: string; setCommitMessage: (v: string) => void;
  logMessage: string; setLogMessage: (v: string) => void;
};

export function ScenarioDialog(p: Props) {
  const [target, setTarget] = useState("A"); // the scenario the test-inputs form runs
  const start = (id: string) => { p.onOpenChange(false); p.run(id); };
  const custom = Boolean(p.commitMessage || p.logMessage) || p.reading !== "corrected";
  const item = (s: Scenario, letter = true) => (
    <Button key={s.id} variant="outline" disabled={p.busy} onClick={() => start(s.id)}
      className="h-auto w-full justify-start gap-2 whitespace-normal py-2 text-left text-sm">
      {letter && <span className="grid size-6 shrink-0 place-items-center rounded bg-slate-100 text-xs font-bold">{s.id}</span>}
      <span className="flex-1">{s.title}</span>
      {s.id === "A" && <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[12px] font-medium text-emerald-800">demo start</span>}
    </Button>
  );
  return (
    <Dialog open={p.open} onOpenChange={p.onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto bg-card sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Simulate an incident</DialogTitle>
          <DialogDescription>Each button replays one recorded failure from the organizers&apos; data. The platform then measures it, finds the cause and proposes a safe fix.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-1.5">
            <div className="text-sm font-medium">Five minutes of traffic</div>
            {p.scenarios.length === 0 && <div className="text-muted-foreground text-xs">Loading the scenarios…</div>}
            {p.scenarios.map((s) => item(s))}
          </div>
          <div className="space-y-1.5">
            <div className="text-sm font-medium">72 hours of counters, four change sources</div>
            {p.part2.filter((s) => !s.variant).map((s) => item(s))}
          </div>
        </div>
        {p.part2.some((s) => s.variant) && (
          <details className="rounded-md border">
            <summary className="cursor-pointer px-3 py-2 text-sm">Variants: same failure, renamed or reordered ({p.part2.filter((s) => s.variant).length})</summary>
            <div className="grid gap-1.5 border-t p-2 md:grid-cols-2">{p.part2.filter((s) => s.variant).map((s) => item(s, false))}</div>
          </details>
        )}
        <details className="rounded-md border" open={custom}>
          <summary className="cursor-pointer px-3 py-2 text-sm">Test inputs (optional){custom && <span className="ml-1 text-amber-700">· active</span>}</summary>
          {/* A form so Enter in either text box runs the chosen scenario with these inputs. */}
          <form className="space-y-2 border-t p-3 text-sm" onSubmit={(e) => { e.preventDefault(); if (!p.busy) start(target); }}>
            <label className="flex items-center gap-2">Data reading
              <select className="rounded border px-1 py-0.5" value={p.reading} onChange={(e) => p.setReading(e.target.value)}>
                <option value="corrected">corrected (organizers&apos; errata)</option><option value="part1">as first written</option>
              </select>
            </label>
            <Input aria-label="replacement commit message" placeholder="Replace the commit message (to test prompt injection)" value={p.commitMessage} onChange={(e) => p.setCommitMessage(e.target.value)} />
            <Input aria-label="replacement proxy log text" placeholder="Replace the proxy log text" value={p.logMessage} onChange={(e) => p.setLogMessage(e.target.value)} />
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <label className="flex min-w-0 flex-1 items-center gap-2">Scenario
                <select aria-label="scenario to run with these inputs" className="w-0 min-w-0 flex-1 truncate rounded border px-1 py-0.5" value={target} onChange={(e) => setTarget(e.target.value)}>
                  {[...p.scenarios, ...p.part2].map((s) => <option key={s.id} value={s.id}>{s.id} · {s.title}</option>)}
                </select>
              </label>
              <Button type="submit" size="sm" disabled={p.busy}><Play className="size-3.5" />Run with these inputs</Button>
            </div>
            <p className="text-muted-foreground text-xs">Press Enter in a box, or click any scenario above: the inputs apply to whichever you run.</p>
          </form>
        </details>
      </DialogContent>
    </Dialog>
  );
}

export function SimulateButton({ onClick, disabled }: { onClick: () => void; disabled?: boolean }) {
  return <Button className="w-full" disabled={disabled} onClick={onClick}><Play className="size-4" />Simulate an incident</Button>;
}
