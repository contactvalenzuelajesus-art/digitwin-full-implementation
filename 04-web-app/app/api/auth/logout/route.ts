import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { ACCESS_COOKIE, clearAuthCookies, isSameOrigin, REFRESH_COOKIE, workerUrl } from "@/lib/server-worker";

export async function POST(req: Request) {
  if (!isSameOrigin(req)) {
    return NextResponse.json({ detail: "Cross-origin request denied" }, { status: 403 });
  }
  const access = cookies().get(ACCESS_COOKIE)?.value;
  const refresh = cookies().get(REFRESH_COOKIE)?.value;
  if (access && refresh) {
    try {
      await fetch(workerUrl("/v1/auth/logout"), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${access}`,
        },
        body: JSON.stringify({ refresh_token: refresh }),
        cache: "no-store",
      });
    } catch {
      // Clear local cookies regardless of upstream availability.
    }
  }
  const res = NextResponse.json({ ok: true });
  clearAuthCookies(res);
  return res;
}
