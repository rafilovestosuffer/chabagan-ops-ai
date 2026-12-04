"use client";
// Ranked change candidates for the Part II scenarios (R10): every change from the four sources, ranked by whether
// its mechanism matches the failure, with the one signal that tells the candidates apart (the discriminator).

import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { More, Stage, Tag } from "@/components/incident/cards";
import { bst } from "@/lib/api";
import type { Candidate, Incident } from "@/lib/incident";
import { humanize } from "@/lib/ui";

const n = (x: number) => Math.round(x).toLocaleString("en-US");

const VERDICT: Record<string, string> = {
  cause: "border-red-200 bg-red-50 text-red-800",
  contributing: "border-amber-200 bg-amber-50 text-amber-900",
  ruled_out: "border-slate-200 bg-slate-50 text-slate-700",
};

/** The discriminator ends with its conclusion; lead with that sentence and fold the counters that support it. */
function split(text: string): [string, string] {
  const sentences = text.split(/(?<=\.)\s+(?=[A-Z])/);
  if (sentences.length < 2) return [text, ""];
  return [sentences[sentences.length - 1], sentences.slice(0, -1).join(" ")];
}

function CandidateRow({ c }: { c: Candidate }) {
  const [open, setOpen] = useState(false);
  const changed = c.fields.filter((f) => f.field);
  const tone = VERDICT[c.verdict] ?? VERDICT.ruled_out;
  const verdict = c.verdict.replace(/_/g, " ");
  return (
    <tr className={c.verdict === "cause" ? "bg-red-50/30" : ""}>
      <td className="num font-semibold">{c.rank}</td>
      <td className="whitespace-nowrap">
        <div className="flex items-center gap-1.5"><span className="font-mono text-xs font-medium">{c.change_event}</span><span className="rounded border bg-card px-1 text-[12px]">{c.source.replace(/_/g, " ")}</span></div>
        <div className="text-muted-foreground text-xs" title={c.at ?? undefined}>{c.at ? bst(c.at) : "Time unknown"}</div>
      </td>
      <td className="min-w-[15rem]">
        <div className="font-mono text-xs [overflow-wrap:anywhere]">{c.object}</div>
        {changed.length === 0 ? <div className="text-muted-foreground text-xs">Fields not recorded</div> : changed.map((f) => (
          <div key={f.field} className="text-xs"><span className="font-mono">{f.field!.split(".").pop()}</span> <span className="text-muted-foreground">{f.previous_value ?? "?"}</span> → <b className="font-semibold">{f.current_value ?? "?"}</b></div>
        ))}
      </td>
      <td>
        <div className="text-xs whitespace-nowrap">{c.author ?? "Unknown"}</div>
        <div className="text-muted-foreground text-xs">{c.author_type ?? "unknown"}</div>
      </td>
      <td className="min-w-[18rem]">
        <div className="flex flex-wrap items-center gap-2">
          <span className={`inline-block rounded-md border px-1.5 py-0.5 text-[12px] font-semibold ${tone}`}>{verdict.charAt(0).toUpperCase() + verdict.slice(1)}</span>
          <span className="text-muted-foreground text-xs">Mechanism match: {c.mechanism_match.replace(/_/g, " ")}</span>
        </div>
        <p className={`text-muted-foreground mt-1 text-xs leading-relaxed ${open ? "" : "line-clamp-2"}`}>{humanize(c.reason)}</p>
        {c.reason.length > 110 && (
          <button onClick={() => setOpen(!open)} className="text-brand-soft mt-0.5 text-xs font-medium hover:underline">{open ? "Show less" : "Show more"}</button>
        )}
      </td>
    </tr>
  );
}

export function CandidatesCard({ inc }: { inc: Incident }) {
  const a = inc.attribution;
  if (!a.candidates) return null;
  const [lead, rest] = split(humanize(a.discriminator ?? ""));
  return (
    <Stage title="Which change caused it?" right={<Tag kind="rule" />}
      question={`Every change from the last ${n((a.lookback_minutes ?? 0) / 60)} hours across ${a.sources_searched.length} sources, ranked by whether it can produce this failure, not by how recent it is.`}>
      <div className="flex flex-wrap gap-2">
        {a.sources_searched.map((s) => (
          <span key={s.source} className="rounded-lg border bg-card px-3 py-1.5 text-xs">
            <b className="font-semibold">{s.source.replace(/_/g, " ")}</b>
            <span className="text-muted-foreground"> {s.records} searched{s.candidates !== undefined ? `, ${s.candidates} candidate${s.candidates === 1 ? "" : "s"}` : ""}</span>
          </span>
        ))}
      </div>

      {a.discriminator && (
        <div className="border-brand/70 rounded-r-lg border-l-[3px] bg-brand/10 px-4 py-3 text-[13px] leading-relaxed">
          <div className="text-brand-soft mb-0.5 text-xs font-semibold">What tells the candidates apart</div>
          <p className="max-w-[90ch]">{lead}</p>
          {rest && (
            <details className="group mt-1">
              <summary className="text-muted-foreground hover:text-foreground flex cursor-pointer items-center gap-1 text-xs font-medium"><ChevronRight className="size-3.5 transition-transform group-open:rotate-90" />The counters behind it</summary>
              <p className="text-muted-foreground mt-1 max-w-[90ch] text-xs leading-relaxed break-words">{rest}</p>
            </details>
          )}
        </div>
      )}

      {a.candidates.length === 0 ? (
        <p className="text-muted-foreground">No change in the look-back window touches the failing path.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <table className="dt min-w-[52rem]">
            <thead>
              <tr><th className="num">#</th><th>Change</th><th>What changed</th><th>Who</th><th>Verdict and why</th></tr>
            </thead>
            <tbody>{a.candidates.map((c) => <CandidateRow key={c.change_id} c={c} />)}</tbody>
          </table>
        </div>
      )}
      {a.gaps.length > 0 && (
        <More label={`Gaps in the evidence (${a.gaps.length})`}>
          <ul className="space-y-1 text-[13px] text-amber-900">{a.gaps.map((g) => <li key={g}>{humanize(g)}</li>)}</ul>
        </More>
      )}
    </Stage>
  );
}
