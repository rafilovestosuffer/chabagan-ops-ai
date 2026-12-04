"use client";
// A small "?" next to a term the on-call engineer may not know (burn rate, error budget, SEV, autonomy levels).
// Hover or focus shows one plain sentence from lib/glossary.ts.

import { CircleHelp } from "lucide-react";
import { Tooltip as T } from "radix-ui";
import { GLOSSARY, type Term } from "@/lib/glossary";

export function Hint({ term }: { term: Term }) {
  return (
    <T.Provider delayDuration={150}>
      <T.Root>
        <T.Trigger asChild>
          <button type="button" aria-label={`What is ${term}?`} className="text-muted-foreground hover:text-foreground inline-flex align-middle">
            <CircleHelp className="size-3.5" />
          </button>
        </T.Trigger>
        <T.Portal>
          <T.Content side="top" sideOffset={4} className="z-50 max-w-64 rounded-md border bg-popover px-2.5 py-1.5 text-xs leading-snug text-popover-foreground shadow-lg">
            {GLOSSARY[term]}
            <T.Arrow className="fill-popover" />
          </T.Content>
        </T.Portal>
      </T.Root>
    </T.Provider>
  );
}
