// Human checkpoints (R15) and the learning loop (R14) for one incident: take over the agent, override severity,
// send back to review, reopen, read the generated post-incident review. Plus the Git remediation facts (R11/R12).

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Stage, Tag } from "@/components/incident/cards";
import { api, bst } from "@/lib/api";
import { humanize } from "@/lib/ui";
import type { Incident, PostIncidentReview } from "@/lib/incident";

type Command = (path: string, body: Record<string, unknown>, ok: string) => void;

/** One control: what it does on the left, the button on the right. */
function ControlRow({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
      <div className="min-w-0">
        <div className="text-[13px] font-semibold">{title}</div>
        <div className="text-muted-foreground text-xs">{note}</div>
      </div>
      <div className="flex items-center gap-2">{children}</div>
    </div>
  );
}

export function ControlsCard({ inc, onCommand }: { inc: Incident; onCommand: Command }) {
  const [rationale, setRationale] = useState("");
  const [severity, setSeverity] = useState(inc.severity_override?.severity ?? "SEV-2");
  const [review, setReview] = useState<PostIncidentReview | null>(null);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const canReview = inc.status === "ATTRIBUTED" || inc.status === "AWAITING_APPROVAL";
  const why = rationale.trim() || undefined;

  async function loadReview() {
    setReviewError(null);
    try {
      setReview(await api<PostIncidentReview>(`/incidents/${inc.id}/postmortem`));
    } catch (e) {
      setReviewError(String(e));
    }
  }

  // A closed incident opens with its review already shown: that is what the operator comes here to read.
  useEffect(() => {
    if (inc.status !== "RESOLVED") return;
    let live = true;
    api<PostIncidentReview>(`/incidents/${inc.id}/postmortem`)
      .then((r) => live && setReview(r))
      .catch((e) => live && setReviewError(String(e)));
    return () => { live = false; };
  }, [inc.id, inc.status]);

  return (
    <Stage title="Human controls" question="Every control is recorded with your name, role, time and reason." right={<Tag kind="human" />}>
      {inc.taken_over_by && (
        <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-4 py-3 text-[13px]">
          <b className="font-semibold">{inc.taken_over_by.actor}</b> took over from the agent: {inc.taken_over_by.rationale}. The agent no longer acts on this incident.
        </div>
      )}
      {inc.severity_override && (
        <div className="text-[13px]">
          Severity set to <b>{inc.severity_override.severity}</b> by {inc.severity_override.by} (computed: {inc.severity_override.computed}).
        </div>
      )}
      <label className="block max-w-xl">
        <span className="mb-1 block text-xs font-medium">Reason for the control</span>
        <Input placeholder="Required for every control, e.g. confirmed with the service owner" value={rationale} onChange={(e) => setRationale(e.target.value)} />
      </label>
      <div className="divide-y rounded-lg border bg-white">
        {!inc.taken_over_by && inc.status !== "RESOLVED" && (
          <ControlRow title="Take over from the agent" note="The agent stops acting on this incident; you own every next step.">
            <Button size="sm" variant="outline" disabled={!why} onClick={() => onCommand("takeover", { rationale }, "You took over from the agent")}>Take over</Button>
          </ControlRow>
        )}
        <ControlRow title="Severity" note={`The rules computed ${inc.severity}. Override it when they misjudge the impact.`}>
          <select className="h-8 rounded-md border bg-white px-2 text-[13px]" value={severity} onChange={(e) => setSeverity(e.target.value)} aria-label="severity">
            {["SEV-1", "SEV-2", "SEV-3", "SEV-4"].map((s) => <option key={s}>{s}</option>)}
          </select>
          <Button size="sm" variant="outline" disabled={!why} onClick={() => onCommand("severity", { severity, rationale }, `Severity set to ${severity}`)}>Set severity</Button>
        </ControlRow>
        {canReview && (
          <ControlRow title="Send back to review" note="Return the incident to attribution when the cause looks wrong.">
            <Button size="sm" variant="outline" disabled={!why} onClick={() => onCommand("review", { rationale }, "Sent back to review")}>Send back</Button>
          </ControlRow>
        )}
        {inc.status === "RESOLVED" && (
          <ControlRow title="Reopen" note="Reopen when users start failing again.">
            <Button size="sm" variant="outline" disabled={!why} onClick={() => onCommand("reopen", { rationale }, "Incident reopened")}>Reopen</Button>
          </ControlRow>
        )}
        {!review && (
          <ControlRow title="Post-incident review" note="Built from the audit trail: milestones, human decisions and follow-ups.">
            <Button size="sm" variant="outline" onClick={loadReview}>Show review</Button>
          </ControlRow>
        )}
      </div>
      {!why && <p className="text-muted-foreground text-xs">Type a reason to enable the controls.</p>}
      {reviewError && <div className="text-xs text-red-700">Could not load the review: {reviewError}</div>}
      {review && <ReviewView review={review} />}
    </Stage>
  );
}

