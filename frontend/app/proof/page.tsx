"use client";
// Proof Board: each requirement R1..R17 with the tests that prove it, their pass count and a label
// (implemented, simulated, measured). The data is docs/evidence/proof.json, written by `uv run python -m app.proof`.

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type Test = { file: string; name: string; seconds: number; passed: boolean };
type Row = { requirement: string; what: string; label: string; tests: Test[]; passed: number; total: number };
type Board = { generated_at: string; commit: string; environment: string; summary: string; requirements: Row[]; labels: Record<string, string> };

const LABEL_STYLE: Record<string, string> = {
  implemented: "bg-emerald-50 text-emerald-800 border-emerald-200",
  simulated: "bg-amber-50 text-amber-800 border-amber-200",
  measured: "bg-sky-50 text-sky-800 border-sky-200",
};

function RequirementRow({ row }: { row: Row }) {
  const [open, setOpen] = useState(false);
  const allPass = row.total > 0 && row.passed === row.total;
  return (
    <li className="border-b py-3 last:border-b-0">
      <button className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="w-12 font-semibold">{row.requirement}</span>
        <span className="min-w-0 flex-1 basis-60">{row.what}</span>
        <span className={`rounded border px-2 py-0.5 text-xs ${LABEL_STYLE[row.label] ?? ""}`}>{row.label}</span>
        <span className={`w-20 text-right text-xs tabular-nums ${allPass ? "text-emerald-700" : "font-medium text-red-700"}`}>
          {row.passed}/{row.total} pass
        </span>
      </button>
      {open && (
        <ul className="text-muted-foreground mt-2 space-y-0.5 pl-12 text-xs">
          {row.tests.map((t) => (
            <li key={`${t.file}:${t.name}`} className="break-all">
              <span className={t.passed ? "text-emerald-700" : "text-red-700"}>{t.passed ? "pass" : "FAIL"}</span> {t.file} · {t.name}
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

export default function ProofPage() {
  const [board, setBoard] = useState<Board | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Board>("/proof").then(setBoard).catch((e) => setError(String(e)));
  }, []);

  return (
    <main className="mx-auto max-w-5xl space-y-4 p-4 sm:p-6">
      <header className="flex flex-wrap items-center gap-3">
        <div className="mr-auto">
          <h1 className="text-lg font-semibold">CHA-BAGAN OPS AI</h1>
          <div className="text-muted-foreground text-xs">Proof Board: every requirement and the tests that prove it</div>
        </div>
        <nav className="flex items-center gap-1 text-sm">
          <Link href="/" className="text-muted-foreground hover:text-foreground rounded-md px-2.5 py-1">Incidents</Link>
          <Link href="/observability" className="text-muted-foreground hover:text-foreground rounded-md px-2.5 py-1">Observability</Link>
          <span className="bg-secondary rounded-md px-2.5 py-1 font-medium" aria-current="page">Proof</span>
        </nav>
      </header>

      {error && (
        <section className="rounded-xl border p-6 text-sm text-red-700">
          The proof board did not load: {error}. Generate it with <code>cd backend; uv run python -m app.proof</code>.
        </section>
      )}
      {!error && !board && <section className="text-muted-foreground rounded-xl border p-6 text-sm">Loading the proof board…</section>}
      {board && (
        <>
          <section className="bg-card rounded-xl border p-4 text-sm">
            <div className="font-medium">Pytest: {board.summary}</div>
            <div className="text-muted-foreground text-xs">
              Generated {new Date(board.generated_at).toLocaleString("en-GB", { timeZone: "Asia/Dhaka" })} BST · commit {board.commit} · {board.environment}.
              Written by a script from the test run; nothing here is typed by hand.
            </div>
          </section>
          <section className="bg-card rounded-xl border px-4 text-sm">
            <ul>{board.requirements.map((r) => <RequirementRow key={r.requirement} row={r} />)}</ul>
          </section>
          <section className="text-muted-foreground space-y-1 text-xs">
            {Object.entries(board.labels).map(([k, v]) => <div key={k}><b>{k}</b>: {v}</div>)}
            <div>Runs outside pytest: docs/evidence/kill-test-*.txt (R17), docs/R7_R13.md (Collector), docs/EVAL.md (R14).</div>
          </section>
        </>
      )}
    </main>
  );
}
