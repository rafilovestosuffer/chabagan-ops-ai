// Ranked change candidates for the Part II scenarios (R10): every change from the four sources, ranked by whether
// its mechanism matches the failure, with the one signal that tells the candidates apart (the discriminator).

import { bst } from "@/lib/api";
import type { Candidate, Incident } from "@/lib/incident";

const n = (x: number) => Math.round(x).toLocaleString("en-US");

function fieldText(c: Candidate) {
  const changed = c.fields.filter((f) => f.field);
  if (changed.length === 0) return "fields not recorded";
  return changed.map((f) => `${f.field!.split(".").pop()} ${f.previous_value ?? "?"} → ${f.current_value ?? "?"}`).join(", ");
}

export function CandidatesCard({ inc }: { inc: Incident }) {
  const a = inc.attribution;
  if (!a.candidates) return null;
  return (
    <section className="bg-card space-y-3 rounded-xl border p-6 text-sm">
      <div>
        <div className="text-base font-semibold">Which change? Every candidate, ranked by mechanism</div>
        <div className="text-muted-foreground text-xs">
          Looked back {n((a.lookback_minutes ?? 0) / 60)} h across {a.sources_searched.length} change sources. A change ranks first only if what it
          changed can produce this failure, not because it was the most recent.
        </div>
      </div>
      <div className="flex flex-wrap gap-2 text-xs">
        {a.sources_searched.map((s) => (
          <span key={s.source} className="rounded-md border px-2 py-1">
            <b>{s.source}</b>: {s.records} record{s.records === 1 ? "" : "s"} searched{s.candidates !== undefined ? `, ${s.candidates} candidate${s.candidates === 1 ? "" : "s"}` : ""}
          </span>
        ))}
      </div>
      {a.discriminator && (
        <div className="rounded-md border bg-slate-50 p-2 text-xs">
          <b>What tells them apart:</b> {a.discriminator}
        </div>
      )}
      {a.candidates.length === 0 ? (
        <div className="text-muted-foreground text-xs">No change in the look-back window touches the failing path.</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="text-muted-foreground text-left">
              <tr><th>#</th><th>change</th><th>source</th><th>what changed</th><th>who</th><th>mechanism</th><th>verdict</th></tr>
            </thead>
            <tbody>
              {a.candidates.map((c) => (
                <tr key={c.change_id} className="border-t align-top">
                  <td className="py-1 pr-2">{c.rank}</td>
                  <td className="pr-2">
                    <div className="font-mono">{c.change_event}</div>
                    <div className="text-muted-foreground">{c.at ? bst(c.at) : "time unknown"}</div>
                  </td>
                  <td className="pr-2">{c.source}</td>
                  <td className="pr-2">{c.object}: {fieldText(c)}</td>
                  <td className="pr-2">{c.author ?? "unknown"} ({c.author_type ?? "unknown"})</td>
                  <td className="pr-2">{c.mechanism_match}</td>
                  <td>
                    <b className={c.verdict === "cause" ? "text-red-700" : ""}>{c.verdict.replace("_", " ")}</b>
                    <div className="text-muted-foreground">{c.reason}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {a.gaps.length > 0 && (
        <div className="text-xs">
          <b>Gaps:</b> {a.gaps.join(" · ")}
        </div>
      )}
    </section>
  );
}
