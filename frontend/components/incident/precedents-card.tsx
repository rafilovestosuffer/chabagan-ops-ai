"use client";
// "Similar past incidents" (R14): closed incidents a human handled, filtered by structure and ranked by meaning
// (GET /api/incidents/{id}/precedents). Context only, never evidence: a suggested intent reading changes nothing until
// the operator accepts it, and then it is recorded as that operator's correction.

import { useEffect, useState } from "react";
import { History, Loader2 } from "lucide-react";
import { Stage, Tag } from "@/components/incident/cards";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";
import type { Incident } from "@/lib/incident";
import { humanize } from "@/lib/ui";

type Precedents = components["schemas"]["Precedents"];
type Item = components["schemas"]["PrecedentItem"];

const FINAL = ["RESOLVED", "ESCALATED"];

function Suggestion({ item, canAccept, busy, onAccept }: { item: Item; canAccept: boolean; busy?: boolean; onAccept: (reading: string, rationale: string) => void }) {
  const s = item.suggestion;
  if (!s) return null;
  const reading = s.intent_reading.replace(/_/g, " ");
  if (s.already_applied) {
    return <p className="text-muted-foreground text-xs">This incident already carries the reading &ldquo;{reading}&rdquo;.</p>;
  }
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs">
      <span>
        There, {s.by ?? "an operator"} corrected the change&apos;s intent to <b>{reading}</b>
        {s.rationale ? <> (&ldquo;{s.rationale}&rdquo;)</> : null}.
      </span>
      {canAccept && (
        <Button size="sm" variant="outline" disabled={busy}
          onClick={() => onAccept(s.intent_reading, `reused from precedent ${s.from_incident} (similarity ${item.similarity.toFixed(2)})`)}>
          Use this reading here
        </Button>
      )}
    </div>
  );
}

export function PrecedentsCard({ inc, busy, onAccept }: { inc: Incident; busy?: boolean; onAccept: (reading: string, rationale: string) => void }) {
  // The answer is kept with the incident and status it was asked for, so a stale answer is never shown as current.
  const key = `${inc.id}:${inc.status}:${inc.history.length}`;
  const [answer, setAnswer] = useState<{ key: string; data: Precedents | null; error: string | null } | null>(null);

  useEffect(() => {
    let live = true;
    api<Precedents>(`/incidents/${inc.id}/precedents`)
      .then((d) => { if (live) setAnswer({ key, data: d, error: null }); })
      .catch((e) => { if (live) setAnswer({ key, data: null, error: e instanceof Error ? e.message : String(e) }); });
    return () => { live = false; };
  }, [inc.id, key]);

  const current = answer?.key === key ? answer : null;
  const data = current?.data ?? null;
  const error = current?.error ?? null;

  const canAccept = !FINAL.includes(inc.status);
  return (
    <Stage title="Similar past incidents" right={<Tag kind="model" />}
      question="Closed incidents a person handled, with the same failure mode or the same kind of change, ranked by meaning. Context, not evidence.">
      {error && <p className="text-sm text-red-700">Could not load past incidents: {error}</p>}
      {!data && !error && <p className="text-muted-foreground flex items-center gap-2 text-sm"><Loader2 className="size-4 animate-spin" />Searching past incidents…</p>}
      {data && data.items.length === 0 && (
        <p className="text-muted-foreground text-sm">
          {data.status === "off" ? "The meaning search is switched off." :
            data.status === "unavailable" ? `The meaning search is unavailable (${data.error ?? "no provider"}).` :
              data.corpus_size === 0 ? "No closed incident handled by a person yet." :
                `None of the ${data.corpus_size} closed incident(s) shares this failure mode or kind of change.`}
        </p>
      )}
      {data && data.items.length > 0 && (
        <ul className="space-y-2.5">
          {data.items.map((item) => (
            <li key={item.incident} className="rounded-lg border bg-card px-3.5 py-2.5 text-[13px]">
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <History className="text-muted-foreground size-4" />
                <a className="font-semibold underline-offset-2 hover:underline" href={`/?incident=${item.incident}`}>{item.incident}</a>
                <span>{item.title ?? item.scenario}</span>
                <span className="text-muted-foreground">· {humanize(item.status ?? "")} · similarity {item.similarity.toFixed(2)}{item.repeats > 1 ? ` · seen ${item.repeats} times` : ""}</span>
              </div>
              <p className="text-muted-foreground mt-1 text-xs">
                {item.object ? (item.same_object ? `Same object: ${item.object}.` : `Different object: ${item.object}. Check before reusing anything.`) : "No changed object."}
              </p>
              <Suggestion item={item} canAccept={canAccept} busy={busy} onAccept={onAccept} />
            </li>
          ))}
        </ul>
      )}
      {data && (
        <p className="text-muted-foreground text-xs">
          Searched {data.corpus_size} closed incident(s), {data.structural_matches} with the same structure; ranked by {data.model ?? "meaning"}. Names and raw log or commit text are never compared.
        </p>
      )}
    </Stage>
  );
}
