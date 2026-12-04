// Route guard for the demo sign-in: a page request without the session cookie is sent to /login.
// API calls (/api, rewritten to the backend), Next's own files, fonts and images pass through untouched.

import { NextResponse, type NextRequest } from "next/server";

const SESSION_COOKIE = "cb_session"; // same name as lib/session.ts (proxy runs apart from the app code)

export function proxy(request: NextRequest) {
  if (request.cookies.has(SESSION_COOKIE)) return NextResponse.next();
  const login = new URL("/login", request.url);
  const wanted = request.nextUrl.pathname + request.nextUrl.search;
  if (wanted !== "/") login.searchParams.set("next", wanted);
  return NextResponse.redirect(login);
}

export const config = {
  matcher: ["/((?!api|login|_next/static|_next/image|fonts|img|favicon.ico).*)"],
};
