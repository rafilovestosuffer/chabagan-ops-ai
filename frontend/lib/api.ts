// One small client for the platform API. Every call goes to /api on port 3000 (rewritten to the backend).
// Errors come back in the platform's single shape { error, message, detail } and are thrown as ApiError.

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public detail: string) {
    super(message);
  }
}

export async function api<T = unknown>(path: string, init?: { method?: string; body?: unknown }): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: init?.method ?? (init?.body ? "POST" : "GET"),
    headers: init?.body ? { "content-type": "application/json" } : undefined,
    body: init?.body ? JSON.stringify(init.body) : undefined,
    cache: "no-store",
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) {
    throw new ApiError(res.status, data.error ?? "HTTP_" + res.status, data.message ?? res.statusText, data.detail ?? "");
  }
  return data as T;
}

export function pct(x: number | null | undefined, digits = 2): string {
  if (x === null || x === undefined) return "n/a";
  return `${(x * 100).toFixed(digits)}%`;
}

// Timestamps are stored with their offset; show them in Bangladesh Standard Time (UTC+6).
export function bst(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  // "3 Dec, 01:34 BST": day and minute are what an on-call engineer reads; the full value stays in title attributes.
  return d.toLocaleString("en-GB", { timeZone: "Asia/Dhaka", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }) + " BST";
}
