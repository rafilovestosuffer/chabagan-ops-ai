"use client";
// One top bar for every page: product, the page nav, page-specific controls and the live status.
// It breaks out of the page container so it always spans the full window and stays on top while scrolling.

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
    <header className="relative z-30 lg:sticky lg:top-0 -mt-4 mb-5 w-screen border-b bg-background/90 backdrop-blur supports-[backdrop-filter]:bg-background/75"
      style={{ marginLeft: "calc(50% - 50vw)" }}>
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2.5 sm:px-6">
        <Link href="/" className="flex items-center gap-2.5" aria-label="Cha-Bagan Ops AI, incidents">
          <Leaf />
          <span className="leading-tight">
            <span className="block text-[15px] font-semibold tracking-tight">Cha-Bagan Ops AI</span>
            <span className="text-muted-foreground block text-xs">{subtitle}</span>
          </span>
        </Link>
        <nav aria-label="Main" className="flex flex-wrap items-center gap-0.5 text-[13px]">
          {NAV.map(({ href, label, icon: Icon }) => {
            const active = path === href;
            return (
              <Link key={href} href={href} aria-current={active ? "page" : undefined}
                className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${active ? "bg-accent text-accent-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground"}`}>
                <Icon className="size-4" />{label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex flex-wrap items-center gap-3">
          {children}
          {status && <div className="text-muted-foreground flex items-center text-xs" aria-live="polite">{status}</div>}
          {session && (
            <div className="flex items-center gap-2 rounded-lg border bg-card py-1 pr-1 pl-2">
              <span className="grid size-7 place-items-center rounded-full bg-brand/15 font-mono text-[12px] font-bold uppercase text-brand-soft" aria-hidden>
                {session.username.slice(0, 2)}
              </span>
              <span className="flex flex-col leading-tight">
                <span className="font-mono text-xs">{session.username}</span>
                <span className="text-muted-foreground text-[12px]">{ROLE_LABEL[session.role] ?? session.role}</span>
              </span>
              <button type="button" onClick={signOut} aria-label="Sign out" title="Sign out"
                className="text-muted-foreground hover:text-foreground hover:bg-accent grid size-8 place-items-center rounded-md transition-colors">
                <LogOut className="size-4" />
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

/** The product mark: a tea leaf (cha-bagan = tea garden), drawn once here. */
function Leaf() {
  return (
    <span className="bg-brand/15 border border-brand/40 grid size-8 place-items-center rounded-lg" aria-hidden>
      <svg viewBox="0 0 24 24" className="size-[18px] fill-none stroke-brand-soft" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M5 19c0-8 5-13 14-14-1 9-6 14-14 14Z" />
        <path d="M5 19 13 11" />
      </svg>
    </span>
  );
}
