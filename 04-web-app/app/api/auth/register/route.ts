import { NextResponse } from "next/server";
import { isSameOrigin, setAuthCookies, TokenPayload, workerUrl } from "@/lib/server-worker";

export async function POST(req: Request) {
  if (!isSameOrigin(req)) {
    return NextResponse.json({ detail: "Cross-origin request denied" }, { status: 403 });
  }
  const body = await req.text();
  const upstream = await fetch(workerUrl("/v1/auth/register"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
    cache: "no-store",
  });
  const text = await upstream.text();
  if (!upstream.ok) {
    return new NextResponse(text, { status: upstream.status, headers: { "Content-Type": "application/json" } });
  }
  const data = JSON.parse(text) as TokenPayload;
  const res = NextResponse.json({ user: data.user });
  setAuthCookies(res, data);
  return res;
}
