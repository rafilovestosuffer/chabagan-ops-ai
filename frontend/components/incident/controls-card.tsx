// Human checkpoints (R15) and the learning loop (R14) for one incident: take over the agent, override severity,
// send back to review, reopen, read the generated post-incident review. Plus the Git remediation facts (R11/R12).

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, bst } from "@/lib/api";
import type { Incident, PostIncidentReview } from "@/lib/incident";

type Command = (path: string, body: Record<string, unknown>, ok: string) => void;

export function ControlsCard({ inc, onCommand }: { inc: Incident; onCommand: Command }) {
  const [rationale, setRationale] = useState("");
  const [severity, setSeverity] = useState(inc.severity_override?.severity ?? "SEV-2");
  const [review, setReview] = useState<PostIncidentReview | null>(null);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const canReview = inc.status === "ATTRIBUTED" || inc.status === "AWAITING_APPROVAL";
  const why = rationale || undefined;

  async function loadReview() {
    setReviewError(null);
    try {
      setReview(await api<PostIncidentReview>(`/incidents/${inc.id}/postmortem`));
    } catch (e) {
      setReviewError(String(e));
    }
  }

  return (
    <section className="bg-card space-y-3 rounded-xl border p-6 text-sm">
      <div>
        <div className="text-base font-semibold">Human controls</div>
        <div className="text-muted-foreground text-xs">Every control is recorded with your name, role, time and reason.</div>
      </div>
      {inc.taken_over_by && (
        <div className="rounded-md border border-amber-200 bg-amber-50 p-2 text-xs">
          <b>{inc.taken_over_by.actor}</b> took over from the agent: {inc.taken_over_by.rationale}. The agent no longer acts on this incident.
        </div>
      )}
      {inc.severity_override && (
        <div className="text-xs">
          Severity set to <b>{inc.severity_override.severity}</b> by {inc.severity_override.by} (computed: {inc.severity_override.computed}).
        </div>
      )}
      <Input placeholder="reason (required)" value={rationale} onChange={(e) => setRationale(e.target.value)} aria-label="reason for the control" />
      <div className="flex flex-wrap items-center gap-2">
        {!inc.taken_over_by && inc.status !== "RESOLVED" && (
          <Button size="sm" variant="outline" disabled={!why} onClick={() => onCommand("takeover", { rationale }, "You took over from the agent")}>
            Take over from the agent
          </Button>
        )}
        <select className="h-8 rounded-md border px-2 text-xs" value={severity} onChange={(e) => setSeverity(e.target.value)} aria-label="severity">
          {["SEV-1", "SEV-2", "SEV-3", "SEV-4"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <Button size="sm" variant="outline" disabled={!why} onClick={() => onCommand("severity", { severity, rationale }, `Severity set to ${severity}`)}>
          Set severity
        </Button>
        {canReview && (
          <Button size="sm" variant="outline" disabled={!why} onClick={() => onCommand("review", { rationale }, "Sent back to review")}>
            Send back to review
          </Button>
        )}
        {inc.status === "RESOLVED" && (
          <Button size="sm" variant="outline" disabled={!why} onClick={() => onCommand("reopen", { rationale }, "Incident reopened")}>
            Reopen
          </Button>
        )}
        <Button size="sm" variant="outline" onClick={loadReview}>Post-incident review</Button>
      </div>
      {reviewError && <div className="text-xs text-red-700">Could not load the review: {reviewError}</div>}
      {review && <ReviewView review={review} />}
    </section>
  );
}

function ReviewView({ review }: { review: PostIncidentReview }) {
  const m = review.milestones;
  const minutes = (k: keyof PostIncidentReview["milestones"]) =>
    m[k].minutes_after_detection === null ? "not reached" : `${m[k].minutes_after_detection} min`;
  return (
    <div className="space-y-2 rounded-md border p-3 text-xs">
      <div className="font-medium">Post-incident review, generated from {review.generated_from}</div>
      <div>{review.summary}</div>
      <div>
        Time after detection: attributed {minutes("attributed")} · decided {minutes("decided")} · acted {minutes("acted")} ·
        recovered {minutes("recovered")} · closed {minutes("closed")}
      </div>
      {review.human_decisions.length > 0 && (
        <div>
          <div className="font-medium">Human decisions</div>
          {review.human_decisions.map((d, i) => (
            <div key={i}>{bst(d.at)} · <b>{d.who}</b> ({d.role}) · {d.what}: {d.note}</div>
          ))}
        </div>
      )}
      <div>
        <div className="font-medium">Follow-ups</div>
        {review.follow_ups.length === 0 ? <div>None recorded.</div> : review.follow_ups.map((f, i) => <div key={i}>• {f}</div>)}
      </div>
    </div>
  );
}

export function RemediationCard({ inc }: { inc: Incident }) {
  const g = inc.gitops;
  const steps = inc.saga?.steps ?? [];
  if (!g && !inc.recovery && steps.length === 0) return null;
  return (
    <section className="bg-card space-y-2 rounded-xl border p-6 text-sm">
      <div>
        <div className="text-base font-semibold">Remediation through Git</div>
        <div className="text-muted-foreground text-xs">Who owns the object, whether a sync window blocks it, and each step of the revert saga.</div>
      </div>
      {g && (
        <div className="space-y-1 text-xs">
          <div><b>Owner:</b> {g.owner.reason}</div>
          {g.sync_window.covered && <div><b>Sync window:</b> {g.sync_window.reason}</div>}
          {g.out_of_band.will_regress && <div><b>A direct fix would regress:</b> {g.out_of_band.reason}</div>}
          {g.flap.flapping && <div><b>Flapping:</b> {g.flap.reason}</div>}
          <div><b>Revert plan:</b> {g.revert.reason}</div>
        </div>
      )}
      {inc.recovery?.applies && (
        <div className="rounded-md border border-amber-200 bg-amber-50 p-2 text-xs">
          <b>Cause removed: {String(inc.recovery.cause_removed)} · symptom resolved: {String(inc.recovery.symptom_resolved)}.</b> {inc.recovery.reason}
        </div>
      )}
      {steps.length > 0 && (
        <ol className="space-y-1 text-xs">
          {steps.map((s) => (
            <li key={s.step}>
              <b>{s.step.replaceAll("_", " ")}</b>: {s.status} · {s.reason}
            </li>
          ))}
          {(inc.saga?.compensations ?? []).map((c) => (
            <li key={`c-${c.step}`} className="text-red-700">compensated {c.step}: {c.reason}</li>
          ))}
        </ol>
      )}
    </section>
  );
}
