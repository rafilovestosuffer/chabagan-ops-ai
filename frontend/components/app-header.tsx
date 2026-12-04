"use client";
// One header for every page: product name, what this page is for, the three-page nav, and page-specific controls.

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Activity, FileCheck2, LogOut, ShieldCheck, Siren } from "lucide-react";
import { clearSession, useSession } from "@/lib/session";
import { ROLE_LABEL } from "@/lib/ui";

const NAV = [
  { href: "/", label: "Incidents", icon: Siren },
  { href: "/observability", label: "Observability", icon: Activity },
  { href: "/proof", label: "Proof", icon: FileCheck2 },
  { href: "/guardrails", label: "Guardrails", icon: ShieldCheck },
];

export function AppHeader({ subtitle, children, status }: { subtitle: string; children?: React.ReactNode; status?: React.ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const session = useSession();
  const signOut = () => { clearSession(); router.replace("/login"); };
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
      {session && (
        // Signed-in account, pinned to the right end of the header row.
        <div className="group ml-auto flex items-center gap-2.5 rounded-full border border-brand/20 bg-linear-to-r from-brand/10 to-card py-1 pr-1 pl-1 shadow-[inset_0_1px_0_rgb(255_255_255/0.06),0_6px_20px_-10px_rgb(16_185_129/0.5)] transition-colors hover:border-brand/40">
          <span className="relative grid size-8 place-items-center rounded-full bg-linear-to-br from-[#34d399] to-[#047857] font-mono text-[12px] font-bold uppercase text-[#022c1e] ring-2 ring-background" aria-hidden>
            {session.username.slice(0, 2)}
            <span className="absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full bg-emerald-400 ring-2 ring-background" />
          </span>
          <span className="flex flex-col pr-1 leading-tight">
            <span className="font-mono text-[13px] font-semibold">{session.username}</span>
            <span className="text-brand-soft/80 text-[12px]">{ROLE_LABEL[session.role] ?? session.role}</span>
          </span>
          <button type="button" onClick={signOut} aria-label="Sign out" title="Sign out"
            className="text-muted-foreground grid size-8 place-items-center rounded-full border border-transparent transition-colors hover:border-red-500/40 hover:bg-red-500/10 hover:text-[#fca5a5]">
            <LogOut className="size-4" />
          </button>
        </div>
      )}
    </header>
  );
}
