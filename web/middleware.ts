import { NextRequest, NextResponse } from "next/server";

// No key cookie -> sign-in page. The /alerts/* links in emails are public: their owner is not a signed-in team. (A present but wrong key is caught when the API answers 401.)
export function middleware(req: NextRequest) {
  if (!req.cookies.has("dqm_key") && req.nextUrl.pathname !== "/login" && !req.nextUrl.pathname.startsWith("/alerts/")) return NextResponse.redirect(new URL("/login", req.url));
}
export const config = { matcher: ["/((?!_next/|favicon.ico).*)"] };
