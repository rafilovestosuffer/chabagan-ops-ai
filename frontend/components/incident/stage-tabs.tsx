"use client";
// The stage bar: the incident's progress (Observe → Attribute → Decide → Verify) and, at the same time, the tabs that
// show one stage's evidence at a time. Activity (AI steps, audit trail) and Controls sit after the four stages.

import { Check, Circle, CircleDot, History, SlidersHorizontal } from "lucide-react";
import { NEEDS_HUMAN } from "@/lib/ui";

export type TabId = "observe" | "attribute" | "decide" | "verify" | "activity" | "controls";

const STAGES: { id: TabId; label: string; question: string }[] = [
  { id: "observe", label: "Observe", question: "Are users hurt?" },
  { id: "attribute", label: "Attribute", question: "What broke it?" },
  { id: "decide", label: "Decide", question: "What is safe to do?" },
  { id: "verify", label: "Verify", question: "Did the fix work?" },
];
const EXTRA: { id: TabId; label: string; question: string; icon: typeof History }[] = [
  { id: "activity", label: "Activity", question: "AI steps and audit trail", icon: History },
  { id: "controls", label: "Controls", question: "Take over, severity, review", icon: SlidersHorizontal },
];
const STEP_OF: Record<string, number> = {
  DETECTED: 1, ATTRIBUTING: 1, ATTRIBUTED: 1, NEEDS_REVIEW: 1, PLANNING: 2, AWAITING_APPROVAL: 2, ESCALATED: 2, EXECUTING: 3, VERIFYING: 3, RESOLVED: 4,
};
/** The stage whose evidence goes with the current decision. */
export const FOCUS: Record<string, TabId> = { NEEDS_REVIEW: "attribute", ATTRIBUTED: "attribute", AWAITING_APPROVAL: "decide", PLANNING: "decide", ESCALATED: "decide", EXECUTING: "verify", VERIFYING: "verify", RESOLVED: "verify" };

export function StageTabs({ status, active, onSelect }: { status: string; active: TabId; onSelect: (t: TabId) => void }) {
  const at = STEP_OF[status] ?? 0;
  const done = status === "RESOLVED";
  const stuck = status === "ESCALATED";
  return (
    <div role="tablist" aria-label="Incident stages" className="flex overflow-x-auto overflow-y-hidden border-b [scrollbar-width:thin]">
      {STAGES.map((s, i) => {
        const state = done || i < at ? "done" : i === at ? "current" : "next";
        const note = state === "current" ? (stuck ? "With a human" : NEEDS_HUMAN.has(status) ? "Needs you" : "Running") : s.question;
        return (
          <Tab key={s.id} id={s.id} active={active === s.id} onSelect={onSelect}
            icon={state === "done" ? <Check className="text-primary size-4" /> : state === "current" ? <CircleDot className={`size-4 ${stuck ? "text-red-600" : "text-amber-600"}`} /> : <Circle className="size-4 text-slate-300" />}
            label={s.label}
            note={<span className={state === "current" ? (stuck ? "font-medium text-red-700" : "font-medium text-amber-700") : ""}>{note}</span>} />
        );
      })}
      <span className="mx-1 my-3 w-px shrink-0 bg-border" aria-hidden />
      {EXTRA.map((s) => (
        <Tab key={s.id} id={s.id} active={active === s.id} onSelect={onSelect} icon={<s.icon className="text-muted-foreground size-4" />} label={s.label} note={s.question} />
      ))}
    </div>
  );
}

function Tab({ id, active, onSelect, icon, label, note }: { id: TabId; active: boolean; onSelect: (t: TabId) => void; icon: React.ReactNode; label: string; note: React.ReactNode }) {
  return (
    <button role="tab" id={`tab-${id}`} aria-selected={active} aria-controls="stage-panel" onClick={() => onSelect(id)}
      className={`-mb-px flex min-w-[9.5rem] shrink-0 items-start gap-2 border-b-2 px-4 py-3 text-left transition-colors ${active ? "border-primary bg-white" : "hover:bg-muted/60 border-transparent"}`}>
      <span className="mt-0.5">{icon}</span>
      <span className="leading-tight">
        <span className={`block text-sm ${active ? "font-semibold" : "font-medium"}`}>{label}</span>
        <span className="text-muted-foreground block text-xs">{note}</span>
      </span>
    </button>
  );
}
