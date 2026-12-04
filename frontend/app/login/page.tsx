"use client";
// Demo sign-in page: a tea-garden photograph on one side, the form and the four demo accounts on the other.
// Signing in stores the account in a cookie (lib/session.ts); proxy.ts sends signed-out visitors here.

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowRight, KeyRound, LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { LanguageToggle } from "@/components/language";
import { LogoMark } from "@/components/logo";
import { checkCredentials, DEMO_ACCOUNTS, DEMO_PASSWORD, saveSession } from "@/lib/session";

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<{ field: "username" | "password"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!username.trim()) return setError({ field: "username", text: "Enter your username." });
    if (!password) return setError({ field: "password", text: "Enter your password." });
    const session = checkCredentials(username, password);
    if (!session) return setError({ field: "password", text: "That username and password don't match a demo account." });
    setBusy(true);
    saveSession(session);
    // Only same-site paths are allowed as the next page, so a crafted link cannot send the user elsewhere.
    const next = new URLSearchParams(window.location.search).get("next");
    router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
  }

  function fillAccount(name: string) {
    setUsername(name);
    setPassword(DEMO_PASSWORD);
    setError(null);
  }

  return (
    <main className="grid min-h-dvh lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
      {/* The estate: a Sylhet tea garden (stand-in photograph, credited below the form). */}
      <section aria-label="Cha-Bagan estate" className="relative hidden overflow-hidden lg:block">
        <picture>
          <source media="(max-width: 639px)" srcSet="/img/estate-780.webp" />
          <img src="/img/estate-960.webp" srcSet="/img/estate-500.webp 500w, /img/estate-960.webp 960w" sizes="52vw"
            width={960} height={1280} alt="Rows of tea bushes under shade trees on a Sylhet estate in morning light"
            fetchPriority="high" decoding="async" className="absolute inset-0 size-full object-cover animate-in fade-in zoom-in-105 duration-1000" />
        </picture>
        {/* Grade the photo into the graphite + emerald theme: darken, tint green, fade into the form panel. */}
        <div className="absolute inset-0 bg-[#08090a]/60" aria-hidden />
        <div className="absolute inset-0 bg-[#10b981]/15 mix-blend-color" aria-hidden />
        <div className="absolute inset-0 bg-[radial-gradient(70%_50%_at_30%_0%,rgb(16_185_129/0.25),transparent_70%)]" aria-hidden />
        <div className="absolute inset-y-0 right-0 w-1/3 bg-linear-to-l from-[#08090a] to-transparent" aria-hidden />
        <div className="absolute inset-x-0 bottom-0 h-1/2 bg-linear-to-t from-[#08090a] via-[#08090a]/70 to-transparent" aria-hidden />
        <div className="relative flex h-full flex-col justify-between p-12 animate-in fade-in slide-in-from-bottom-3 duration-700 xl:p-16">
          <div className="flex items-center gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-xl border border-brand/30 bg-linear-to-br from-brand/15 to-transparent shadow-[0_0_24px_rgb(16_185_129/0.2)] transition-transform group-hover:scale-105" aria-hidden><LogoMark className="size-[70%]" /></span>
            <span className="text-lg font-semibold tracking-tight text-white">CHA-BAGAN OPS AI</span>
          </div>
          <div className="max-w-md">
            <p className="text-[2.4rem] font-semibold leading-[1.1] tracking-tight text-white">
              Incident command for the payments mesh, <span className="text-brand-soft">kept by hand.</span>
            </p>
            <p className="mt-4 text-zinc-300">Every decision signed with a name, a role and a reason. The model proposes; your guardrails decide.</p>
          </div>
        </div>
      </section>

      <LanguageToggle className="fixed top-4 right-4 z-20 bg-[#08090a]/70 backdrop-blur" />
      <section className="flex items-center justify-center border-l border-border/60 bg-[#08090a]/40 px-4 py-12 backdrop-blur-[2px] sm:px-10">
        <div className="w-full max-w-sm animate-in fade-in slide-in-from-bottom-3 duration-700">
          <div className="mb-8 flex items-center gap-3 lg:hidden">
            <span className="grid size-9 shrink-0 place-items-center rounded-xl border border-brand/30 bg-linear-to-br from-brand/15 to-transparent shadow-[0_0_24px_rgb(16_185_129/0.2)] transition-transform group-hover:scale-105" aria-hidden><LogoMark className="size-[70%]" /></span>
            <span className="text-lg font-semibold tracking-tight">CHA-BAGAN OPS AI</span>
          </div>
          <h1 className="text-3xl font-semibold tracking-tight">Take the watch</h1>
          <p className="text-muted-foreground mt-2 text-sm">Tell the console who is on shift. Every approval you give is signed with this name and role.</p>

          <form onSubmit={submit} noValidate className="mt-8 space-y-5">
            <div className="space-y-1.5">
              <label htmlFor="username" className="text-sm font-medium">Username</label>
              <Input id="username" autoComplete="username" placeholder="nusrat.sre" value={username} className="h-11 px-3"
                aria-invalid={error?.field === "username"} aria-describedby={error?.field === "username" ? "username-error" : undefined}
                onChange={(e) => { setUsername(e.target.value); setError(null); }} />
              {error?.field === "username" && <p id="username-error" className="text-destructive text-sm">{error.text}</p>}
            </div>
            <div className="space-y-1.5">
              <label htmlFor="password" className="text-sm font-medium">Password</label>
              <Input id="password" type="password" autoComplete="current-password" value={password} className="h-11 px-3"
                aria-invalid={error?.field === "password"} aria-describedby={error?.field === "password" ? "password-error" : undefined}
                onChange={(e) => { setPassword(e.target.value); setError(null); }} />
              {error?.field === "password" && <p id="password-error" className="text-destructive text-sm">{error.text}</p>}
            </div>
            <Button type="submit" className="h-11 w-full text-base" disabled={busy}>
              {busy ? <LoaderCircle className="animate-spin" /> : null}
              {busy ? "Signing in…" : "Sign in"}
              {!busy && <ArrowRight className="transition-transform group-hover/button:translate-x-0.5" />}
            </Button>
          </form>

          <div className="mt-10">
            <div className="flex items-center gap-2 text-sm font-medium"><KeyRound className="text-brand size-4" />Demo accounts</div>
            <p className="text-muted-foreground mt-1 text-sm">
              Password for all four: <code className="text-foreground rounded bg-secondary px-1.5 py-0.5">{DEMO_PASSWORD}</code>
            </p>
            <ul className="mt-3 grid gap-2">
              {DEMO_ACCOUNTS.map((a) => (
                <li key={a.username}>
                  <button type="button" onClick={() => fillAccount(a.username)}
                    className="group flex min-h-11 w-full items-center justify-between rounded-lg border bg-card px-3 py-2 text-left text-sm transition-all duration-200 hover:-translate-y-0.5 hover:border-brand/50 hover:bg-accent active:translate-y-0">
                    <span><span className="font-mono text-[0.8125rem]">{a.username}</span><span className="text-muted-foreground block text-xs">{a.label}</span></span>
                    <span className="text-brand-soft text-xs opacity-70 transition-opacity group-hover:opacity-100">Use account</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <p className="text-muted-foreground mt-10 text-xs leading-relaxed">
            Photograph: Malnichora tea garden, Sylhet, by IqbalHossain,{" "}
            <a className="underline underline-offset-2 hover:text-foreground" href="https://commons.wikimedia.org/wiki/File:Malnichora_Tea_Garden_at_Sylhet_05.jpg" target="_blank" rel="noreferrer">Wikimedia Commons</a>,{" "}
            <a className="underline underline-offset-2 hover:text-foreground" href="https://creativecommons.org/licenses/by-sa/4.0" target="_blank" rel="noreferrer">CC BY-SA 4.0</a>.
          </p>
        </div>
      </section>
    </main>
  );
}
