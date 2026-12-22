import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import {
  ACCESS_COOKIE,
  clearAuthCookies,
  isSameOrigin,
  refreshWithCookie,
  setAuthCookies,
  TokenPayload,
  workerUrl,
} from "@/lib/server-worker";

const ALLOWED_PATTERNS = [
  /^chat$/,
  /^tasks$/,
  /^tasks\/[0-9a-fA-F-]{36}\/(approve|cancel)$/,
  /^agents$/,
  /^radar$/,
];

async function proxy(req: Request, context: { params: { path: string[] } }) {
  const method = req.method.toUpperCase();
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && !isSameOrigin(req)) {
    return NextResponse.json({ detail: "Cross-origin request denied" }, { status: 403 });
  }

  const joined = context.params.path.join("/");
  if (!ALLOWED_PATTERNS.some((re) => re.test(joined))) {
    return NextResponse.json({ detail: "Endpoint not allowed via BFF proxy" }, { status: 403 });
  }

  const bodyText = method === "GET" || method === "HEAD" ? undefined : await req.text();

  async function forward(token: string) {
    const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
    if (bodyText !== undefined && bodyText.length > 0) {
      headers["Content-Type"] = "application/json";
    }
    return fetch(workerUrl(`/v1/${joined}`), {
      method,
      headers,
      body: bodyText,
      cache: "no-store",
    });
  }

  let access = cookies().get(ACCESS_COOKIE)?.value;
  let refreshedTokens: TokenPayload | null = null;
  if (!access) {
    refreshedTokens = await refreshWithCookie();
    if (!refreshedTokens) {
      const unauth = NextResponse.json({ detail: "Authentication required" }, { status: 401 });
      clearAuthCookies(unauth);
      return unauth;
    }
    access = refreshedTokens.access_token;
  }

  let upstream = await forward(access);
  if (upstream.status === 401 && !refreshedTokens) {
    refreshedTokens = await refreshWithCookie();
    if (refreshedTokens) {
      upstream = await forward(refreshedTokens.access_token);
    }
  }

  const respText = await upstream.text();
  const res = new NextResponse(respText, {
    status: upstream.status,
    headers: { "Content-Type": upstream.headers.get("content-type") || "application/json" },
  });
  if (refreshedTokens) {
    setAuthCookies(res, refreshedTokens);
  } else if (upstream.status === 401) {
    clearAuthCookies(res);
  }
  return res;
}

export { proxy as GET, proxy as POST };