function ReviewView({ review }: { review: PostIncidentReview }) {
  const m = review.milestones;
  const minutes = (k: keyof PostIncidentReview["milestones"]) =>
    m[k].minutes_after_detection === null ? "not reached" : `${m[k].minutes_after_detection} min`;
  const steps: [keyof PostIncidentReview["milestones"], string][] = [["attributed", "Cause found"], ["decided", "Decided"], ["acted", "Acted"], ["recovered", "Recovered"], ["closed", "Closed"]];
  return (
    <div id="post-incident-review" className="space-y-4 rounded-lg border bg-[#f7f9f8] p-4 text-[13px]">
      <div><h4 className="text-[15px] font-semibold">Post-incident review</h4><div className="text-muted-foreground text-xs">Generated from {review.generated_from}</div></div>
      <p className="max-w-[80ch] leading-relaxed first-letter:uppercase">{humanize(review.summary)}</p>
      <div>
        <h5 className="mb-1.5 font-semibold">Time after detection</h5>
        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-[var(--border)] sm:grid-cols-5">
          {steps.map(([k, label]) => (
            <div key={k} className="bg-white px-3 py-2">
              <div className="text-muted-foreground text-xs">{label}</div>
              <div className="text-[15px] font-semibold tabular-nums">{minutes(k)}</div>
            </div>
          ))}
        </div>
      </div>
      {review.human_decisions.length > 0 && (
        <div>
          <h5 className="mb-1 font-semibold">Human decisions</h5>
          <ul className="space-y-1">
            {review.human_decisions.map((d, i) => (
              <li key={i}><span className="text-muted-foreground tabular-nums">{bst(d.at)}</span> <b className="font-medium">{d.who}</b> <span className="text-muted-foreground">({d.role})</span> {d.what.replace(/_/g, " ")}: {humanize(d.note?.replace(/^[A-Z_]+ -> [A-Z_]+:\s*/, ""))}</li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <h5 className="mb-1 font-semibold">Follow-ups</h5>
        {review.follow_ups.length === 0 ? <p className="text-muted-foreground">None recorded.</p> : (
          <ul className="list-disc space-y-1 pl-5">{review.follow_ups.map((f, i) => <li key={i}>{humanize(f)}</li>)}</ul>
        )}
      </div>
    </div>
  );
}

export function RemediationCard({ inc }: { inc: Incident }) {
  const g = inc.gitops;
  const steps = inc.saga?.steps ?? [];
  if (!g && !inc.recovery && steps.length === 0) return null;
  return (
    <Stage title="Remediation through Git" question="Who owns the object, whether a sync window blocks it, and each step of the revert." right={<Tag kind="simulated" />}>
      {g && (
        <dl className="grid gap-x-6 gap-y-2.5 text-[13px] sm:grid-cols-[10rem_1fr]">
          <dt className="text-muted-foreground font-medium">Owner</dt><dd className="first-letter:uppercase">{humanize(g.owner.reason)}</dd>
          {g.sync_window.covered && <><dt className="text-muted-foreground font-medium">Sync window</dt><dd>{humanize(g.sync_window.reason)}</dd></>}
          {g.out_of_band.will_regress && <><dt className="font-medium text-amber-800">A direct fix would regress</dt><dd>{humanize(g.out_of_band.reason)}</dd></>}
          {g.flap.flapping && <><dt className="font-medium text-amber-800">Flapping</dt><dd>{humanize(g.flap.reason)}</dd></>}
          <dt className="text-muted-foreground font-medium">Revert plan</dt><dd className="break-words first-letter:uppercase">{humanize(g.revert.reason)}</dd>
        </dl>
      )}
      {inc.recovery?.applies && (
        <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-4 py-3 text-[13px]">
          <b className="font-semibold">Cause removed: {inc.recovery.cause_removed ? "yes" : "no"}. Symptom resolved: {inc.recovery.symptom_resolved ? "yes" : "no"}.</b> {humanize(inc.recovery.reason)}
        </div>
      )}
      {steps.length > 0 && (
        <ol className="space-y-2">
          {steps.map((s, i) => (
            <li key={s.step} className="flex gap-3 text-[13px]">
              <span className={`mt-0.5 grid size-5 shrink-0 place-items-center rounded-full text-[11px] font-semibold ${/done|ok|merged|passed|confirmed|opened|success/i.test(s.status) ? "bg-primary text-white" : /fail|refus|paus|block/i.test(s.status) ? "bg-red-600 text-white" : "border bg-white text-slate-600"}`}>{i + 1}</span>
              <span><b className="font-semibold">{s.step.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase())}</b> <span className="text-muted-foreground">({s.status})</span><br />{humanize(s.reason)}</span>
            </li>
          ))}
          {(inc.saga?.compensations ?? []).map((c) => (
            <li key={`c-${c.step}`} className="text-[13px] text-red-700">Compensated {c.step.replaceAll("_", " ")}: {humanize(c.reason)}</li>
          ))}
        </ol>
      )}
    </Stage>
  );
}
