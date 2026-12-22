import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { ACCESS_COOKIE, clearAuthCookies, refreshWithCookie, setAuthCookies, workerUrl } from "@/lib/server-worker";

export async function GET() {
  const access = cookies().get(ACCESS_COOKIE)?.value;
  if (access) {
    const res = await fetch(workerUrl("/v1/auth/me"), {
      headers: { Authorization: `Bearer ${access}` },
      cache: "no-store",
    });
    if (res.ok) {
      return NextResponse.json({ user: await res.json() });
    }
  }
  const refreshed = await refreshWithCookie();
  if (!refreshed) {
    const unauth = NextResponse.json({ detail: "unauthenticated" }, { status: 401 });
    clearAuthCookies(unauth);
    return unauth;
  }
  const res = NextResponse.json({ user: refreshed.user });
  setAuthCookies(res, refreshed);
  return res;
}
