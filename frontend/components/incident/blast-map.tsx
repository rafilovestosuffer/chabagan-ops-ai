// Blast-radius map: the incident's call path drawn as service nodes, so "who caused it and who only suffered it" is one picture.
// It reads only fields the incident already has (impact.blast_radius and attribution.finding); no API call.
//
// How each node gets its role (plain rules, easy to explain):
//   cause      the service named in the finding's object ("DestinationRule/ledger-service"), else the first service the
//              finding's statement names. An object naming a service off the path means no node is the cause.
//   pod        the service a failing replica belongs to: one pod is broken, the service itself is not the cause.
//   users see  the first service on the path when it is the edge (gateway-edge): that is where customers feel it.
//   carries    every other service on the path: it passes the errors on but did not create them.

import { ArrowRight, Boxes, Flame, Server, Users } from "lucide-react";
import type { Incident } from "@/lib/incident";

type Role = "cause" | "pod" | "edge" | "carries";

/** Which service on the path the evidence points at, or null when the finding names none of them. */
export function causeService(inc: Incident): string | null {
  const path = inc.impact.blast_radius.call_path;
  const f = inc.attribution.finding;
  const pod = inc.impact.blast_radius.pod ?? f?.pod ?? null;
  const objectName = f?.object?.split("/").pop() ?? "";
  const byObject = path.find((s) => objectName === s || objectName.startsWith(`${s}.`));
  if (byObject) return byObject;
  // An object that names a service off this path (J: the limit was lowered, nothing hurts yet) means no node is the cause.
  if (/-service$/.test(objectName)) return null;
  // A failing replica is shown as a pod problem, not as the service being the cause (scenario E).
  if (pod) return null;
  const statement = f?.statement ?? "";
  const byStatement = path
    .map((s) => ({ s, at: statement.indexOf(s) }))
    .filter((x) => x.at >= 0)
    .sort((a, b) => a.at - b.at)[0]?.s;
  if (byStatement) return byStatement;
  return null;
}

const STYLE: Record<Role, { box: string; icon: typeof Server; label: string; tag: string }> = {
  pod: { box: "border-rose-400/50 bg-rose-400/[0.08]", icon: Boxes, label: "one pod fails here, not the service", tag: "bg-rose-400 text-[#2a0510]" },
  cause: { box: "border-[#f2541b]/60 bg-[#f2541b]/12 shadow-[0_0_24px_-6px_rgb(242_84_27/0.6)]", icon: Flame, label: "cause lives here", tag: "bg-[#f2541b] text-[#1a0a02]" },
  edge: { box: "border-sky-400/40 bg-sky-400/[0.07]", icon: Users, label: "users feel it here", tag: "bg-sky-400 text-[#06202e]" },
  carries: { box: "border-amber-300/35 bg-amber-300/[0.06]", icon: Server, label: "passes the errors on", tag: "bg-amber-300 text-[#2a1a02]" },
};

const n = (x: number) => x.toLocaleString("en-US");

export function BlastMap({ inc }: { inc: Incident }) {
  const b = inc.impact.blast_radius;
  const path = b.call_path;
  if (path.length === 0) return null;
  const cause = causeService(inc);
  const pod = b.pod ?? inc.attribution.finding?.pod ?? null;
  const object = inc.attribution.finding?.object;
  // Errors per service from the route table (only edge routes carry counts).
  const errors = new Map<string, { errors: number; total: number }>();
  for (const r of b.routes) {
    const cur = errors.get(r.service) ?? { errors: 0, total: 0 };
    errors.set(r.service, { errors: cur.errors + r.errors, total: cur.total + r.total });
  }
  // A failing pod is its own role: the replica is broken, the service as a whole is not the cause (scenario E).
  const podService = pod ? path.find((s) => pod.startsWith(s)) : undefined;
  const objectNode = object ? path.find((s) => object.split("/").pop() === s) : undefined;
  const roleOf = (s: string, i: number): Role =>
    s === cause ? "cause" : s === podService ? "pod" : i === 0 && s === "gateway-edge" ? "edge" : "carries";

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="text-muted-foreground text-[13px]">Blast radius · scope <b className="text-foreground">{b.scope}</b></div>
        {b.user_visible_requests > 0 && (
          <div className="text-muted-foreground text-xs">users hit: <b className="text-foreground font-mono">{n(b.user_visible_errors)}</b> of {n(b.user_visible_requests)} requests failed</div>
        )}
      </div>
      <ol className="flex flex-wrap items-stretch gap-y-3" aria-label="Call path from the edge to the cause">
        {path.map((s, i) => {
          const role = roleOf(s, i);
          const st = STYLE[role];
          const Icon = st.icon;
          const e = errors.get(s);
          return (
            <li key={s} className="flex items-center">
              <div className={`flex min-w-40 flex-col gap-1.5 rounded-2xl border px-3.5 py-3 ${st.box}`}>
                <span className="flex items-center gap-2">
                  <span className={`grid size-7 place-items-center rounded-lg ${st.tag}`}><Icon className="size-4" /></span>
                  <span className="font-mono text-sm font-semibold">{s}</span>
                </span>
                <span className="text-[12px] text-zinc-300">{st.label}</span>
                {e && <span className="text-muted-foreground font-mono text-[11px]">{n(e.errors)} / {n(e.total)} failed</span>}
                {s === objectNode && object && <span className="truncate rounded-md bg-black/30 px-1.5 py-0.5 font-mono text-[11px] text-[#fdba74]" title={object}>{object}</span>}
                {pod && pod.startsWith(s) && <span className="flex items-center gap-1 truncate rounded-md bg-black/30 px-1.5 py-0.5 font-mono text-[11px] text-rose-300" title={pod}><Boxes className="size-3" />pod {pod.slice(s.length + 1)}</span>}
              </div>
              {i < path.length - 1 && (
                <span className="mx-1.5 flex flex-col items-center text-zinc-500" aria-hidden>
                  <span className="h-px w-6 bg-linear-to-r from-zinc-600 to-zinc-400 sm:w-10" />
                  <ArrowRight className="-mt-2 size-4 self-end" />
                </span>
              )}
            </li>
          );
        })}
      </ol>
      {object && !objectNode && (cause ? (
        <div className="text-xs text-zinc-300">Changed object: <span className="font-mono text-[#fdba74]">{object}</span></div>
      ) : (
        <div className="rounded-xl border border-dashed border-white/15 px-3 py-2 text-xs text-zinc-300">
          Changed but not on the hurting path: <span className="font-mono text-[#fdba74]">{object}</span>. No user impact from it yet.
        </div>
      ))}
      <div className="text-muted-foreground text-xs">{b.not_affected}</div>
    </div>
  );
}
