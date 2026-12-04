// Demo sign-in: four mock accounts, one per platform role, checked in the browser. NOT real authentication.
// Signing in only decides who the console acts as; the backend still checks every action against the role (config/platform.toml).

import { useSyncExternalStore } from "react";
import { ACTORS, ROLE_LABEL } from "@/lib/ui";

export const SESSION_COOKIE = "cb_session";
const TWELVE_HOURS = 60 * 60 * 12;

// Mock credentials for the demo. They are shown on the sign-in page on purpose so judges can sign in.
export const DEMO_PASSWORD = "first-flush";
export const DEMO_ACCOUNTS = (["sre", "platform", "service_owner", "manager"] as const).map((role) => ({
  username: ACTORS[role],
  role,
  label: ROLE_LABEL[role],
}));

export type Session = { username: string; role: string };

/** Return the account when the username and password match a demo account, otherwise null. */
export function checkCredentials(username: string, password: string): Session | null {
  const account = DEMO_ACCOUNTS.find((a) => a.username === username.trim().toLowerCase());
  if (!account || password !== DEMO_PASSWORD) return null;
  return { username: account.username, role: account.role };
}

/** Store the session in a cookie the route guard (proxy.ts) can read. */
export function saveSession(s: Session): void {
  document.cookie = `${SESSION_COOKIE}=${encodeURIComponent(`${s.role}:${s.username}`)}; path=/; max-age=${TWELVE_HOURS}; samesite=lax`;
}

/** Parse the session out of a document.cookie string; null when it holds no session. */
function parseSession(cookie: string): Session | null {
  const raw = cookie.split("; ").find((c) => c.startsWith(`${SESSION_COOKIE}=`));
  if (!raw) return null;
  const [role, username] = decodeURIComponent(raw.slice(SESSION_COOKIE.length + 1)).split(":");
  return role && username ? { role, username } : null;
}

export function clearSession(): void {
  document.cookie = `${SESSION_COOKIE}=; path=/; max-age=0; samesite=lax`;
}

const noSubscribe = () => () => {};

/** React hook: the signed-in demo account, read from the cookie without an effect (null on the server and when signed out). */
export function useSession(): Session | null {
  const cookie = useSyncExternalStore(noSubscribe, () => document.cookie, () => "");
  return parseSession(cookie);
}
