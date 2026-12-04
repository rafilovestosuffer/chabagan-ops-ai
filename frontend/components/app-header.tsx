"use client";
// One header for every page: product name, what this page is for, the three-page nav, and page-specific controls.

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, FileCheck2, ShieldCheck, Siren } from "lucide-react";

const NAV = [
  { href: "/", label: "Incidents", icon: Siren },
  { href: "/observability", label: "Observability", icon: Activity },
  { href: "/proof", label: "Proof", icon: FileCheck2 },
  { href: "/guardrails", label: "Guardrails", icon: ShieldCheck },
];

export function AppHeader({ subtitle, children, status }: { subtitle: string; children?: React.ReactNode; status?: React.ReactNode }) {
  const path = usePathname();
  return (
    <header className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 border-b pb-3">
      <div className="mr-auto min-w-0">
        <div className="flex items-center gap-2">
          <span className="grid size-7 place-items-center rounded-md border border-brand/40 bg-brand/10 font-mono text-[12px] font-bold text-brand-soft shadow-[0_0_16px_rgb(16_185_129/0.2)]" aria-hidden>CB</span>
          <h1 className="text-lg font-semibold tracking-tight">CHA-BAGAN OPS AI</h1>
        </div>
        <div className="text-muted-foreground text-xs">{subtitle}</div>
      </div>
      <nav aria-label="Main" className="flex flex-wrap items-center gap-1 text-sm">
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = path === href;
          return (
            <Link key={href} href={href} aria-current={active ? "page" : undefined}
              className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 transition-colors duration-200 [&_svg]:transition-transform hover:[&_svg]:-rotate-6 ${active ? "bg-secondary font-medium shadow-[inset_0_-2px_0_rgb(16_185_129)]" : "text-muted-foreground hover:text-foreground hover:bg-accent"}`}>
              <Icon className="size-4" />{label}
            </Link>
          );
        })}
      </nav>
      {children}
      {status && <div className="text-xs tabular-nums" aria-live="polite">{status}</div>}
    </header>
  );
}
